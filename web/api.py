"""HTTP API сайта: тизер, авторизация по почте, расклады, история, профиль, оплата.

Веб работает с ЕДИНОЙ таблицей users — все сервисы бота (AccessService,
ReadingService, репозитории) переиспользуются как есть. Сервисы и зависимости
берутся из app.state (заполняется в lifespan web/app.py); обработчики, которые
пишут в БД, открывают собственную сессию через session_factory.
"""

from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import Settings
from core.logging import get_logger
from core.personalization import analyze_pair, life_path_number, zodiac_sign
from core.prompts import TONE_TITLES
from db.models import Reading, User
from db.repositories import (
    PaymentRepository,
    ReadingRepository,
    SubscriptionRepository,
    UserRepository,
)
from db.repositories.landing import LandingRepository
from services.access_service import AccessService, AccessStatus
from services.email_service import EmailError
from services.html_sanitizer import sanitize_telegram_html
from services.limit_service import seconds_until_midnight
from services.matrix_service import ARCANA, calc_matrix, calc_pair_arcana, year_arcana
from services.payment_web_service import WebBilling
from services.reading_service import (
    MAX_QUESTION_LENGTH,
    FollowUpAlreadyUsedError,
    FollowUpNotFoundError,
    GenerationFailedError,
    NoAccessError,
    PremiumRequiredError,
    ReadingService,
)
from services.tarot_service import DrawnCard, TarotService
from web.auth import (
    SESSION_COOKIE,
    AuthService,
    RateLimited,
    normalize_email,
)
from web.landing import UtmTags, build_start_payload
from web.security import get_client_ip, sign_value, unsign_value

logger = get_logger(__name__)
router = APIRouter(prefix="/api")

TEASER_COOKIE = "teaser_used"
MAX_NAME_LENGTH = 64
MIN_BIRTH_YEAR = 1900


# --- Тизерное гадание по дате рождения --------------------------------------------


class TeaserRequest(BaseModel):
    day: int = Field(ge=1, le=31)
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=1920, le=2025)


def _today_str(request: Request) -> str:
    tz = request.app.state.tz
    return datetime.now(tz).strftime("%Y-%m-%d")


@router.post("/teaser")
async def teaser(request: Request, body: TeaserRequest) -> Response:
    settings = request.app.state.settings
    redis = request.app.state.redis
    secret = settings.signing_secret

    # 1 гадание на устройство: подписанная cookie
    if unsign_value(request.cookies.get(TEASER_COOKIE), secret) == "1":
        return JSONResponse(
            {
                "status": "used",
                "message": "Вы уже получили бесплатное гадание. "
                "Зарегистрируйтесь, чтобы делать полные расклады.",
            }
        )

    # Жёсткий потолок на IP — против обхода через очистку cookie
    ip = get_client_ip(request)
    ip_key = f"teaser:ip:{ip}:{_today_str(request)}"
    used = await redis.get(ip_key)
    if used is not None and int(used) >= settings.teaser_ip_daily_cap:
        return JSONResponse(
            {
                "status": "ip_limit",
                "message": "Сегодня лимит бесплатных гаданий исчерпан. "
                "Зарегистрируйтесь, чтобы продолжить.",
            },
            status_code=429,
        )

    try:
        birth = date(body.year, body.month, body.day)
    except ValueError:
        raise HTTPException(status_code=400, detail="Некорректная дата рождения") from None

    try:
        result = await request.app.state.teaser_service.reading(birth)
    except Exception:  # noqa: BLE001 — наружу не отдаём детали сбоя OpenAI
        logger.warning("teaser_generation_failed")
        raise HTTPException(
            status_code=503, detail="Карты сейчас молчат, попробуйте позже"
        ) from None

    count = await redis.incr(ip_key)
    if count == 1:
        await redis.expire(ip_key, seconds_until_midnight(datetime.now(request.app.state.tz)))

    response = JSONResponse(
        {
            "status": "ok",
            "card": result.card_name,
            "reversed": result.reversed,
            "sign": result.sign,
            "life_path": result.life_path,
            "text": sanitize_telegram_html(result.text),
        }
    )
    response.set_cookie(
        TEASER_COOKIE,
        sign_value("1", secret),
        max_age=180 * 86400,
        httponly=True,
        samesite="lax",
        secure=True,
    )
    return response


