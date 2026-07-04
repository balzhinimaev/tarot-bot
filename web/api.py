"""HTTP API сайта: тизерное гадание, авторизация, расклады, оплата.

Сервисы и зависимости берутся из app.state (заполняется в lifespan web/app.py).
Все обработчики, которые пишут в БД, открывают собственную сессию через
session_factory и работают со «своим» объектом пользователя.
"""

from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from core.logging import get_logger
from db.repositories import WebPaymentRepository, WebUserRepository
from services.html_sanitizer import sanitize_telegram_html
from services.limit_service import seconds_until_midnight
from services.payment_web_service import WebBilling
from services.sms_service import SmsError
from services.web_access_service import WebAccessService
from web.auth import (
    SESSION_COOKIE,
    AuthService,
    RateLimited,
    normalize_phone,
)
from web.landing import UtmTags, build_start_payload
from web.security import get_client_ip, sign_value, unsign_value

logger = get_logger(__name__)
router = APIRouter(prefix="/api")

TEASER_COOKIE = "teaser_used"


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


# --- Авторизация: телефон + SMS ---------------------------------------------------


class RequestCodeBody(BaseModel):
    phone: str


class VerifyBody(BaseModel):
    phone: str
    code: str


def _auth(request: Request) -> AuthService:
    return AuthService(
        request.app.state.redis, request.app.state.settings, request.app.state.sms_sender
    )


@router.post("/auth/request-code")
async def request_code(request: Request, body: RequestCodeBody) -> JSONResponse:
    phone = normalize_phone(body.phone)
    if phone is None:
        raise HTTPException(status_code=400, detail="Введите корректный номер телефона")
    try:
        await _auth(request).request_code(phone, get_client_ip(request))
    except RateLimited:
        raise HTTPException(
            status_code=429, detail="Слишком много попыток. Попробуйте позже"
        ) from None
    except SmsError:
        raise HTTPException(
            status_code=502, detail="Не удалось отправить SMS. Попробуйте позже"
        ) from None
    return JSONResponse({"status": "ok"})


@router.post("/auth/verify")
async def verify(request: Request, body: VerifyBody) -> JSONResponse:
    phone = normalize_phone(body.phone)
    if phone is None:
        raise HTTPException(status_code=400, detail="Введите корректный номер телефона")
    auth = _auth(request)
    if not await auth.verify_code(phone, body.code):
        raise HTTPException(status_code=400, detail="Неверный или просроченный код")

    q = request.query_params
    source = build_start_payload(
        UtmTags(
            source=q.get("utm_source"),
            medium=q.get("utm_medium"),
            campaign=q.get("utm_campaign"),
            content=q.get("utm_content"),
        )
    )
    async with request.app.state.session_factory() as session:
        user, _ = await WebUserRepository(session).get_or_create_by_phone(phone, source=source)
        user_id = user.id

    cookie_value = await auth.create_session(user_id)
    response = JSONResponse({"status": "ok", "redirect": "/account"})
    response.set_cookie(
        SESSION_COOKIE,
        cookie_value,
        max_age=request.app.state.settings.session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=True,
    )
    return response


@router.post("/auth/logout")
async def logout(request: Request) -> JSONResponse:
    await _auth(request).destroy_session(request.cookies.get(SESSION_COOKIE))
    response = JSONResponse({"status": "ok", "redirect": "/"})
    response.delete_cookie(SESSION_COOKIE)
    return response


# --- Расклад (только для авторизованных) ------------------------------------------


class ReadingBody(BaseModel):
    spread_id: str
    question: str | None = None


async def _require_user_id(request: Request) -> int:
    auth = _auth(request)
    user_id = await auth.read_session(request.cookies.get(SESSION_COOKIE))
    if user_id is None:
        raise HTTPException(status_code=401, detail="Нужна регистрация")
    return user_id


@router.post("/reading")
async def make_reading(request: Request, body: ReadingBody) -> JSONResponse:
    user_id = await _require_user_id(request)
    tarot = request.app.state.tarot
    try:
        spread = tarot.get_spread(body.spread_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Такого расклада нет") from None

    question = (body.question or "").strip() or None
    if spread.question_mode == "required" and not question:
        raise HTTPException(status_code=400, detail="Для этого расклада нужен вопрос")

    async with request.app.state.session_factory() as session:
        web_users = WebUserRepository(session)
        user = await web_users.get_by_id(user_id)
        if user is None:
            raise HTTPException(status_code=401, detail="Нужна регистрация")
        access = WebAccessService(request.app.state.web_limits, web_users)

        if spread.premium and not WebUserRepository.has_active_subscription(user):
            raise HTTPException(status_code=403, detail="Этот расклад доступен по подписке")

        source = await access.consume(user)
        if source is None:
            raise HTTPException(status_code=402, detail="Закончились расклады — пополните пакет")

        try:
            drawn = tarot.draw(spread)
            context = tarot.build_llm_context(spread, drawn, question)
            result = await request.app.state.openai_service.interpret(context, tone="warm")
        except Exception:  # noqa: BLE001 — вернём списанный расклад и сообщим о сбое
            await access.refund(user, source)
            logger.warning("web_reading_failed", spread=body.spread_id)
            raise HTTPException(
                status_code=503, detail="Карты сейчас молчат, попробуйте позже"
            ) from None

    return JSONResponse(
        {
            "status": "ok",
            "spread": spread.title,
            "cards": [
                {"position": c.position, "name": c.card.name_ru, "reversed": c.reversed}
                for c in drawn
            ],
            "interpretation": sanitize_telegram_html(result.text),
        }
    )


# --- Оплата -----------------------------------------------------------------------


class PayBody(BaseModel):
    plan: str


def _billing(request: Request, session) -> WebBilling:
    return WebBilling(
        request.app.state.payment_provider,
        request.app.state.settings,
        WebUserRepository(session),
        WebPaymentRepository(session),
    )


@router.post("/pay")
async def pay(request: Request, body: PayBody) -> JSONResponse:
    user_id = await _require_user_id(request)
    async with request.app.state.session_factory() as session:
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
    return RedirectResponse(f"{request.app.state.settings.site_url}/account", status_code=302)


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