# --- Авторизация: почта + код ------------------------------------------------------


class RequestCodeBody(BaseModel):
    email: str


class VerifyBody(BaseModel):
    email: str
    code: str


def _auth(request: Request) -> AuthService:
    return AuthService(
        request.app.state.redis, request.app.state.settings, request.app.state.email_sender
    )


@router.post("/auth/request-code")
async def request_code(request: Request, body: RequestCodeBody) -> JSONResponse:
    email = normalize_email(body.email)
    if email is None:
        raise HTTPException(status_code=400, detail="Введите корректный адрес почты")
    try:
        await _auth(request).request_code(email, get_client_ip(request))
    except RateLimited:
        raise HTTPException(
            status_code=429, detail="Слишком много попыток. Попробуйте позже"
        ) from None
    except EmailError:
        raise HTTPException(
            status_code=502, detail="Не удалось отправить письмо. Попробуйте позже"
        ) from None
    return JSONResponse({"status": "ok"})


@router.post("/auth/verify")
async def verify(request: Request, body: VerifyBody) -> JSONResponse:
    email = normalize_email(body.email)
    if email is None:
        raise HTTPException(status_code=400, detail="Введите корректный адрес почты")
    auth = _auth(request)
    if not await auth.verify_code(email, body.code):
        raise HTTPException(status_code=400, detail="Неверный или просроченный код")

    q = request.query_params
    payload = build_start_payload(
        UtmTags(
            source=q.get("utm_source"),
            medium=q.get("utm_medium"),
            campaign=q.get("utm_campaign"),
            content=q.get("utm_content"),
        )
    )
    # Префикс web- отличает веб-регистрации от бота в воронке админки
    source = f"web-{payload}"[:128]
    async with request.app.state.session_factory() as session:
        user, _ = await UserRepository(session).get_or_create_by_email(email, source=source)
        user_id = user.id

    cookie_value = await auth.create_session(user_id)
    response = JSONResponse({"status": "ok", "redirect": "/app"})
    response.set_cookie(
        SESSION_COOKIE,
        cookie_value,
        max_age=request.app.state.settings.session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=True,
    )
    return response


class EventBody(BaseModel):
    event: str


# События кабинета, которые пишем в воронку (landing_events.event — String(8))
_APP_EVENTS = {"paywall"}


@router.post("/event")
async def track_event(request: Request, body: EventBody) -> JSONResponse:
    """Событие продуктовой воронки из кабинета (например, просмотр тарифов)."""
    await _require_user_id(request)
    if body.event not in _APP_EVENTS:
        raise HTTPException(status_code=400, detail="Неизвестное событие")
    async with request.app.state.session_factory() as session:
        await LandingRepository(session).add_event(event=body.event, payload="app")
    return JSONResponse({"status": "ok"})


@router.post("/auth/logout")
async def logout(request: Request) -> JSONResponse:
    await _auth(request).destroy_session(request.cookies.get(SESSION_COOKIE))
    response = JSONResponse({"status": "ok", "redirect": "/"})
    response.delete_cookie(SESSION_COOKIE)
    return response


# --- Общие зависимости кабинета ----------------------------------------------------


async def _require_user_id(request: Request) -> int:
    auth = _auth(request)
    user_id = await auth.read_session(request.cookies.get(SESSION_COOKIE))
    if user_id is None:
        raise HTTPException(status_code=401, detail="Нужен вход по почте")
    return user_id


async def _load_user(session: AsyncSession, user_id: int) -> User:
    user = await UserRepository(session).get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Нужен вход по почте")
    if user.status == "banned":
        raise HTTPException(status_code=403, detail="Доступ ограничен")
    return user


def _access(request: Request, session: AsyncSession) -> AccessService:
    return AccessService(
        request.app.state.limits,
        UserRepository(session),
        SubscriptionRepository(session),
    )


def _reading_service(request: Request, session: AsyncSession) -> ReadingService:
    return ReadingService(
        request.app.state.tarot,
        request.app.state.openai_service,
        _access(request, session),
        ReadingRepository(session),
        request.app.state.settings,
    )


def _balances(status: AccessStatus, settings: Settings) -> dict:
    subscription_until = None
    if status.subscription is not None and status.subscription.expires_at is not None:
        subscription_until = status.subscription.expires_at.strftime("%d.%m.%Y")
    return {
        "has_subscription": status.has_subscription,
        "subscription_until": subscription_until,
        "free_remaining": status.free_remaining,
        "free_limit": settings.web_free_readings_per_day,
        "paid": status.paid_readings,
        "bonus": status.bonus_readings,
    }


def _card_payload(drawn: list[DrawnCard]) -> list[dict]:
    return [
        {
            "position": c.position,
            "name": c.card.name_ru,
            "reversed": c.reversed,
            "image": f"/static/cards/{c.card.id}.jpg",
            "thumb": f"/static/cards/thumbs/{c.card.id}.jpg",
        }
        for c in drawn
    ]


def _reading_payload(reading: Reading, tarot: TarotService, tz) -> dict:
    """Полное представление сохранённого расклада для истории."""
    spread = tarot.spreads.get(reading.spread_id)
    drawn = tarot.restore_drawn(reading.cards)
    return {
        "id": reading.id,
        "spread_id": reading.spread_id,
        "spread_title": spread.title if spread else reading.spread_id,
        "emoji": spread.emoji if spread else "🃏",
        "date": reading.created_at.astimezone(tz).strftime("%d.%m.%Y %H:%M"),
        "question": reading.question,
        "cards": _card_payload(drawn),
        "interpretation": sanitize_telegram_html(reading.interpretation or ""),
        "follow_up_available": reading.follow_up_question is None,
        "follow_up_question": reading.follow_up_question,
        "follow_up_answer": (
            sanitize_telegram_html(reading.follow_up_answer) if reading.follow_up_answer else None
        ),
    }


# --- Кабинет: профиль и балансы ----------------------------------------------------


@router.get("/me")
async def me(request: Request) -> JSONResponse:
    user_id = await _require_user_id(request)
    settings = request.app.state.settings
    tarot = request.app.state.tarot
    async with request.app.state.session_factory() as session:
        user = await _load_user(session, user_id)
        status = await _access(request, session).get_status(user)
        billing_plans = WebBilling(
            request.app.state.payment_provider,
            settings,
            UserRepository(session),
            SubscriptionRepository(session),
            PaymentRepository(session),
        ).plans
    return JSONResponse(
        {
            "email": user.email,
            "display_name": user.display_name,
            "birth_date": user.birth_date.strftime("%d.%m.%Y") if user.birth_date else None,
            "partner_name": user.partner_name,
            "partner_birth_date": (
                user.partner_birth_date.strftime("%d.%m.%Y") if user.partner_birth_date else None
            ),
            "tone": user.tone,
            "tones": TONE_TITLES,
            "balances": _balances(status, settings),
            "spreads": [
                {
                    "id": s.id,
                    "title": s.title,
                    "emoji": s.emoji,
                    "description": s.description,
                    "num_cards": s.num_cards,
                    "question_mode": s.question_mode,
                    "premium": s.premium,
                }
                for s in tarot.spreads.values()
            ],
            "plans": [
                {
                    "id": p.id,
                    "title": p.title,
                    "price_rub": p.price_rub,
                    "is_subscription": p.is_subscription,
                    "subscription_days": p.subscription_days,
                    "paid_readings": p.paid_readings,
                }
                for p in billing_plans.values()
            ],
        }
    )


class ProfileBody(BaseModel):
    display_name: str | None = None
    birth_date: str | None = None
    tone: str | None = None


def _parse_ru_date(raw: str, field: str = "Дата") -> date:
    try:
        parsed = datetime.strptime(raw.strip(), "%d.%m.%Y").date()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field} — в формате ДД.ММ.ГГГГ") from None
    if parsed.year < MIN_BIRTH_YEAR or parsed > date.today():
        raise HTTPException(status_code=400, detail=f"{field}: проверьте значение")
    return parsed


class MatrixBody(BaseModel):
    birth_date: str


_MATRIX_FIELDS = ("card_id", "name", "archetype", "general", "love", "money", "shadow", "advice")


def _matrix_positions(birth: date) -> list[dict]:
    return [
        {
            "key": p.key,
            "title": p.title,
            "hint": p.hint,
            "num": p.num,
            **{k: v for k, v in (ARCANA.get(p.num) or {}).items() if k in _MATRIX_FIELDS},
        }
        for p in calc_matrix(birth)
    ]


def _year_block(request: Request, birth: date) -> dict:
    now_year = datetime.now(request.app.state.tz).year
    num = year_arcana(birth, now_year)
    info = ARCANA.get(num) or {}
    return {
        "year": now_year,
        "num": num,
        **{k: info.get(k, "") for k in _MATRIX_FIELDS},
    }


@router.post("/matrix")
async def matrix(request: Request, body: MatrixBody) -> JSONResponse:
    """Матрица судьбы: позиции-арканы + расшифровки из лора старших арканов."""
    await _require_user_id(request)
    birth = _parse_ru_date(body.birth_date, "Дата рождения")
    return JSONResponse(
        {
            "status": "ok",
            "positions": _matrix_positions(birth),
            "year": _year_block(request, birth),
        }
    )


# Публичный тизер матрицы (SEO-страница /matrix): раскрываем только ядро,
# личный аркан и предназначение — остальные позиции отдаём числами без текстов.
_MATRIX_PUBLIC_OPEN = {"e", "a", "mission"}


@router.post("/matrix/public")
async def matrix_public(request: Request, body: MatrixBody) -> JSONResponse:
    redis = request.app.state.redis
    ip = get_client_ip(request)
    ip_key = f"matrix:ip:{ip}:{_today_str(request)}"
    used = await redis.get(ip_key)
    if used is not None and int(used) >= 30:
        raise HTTPException(status_code=429, detail="Слишком много расчётов — попробуйте завтра")
    birth = _parse_ru_date(body.birth_date, "Дата рождения")
    positions = []
    for p in _matrix_positions(birth):
        if p["key"] in _MATRIX_PUBLIC_OPEN:
            positions.append(p)
        else:
            positions.append(
                {
                    "key": p["key"],
                    "title": p["title"],
                    "hint": p["hint"],
                    "num": p["num"],
                    "name": p.get("name", ""),
                    "locked": True,
                }
            )
    count = await redis.incr(ip_key)
    if count == 1:
        await redis.expire(ip_key, seconds_until_midnight(datetime.now(request.app.state.tz)))
    return JSONResponse({"status": "ok", "positions": positions})


@router.post("/matrix/interpret")
async def matrix_interpret(request: Request, body: MatrixBody) -> JSONResponse:
    """Полная ИИ-расшифровка матрицы. Списывается как обычный расклад."""
    user_id = await _require_user_id(request)
    birth = _parse_ru_date(body.birth_date, "Дата рождения")
    async with request.app.state.session_factory() as session:
        user = await _load_user(session, user_id)
        access = _access(request, session)
        status = await access.get_status(user)
        if not status.can_read:
            raise HTTPException(
                status_code=402,
                detail="Бесплатные расклады на сегодня закончились — загляните в «Тарифы»",
            )
        source = await access.consume(user)
        tone = user.tone or "warm"
        await session.commit()

    positions = _matrix_positions(birth)
    year = _year_block(request, birth)
    lines = [
        f"- {p['title']} ({p['hint']}): аркан {p['num']} «{p.get('name', '')}» — "
        f"{p.get('archetype', '')}. {p.get('general', '')}"
        for p in positions
    ]
    context = (
        "Составь целостную расшифровку «Матрицы судьбы» по дате рождения "
        f"{birth.strftime('%d.%m.%Y')}. Позиции матрицы и их арканы:\n"
        + "\n".join(lines)
        + f"\nАркан личного {year['year']} года: {year['num']} «{year.get('name', '')}».\n"
        "Структура ответа: 1) ядро личности; 2) таланты и сильные стороны; "
        "3) кармические уроки и род; 4) предназначение (духовное, материальное, общее); "
        f"5) энергия {year['year']} года; 6) три практических рекомендации. "
        "Свяжи позиции между собой в единый портрет, обращайся к человеку на «вы», "
        "без обещаний конкретных событий, без медицинских и финансовых советов. "
        "Начни сразу с сути — без пересказа запроса и вступлений вроде «вы просили»."
    )
    try:
        result = await request.app.state.openai_service.interpret(context, tone)
    except Exception:  # noqa: BLE001 — возвращаем списание и мягкую ошибку
        async with request.app.state.session_factory() as session:
            user = await _load_user(session, user_id)
            await _access(request, session).refund(user, source)
            await session.commit()
        logger.warning("matrix_interpret_failed", user_id=user_id)
        raise HTTPException(
            status_code=503, detail="Карты сейчас молчат — попробуйте позже, расклад не списан"
        ) from None

    return JSONResponse(
        {"status": "ok", "text": sanitize_telegram_html(result.text), "source": source}
    )


class CompatBody(BaseModel):
    birth_date_1: str
    birth_date_2: str


@router.post("/compatibility")
async def compatibility(request: Request, body: CompatBody) -> JSONResponse:
    """Совместимость пары: арканы партнёров и общий аркан отношений."""
    await _require_user_id(request)
    b1 = _parse_ru_date(body.birth_date_1, "Дата первого партнёра")
    b2 = _parse_ru_date(body.birth_date_2, "Дата второго партнёра")
    nums = calc_pair_arcana(b1, b2)
    fields = ("card_id", "name", "archetype", "general", "love", "shadow", "advice")
    out = {}
    for key, num in nums.items():
        info = ARCANA.get(num) or {}
        out[key] = {"num": num, **{k: info.get(k, "") for k in fields}}
    return JSONResponse({"status": "ok", **out})


@router.post("/profile")
async def update_profile(request: Request, body: ProfileBody) -> JSONResponse:
    user_id = await _require_user_id(request)
    async with request.app.state.session_factory() as session:
        user = await _load_user(session, user_id)
        repo = UserRepository(session)

        if body.display_name is not None:
            name = body.display_name.strip()
            if not name or len(name) > MAX_NAME_LENGTH:
                raise HTTPException(status_code=400, detail="Имя: от 1 до 64 символов")
            await repo.set_display_name(user, name)

        if body.birth_date is not None:
            try:
                birth = datetime.strptime(body.birth_date.strip(), "%d.%m.%Y").date()
            except ValueError:
                raise HTTPException(
                    status_code=400, detail="Дата рождения в формате ДД.ММ.ГГГГ"
                ) from None
            if birth.year < MIN_BIRTH_YEAR or birth > date.today():
                raise HTTPException(status_code=400, detail="Проверьте дату рождения")
            await repo.set_birth_date(user, birth)

        if body.tone is not None:
            if body.tone not in TONE_TITLES:
                raise HTTPException(status_code=400, detail="Неизвестный тон")
            await repo.set_tone(user, body.tone)

        payload: dict = {
            "status": "ok",
            "display_name": user.display_name,
            "birth_date": user.birth_date.strftime("%d.%m.%Y") if user.birth_date else None,
            "tone": user.tone,
        }
        if user.birth_date:
            payload["sign"] = zodiac_sign(user.birth_date)
            payload["life_path"] = life_path_number(user.birth_date)
    return JSONResponse(payload)


# --- Расклады ----------------------------------------------------------------------


class ReadingBody(BaseModel):
    spread_id: str
    question: str | None = None
    # Данные партнёра для раскладов на отношения (опционально)
    partner_name: str | None = None
    partner_birth_date: str | None = None  # ДД.ММ.ГГГГ


class FollowUpBody(BaseModel):
    question: str


@router.post("/reading")
async def make_reading(request: Request, body: ReadingBody) -> JSONResponse:
    user_id = await _require_user_id(request)
    tarot = request.app.state.tarot
    settings = request.app.state.settings
    if body.spread_id not in tarot.spreads:
        raise HTTPException(status_code=404, detail="Такого расклада нет")
    spread = tarot.get_spread(body.spread_id)

    question = (body.question or "").strip() or None
    if spread.question_mode == "required" and not question:
        raise HTTPException(status_code=400, detail="Для этого расклада нужен вопрос")
    if question and len(question) > MAX_QUESTION_LENGTH:
        raise HTTPException(status_code=400, detail="Вопрос слишком длинный (до 500 символов)")

    async with request.app.state.session_factory() as session:
        user = await _load_user(session, user_id)
        access = _access(request, session)
        service = _reading_service(request, session)

        # Портрет пары (расклад на отношения): формулы без LLM + сохранение партнёра
        pair_block = None
        pair_card = None
        if spread.id == "love" and body.partner_birth_date:
            try:
                partner_birth = datetime.strptime(
                    body.partner_birth_date.strip(), "%d.%m.%Y"
                ).date()
            except ValueError:
                raise HTTPException(
                    status_code=400, detail="Дата рождения партнёра в формате ДД.ММ.ГГГГ"
                ) from None
            if partner_birth.year < MIN_BIRTH_YEAR or partner_birth > date.today():
                raise HTTPException(status_code=400, detail="Проверьте дату рождения партнёра")
            partner_name = (body.partner_name or "").strip()[:MAX_NAME_LENGTH] or None
            await UserRepository(session).set_partner(user, partner_name, partner_birth)
            analysis = analyze_pair(user.display_name, user.birth_date, partner_name, partner_birth)
            pair_block = analysis.llm_block
            pair_card = analysis.card_html

        try:
            outcome = await service.run(user, spread, question, pair_block=pair_block)
        except PremiumRequiredError:
            raise HTTPException(
                status_code=403, detail="Этот расклад доступен по подписке"
            ) from None
        except NoAccessError:
            raise HTTPException(
                status_code=402, detail="Закончились расклады — пополните пакет"
            ) from None
        except GenerationFailedError:
            raise HTTPException(
                status_code=503, detail="Карты сейчас молчат, попробуйте позже"
            ) from None
        status = await access.get_status(user)

    return JSONResponse(
        {
            "status": "ok",
            "reading_id": outcome.reading.id,
            "spread": {"id": spread.id, "title": spread.title, "emoji": spread.emoji},
            "cards": _card_payload(outcome.drawn),
            "interpretation": sanitize_telegram_html(outcome.interpretation),
            "pair_card": pair_card,
            "follow_up_available": True,
            "balances": _balances(status, settings),
        }
    )


@router.post("/reading/{reading_id}/follow-up")
async def reading_follow_up(request: Request, reading_id: int, body: FollowUpBody) -> JSONResponse:
    user_id = await _require_user_id(request)
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Напишите вопрос")
    if len(question) > MAX_QUESTION_LENGTH:
        raise HTTPException(status_code=400, detail="Вопрос слишком длинный (до 500 символов)")

    async with request.app.state.session_factory() as session:
        user = await _load_user(session, user_id)
        service = _reading_service(request, session)
        try:
            _, answer = await service.follow_up(user, reading_id, question)
        except FollowUpNotFoundError:
            raise HTTPException(status_code=404, detail="Расклад не найден") from None
        except FollowUpAlreadyUsedError:
            raise HTTPException(
                status_code=409, detail="Уточнение по этому раскладу уже использовано"
            ) from None
        except GenerationFailedError:
            raise HTTPException(
                status_code=503, detail="Карты сейчас молчат, попробуйте позже"
            ) from None

    return JSONResponse(
        {"status": "ok", "question": question, "answer": sanitize_telegram_html(answer)}
    )


@router.get("/history")
async def history(request: Request, limit: int = 10) -> JSONResponse:
    user_id = await _require_user_id(request)
    tz = request.app.state.tz
    tarot = request.app.state.tarot
    async with request.app.state.session_factory() as session:
        await _load_user(session, user_id)
        readings = await ReadingRepository(session).list_recent(user_id, limit=min(limit, 50))
    items = []
    for r in readings:
        spread = tarot.spreads.get(r.spread_id)
        items.append(
            {
                "id": r.id,
                "spread_title": spread.title if spread else r.spread_id,
                "emoji": spread.emoji if spread else "🃏",
                "date": r.created_at.astimezone(tz).strftime("%d.%m.%Y %H:%M"),
                "question": r.question,
                "has_follow_up": r.follow_up_question is not None,
            }
        )
    return JSONResponse({"items": items})


@router.get("/history/{reading_id}")
async def history_item(request: Request, reading_id: int) -> JSONResponse:
    user_id = await _require_user_id(request)
    async with request.app.state.session_factory() as session:
        await _load_user(session, user_id)
        reading = await ReadingRepository(session).get_for_user(reading_id, user_id)
    if reading is None:
        raise HTTPException(status_code=404, detail="Расклад не найден")
    return JSONResponse(_reading_payload(reading, request.app.state.tarot, request.app.state.tz))


# --- Оплата -----------------------------------------------------------------------


class PayBody(BaseModel):
    plan: str


def _billing(request: Request, session: AsyncSession) -> WebBilling:
    return WebBilling(
        request.app.state.payment_provider,
        request.app.state.settings,
        UserRepository(session),
        SubscriptionRepository(session),
        PaymentRepository(session),
    )


@router.post("/pay")
async def pay(request: Request, body: PayBody) -> JSONResponse:
    user_id = await _require_user_id(request)
    async with request.app.state.session_factory() as session:
        await _load_user(session, user_id)
        billing = _billing(request, session)
        plan = billing.get_plan(body.plan)
        if plan is None:
            raise HTTPException(status_code=404, detail="Тариф не найден")
        try:
            url = await billing.create_checkout(user_id, plan)
        except Exception:  # noqa: BLE001
            logger.warning("web_checkout_failed", plan=body.plan)
            raise HTTPException(
                status_code=502, detail="Платёж не создан, попробуйте позже"
            ) from None
    return JSONResponse({"status": "ok", "confirmation_url": url})


@router.get("/payments/stub/confirm")
async def stub_confirm(request: Request, payment_id: str) -> RedirectResponse:
    """Подтверждение dev-оплаты: начисляет покупку и возвращает в кабинет."""
    async with request.app.state.session_factory() as session:
        await _billing(request, session).fulfill(payment_id)
    return RedirectResponse(f"{request.app.state.settings.site_url}/app", status_code=302)


@router.post("/payments/yookassa/webhook")
async def yookassa_webhook(request: Request) -> JSONResponse:
    """Уведомление ЮKassa (payment.succeeded / payment.canceled).

    Подлинность проверяем официально рекомендуемым способом: телу уведомления
    не доверяем, а запрашиваем статус платежа напрямую у API ЮKassa. Подделать
    уведомление бессмысленно — начисление происходит только при статусе
    succeeded, полученном по авторизованному запросу.
    """
    payload = await request.json()
    event = str(payload.get("event", ""))
    obj = payload.get("object", {})
    payment_id = obj.get("id")
    if not payment_id:
        raise HTTPException(status_code=400, detail="No payment id")
    logger.info("yookassa_webhook", notification=event, payment_id=payment_id)

    provider = request.app.state.payment_provider
    status = None
    # Доверяем только статусу, полученному прямым запросом к ЮKassa
    if hasattr(provider, "get_status"):
        try:
            status = await provider.get_status(payment_id)
        except Exception:  # noqa: BLE001
            logger.warning("yookassa_status_check_failed", payment_id=payment_id)
            # Не-200 → ЮKassa будет ретраить уведомление до 24 часов
            raise HTTPException(status_code=502, detail="status check failed") from None

    async with request.app.state.session_factory() as session:
        billing = _billing(request, session)
        if status is None or status == "succeeded":
            await billing.fulfill(payment_id)
        elif status == "canceled":
            # Помечаем отменённые, чтобы pending-записи не висели вечно
            await billing.mark_failed(payment_id)
        else:
            return JSONResponse({"status": "ignored"})
    return JSONResponse({"status": "ok"})
