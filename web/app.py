"""FastAPI-приложение: лендинг, тизерное гадание, регистрация и оплата на сайте,
UTM-аналитика и вебхук Telegram. Сервисы складываются в app.state в lifespan."""

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.types import Update
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from bot.setup import create_bot, create_dispatcher, on_startup
from core.config import get_settings
from core.logging import get_logger, setup_logging
from core.personalization import (
    LIFE_PATH_ARCHETYPES,
    SIGN_EMOJI,
    SIGN_TRAITS,
    life_path_number,
    matrix_highlights,
    zodiac_sign,
)
from core.prompts import TONE_TITLES
from core.web_plans import build_web_plans
from db.base import create_engine, create_session_factory
from db.repositories import LandingRepository, SubscriptionRepository, UserRepository
from services.access_service import AccessService
from services.email_service import build_email_sender
from services.limit_service import LimitService
from services.openai_service import OpenAIService
from services.payment_web_service import build_payment_provider
from services.tarot_service import TarotService
from services.teaser_service import TeaserService
from web.api import router as api_router
from web.auth import CurrentWebUser
from web.landing import UtmTags, build_start_payload, is_bot_user_agent

settings = get_settings()
setup_logging(settings.log_level)
logger = get_logger(__name__)

bot: Bot | None = None
dp: Dispatcher | None = None

_WEB_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=_WEB_DIR / "templates")
COVER_PATH = _WEB_DIR.parent / "assets" / "cover.jpg"
CARDS_DIR = _WEB_DIR.parent / "assets" / "cards"

# Популярные карты для секции «Что означают карты» на лендинге.
# Значения берём из базы знаний бота (tarot/card_lore.json) — уникальный контент.
_MEANING_CARD_IDS = (
    "major_00",  # Шут
    "major_06",  # Влюблённые
    "major_10",  # Колесо Фортуны
    "major_13",  # Смерть
    "major_16",  # Башня
    "major_17",  # Звезда
    "major_18",  # Луна
    "major_19",  # Солнце
)


def _first_sentences(text: str, limit: int = 200) -> str:
    """Первые предложения текста, не длиннее limit символов."""
    out = ""
    for part in text.replace("!", ".").split("."):
        candidate = f"{out}{part.strip()}. "
        if len(candidate) > limit and out:
            break
        out = candidate
    return out.strip()


def _load_landing_meanings() -> list[dict[str, str]]:
    """Читает lore один раз при старте; без файла секция просто не рендерится."""
    import json

    lore_path = _WEB_DIR.parent / "tarot" / "card_lore.json"
    cards_path = _WEB_DIR.parent / "tarot" / "cards.json"
    try:
        lore = json.loads(lore_path.read_text(encoding="utf-8"))
        cards = {c["id"]: c for c in json.loads(cards_path.read_text(encoding="utf-8"))["cards"]}
        return [
            {
                "id": cid,
                "name": cards[cid]["name_ru"],
                "archetype": lore[cid]["archetype"],
                "meaning": _first_sentences(lore[cid]["domains"]["general"]["upright"]),
            }
            for cid in _MEANING_CARD_IDS
            if cid in lore and cid in cards
        ]
    except Exception:  # noqa: BLE001 — контентная секция не критичнее страницы
        return []


LANDING_CARD_MEANINGS = _load_landing_meanings()

_SUIT_TITLES = {
    "major": "Старшие арканы",
    "cups": "Кубки",
    "wands": "Жезлы",
    "swords": "Мечи",
    "pentacles": "Пентакли",
}

_DOMAIN_TITLES = {
    "general": "Общее значение",
    "love": "Любовь и отношения",
    "career": "Работа и карьера",
    "money": "Деньги",
    "spirituality": "Духовный смысл",
}


def _load_card_pages() -> tuple[dict[str, dict], list[str]]:
    """SEO-справочник: полный лор всех 78 карт для страниц /cards/<id>.

    Возвращает (id → данные карты, порядок id как в колоде). Без файлов
    лора раздел просто отключается (роуты отдадут 404).
    """
    import json

    lore_path = _WEB_DIR.parent / "tarot" / "card_lore.json"
    cards_path = _WEB_DIR.parent / "tarot" / "cards.json"
    try:
        lore = json.loads(lore_path.read_text(encoding="utf-8"))
        cards = json.loads(cards_path.read_text(encoding="utf-8"))["cards"]
        pages: dict[str, dict] = {}
        order: list[str] = []
        for c in cards:
            cid = c["id"]
            if cid not in lore:
                continue
            entry = lore[cid]
            domains = [
                {"key": key, "title": title, **entry["domains"][key]}
                for key, title in _DOMAIN_TITLES.items()
                if key in entry.get("domains", {})
            ]
            pages[cid] = {
                "id": cid,
                "name": c["name_ru"],
                "suit": _SUIT_TITLES.get(cid.split("_")[0], "Карты"),
                "archetype": entry.get("archetype", ""),
                "element": entry.get("element", ""),
                "astrology": entry.get("astrology", ""),
                "numerology": entry.get("numerology", ""),
                "advice": entry.get("advice_angle", ""),
                "shadow": entry.get("shadow", ""),
                "imagery": entry.get("imagery", ""),
                "domains": domains,
            }
            order.append(cid)
        return pages, order
    except Exception:  # noqa: BLE001 — SEO-раздел не критичнее приложения
        return {}, []


CARD_PAGES, CARD_ORDER = _load_card_pages()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot, dp
    engine = create_engine()
    app.state.session_factory = create_session_factory(engine)

    # Сервисы сайта: тизер, авторизация, расклады, оплата
    redis = Redis.from_url(settings.redis_url)
    tarot = TarotService()
    openai_service = OpenAIService(settings)
    app.state.settings = settings
    app.state.redis = redis
    app.state.tz = ZoneInfo(settings.timezone)
    app.state.tarot = tarot
    app.state.openai_service = openai_service
    app.state.teaser_service = TeaserService(
        tarot,
        openai_service,
        settings.teaser_max_output_tokens,
        reasoning_effort=settings.openai_reasoning_effort_teaser,
    )
    app.state.email_sender = build_email_sender(settings)
    app.state.payment_provider = build_payment_provider(settings)
    # Единый дневной лимит с ботом: счётчики по users.id в общем Redis
    app.state.limits = LimitService(
        redis,
        free_per_day=settings.web_free_readings_per_day,
        timezone=settings.timezone,
    )

    if settings.bot_mode == "webhook":
        bot = create_bot(settings)
        dp = create_dispatcher(settings)
        await on_startup(bot)
        await bot.set_webhook(
            url=settings.webhook_url,
            secret_token=settings.webhook_secret,
            drop_pending_updates=False,
        )
        logger.info("webhook_set", url=settings.webhook_url)
    yield
    if bot is not None:
        await bot.delete_webhook()
        await bot.session.close()
    await redis.aclose()
    await engine.dispose()


app = FastAPI(title="Arcana", lifespan=lifespan)
app.include_router(api_router)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


@app.get("/health")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.post(settings.webhook_path)
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict[str, bool]:
    """Принимает апдейты от Telegram. Секретный заголовок защищает от подделки."""
    if bot is None or dp is None:
        raise HTTPException(status_code=503, detail="Bot is not running in webhook mode")
    if x_telegram_bot_api_secret_token != settings.webhook_secret:
        raise HTTPException(status_code=403, detail="Invalid secret token")

    update = Update.model_validate(await request.json(), context={"bot": bot})
    await dp.feed_update(bot, update)
    return {"ok": True}


# --- Лендинг (Фаза 4) ----------------------------------------------------------


def _utm_from_request(request: Request) -> UtmTags:
    query = request.query_params
    return UtmTags(
        source=query.get("utm_source"),
        medium=query.get("utm_medium"),
        campaign=query.get("utm_campaign"),
        content=query.get("utm_content"),
    )


def _cut(value: str | None, limit: int) -> str | None:
    if not value:
        return None
    return value[:limit]


async def _record_event(
    session: AsyncSession, request: Request, event: str, payload: str, utm: UtmTags
) -> None:
    """Пишет событие аналитики. Сбой записи не должен ломать страницу."""
    if is_bot_user_agent(request.headers.get("user-agent")):
        return
    try:
        await LandingRepository(session).add_event(
            event=event,
            payload=payload,
            utm_source=_cut(utm.source, 64),
            utm_medium=_cut(utm.medium, 64),
            utm_campaign=_cut(utm.campaign, 64),
            utm_content=_cut(utm.content, 64),
            referer=_cut(request.headers.get("referer"), 256),
        )
    except Exception:  # noqa: BLE001 — аналитика не критичнее самой страницы
        logger.warning("landing_event_failed", event_type=event, payload=payload)


@app.get("/", response_class=HTMLResponse)
async def landing(request: Request, session: SessionDep) -> HTMLResponse:
    """Лендинг. UTM-метки из ссылки превращаются в deep-link payload для /start."""
    utm = _utm_from_request(request)
    payload = build_start_payload(utm)
    await _record_event(session, request, "visit", payload, utm)
    # Все CTA ведут в веб-кабинет через /go (запись клика), UTM сохраняются
    go_url = f"/go?{request.url.query}" if request.url.query else "/go"
    return templates.TemplateResponse(
        request,
        "landing.html",
        {
            "go_url": go_url,
            "base_url": str(request.base_url),
            "free_per_day": settings.web_free_readings_per_day,
            "bot_username": settings.bot_username,
            "support_contact": settings.support_contact,
            "metrika_id": settings.yandex_metrika_id,
            "card_meanings": LANDING_CARD_MEANINGS,
            "plans": list(build_web_plans(settings).values()),
        },
    )


@app.get("/go")
async def go_to_web_app(request: Request, session: SessionDep) -> RedirectResponse:
    """Фиксирует клик по CTA и уводит в веб-кабинет (вход по почте).

    Трафик ведём на веб-версию, не в Telegram: бот живёт сам по себе.
    UTM доезжают до /register и при верификации кода становятся source
    юзера (`web-<lp-payload>`) — воронка в админке продолжает работать.
    """
    utm = _utm_from_request(request)
    payload = build_start_payload(utm)
    await _record_event(session, request, "click", payload, utm)
    target = f"/register?{request.url.query}" if request.url.query else "/register"
    return RedirectResponse(target, status_code=302)


@app.get("/cards", response_class=HTMLResponse)
async def cards_index(request: Request) -> HTMLResponse:
    """SEO-справочник: значения всех 78 карт, сгруппированные по мастям."""
    if not CARD_PAGES:
        raise HTTPException(status_code=404)
    groups: dict[str, list[dict]] = {}
    for cid in CARD_ORDER:
        card = CARD_PAGES[cid]
        groups.setdefault(card["suit"], []).append(card)
    return templates.TemplateResponse(
        request,
        "cards_index.html",
        {
            "groups": groups,
            "total": len(CARD_ORDER),
            "base_url": str(request.base_url),
            "support_contact": settings.support_contact,
            "metrika_id": settings.yandex_metrika_id,
        },
    )


@app.get("/cards/{card_id}", response_class=HTMLResponse)
async def card_page(request: Request, card_id: str) -> HTMLResponse:
    """Страница значения одной карты — уникальный контент из базы знаний."""
    card = CARD_PAGES.get(card_id)
    if card is None:
        raise HTTPException(status_code=404)
    idx = CARD_ORDER.index(card_id)
    prev_card = CARD_PAGES[CARD_ORDER[idx - 1]] if idx > 0 else None
    next_card = CARD_PAGES[CARD_ORDER[idx + 1]] if idx < len(CARD_ORDER) - 1 else None
    return templates.TemplateResponse(
        request,
        "card.html",
        {
            "card": card,
            "prev_card": prev_card,
            "next_card": next_card,
            "base_url": str(request.base_url),
            "support_contact": settings.support_contact,
            "metrika_id": settings.yandex_metrika_id,
        },
    )


@app.get("/matrix", response_class=HTMLResponse)
async def matrix_page(request: Request, session: SessionDep) -> HTMLResponse:
    """SEO-страница «Матрица судьбы»: публичный расчёт-тизер → воронка в кабинет."""
    utm = _utm_from_request(request)
    payload = build_start_payload(utm)
    await _record_event(session, request, "visit", payload, utm)
    go_url = f"/go?{request.url.query}" if request.url.query else "/go"
    return templates.TemplateResponse(
        request,
        "matrix.html",
        {
            "go_url": go_url,
            "base_url": str(request.base_url),
            "free_per_day": settings.web_free_readings_per_day,
            "support_contact": settings.support_contact,
            "metrika_id": settings.yandex_metrika_id,
        },
    )


@app.get("/sitemap.xml")
async def sitemap(request: Request) -> Response:
    base = str(request.base_url).rstrip("/")
    urls = [f"{base}/", f"{base}/cards", f"{base}/matrix", f"{base}/policy"]
    urls += [f"{base}/cards/{cid}" for cid in CARD_ORDER]
    body = '<?xml version="1.0" encoding="UTF-8"?>\n'
    body += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    body += "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls)
    body += "</urlset>\n"
    return Response(content=body, media_type="application/xml")


@app.get("/robots.txt")
async def robots(request: Request) -> Response:
    base = str(request.base_url).rstrip("/")
    body = (
        "User-agent: *\n"
        "Disallow: /app\n"
        "Disallow: /register\n"
        "Disallow: /api/\n"
        "Disallow: /go\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )
    return Response(content=body, media_type="text/plain")


@app.get("/register", response_class=HTMLResponse, response_model=None)
async def register_page(request: Request, user: CurrentWebUser) -> HTMLResponse | RedirectResponse:
    """Страница входа/регистрации по почте. Залогиненных уводим в кабинет."""
    if user is not None:
        return RedirectResponse("/app", status_code=302)
    return templates.TemplateResponse(
        request,
        "register.html",
        {
            "metrika_id": settings.yandex_metrika_id,
            "support_contact": settings.support_contact,
        },
    )


@app.get("/app", response_class=HTMLResponse, response_model=None)
async def app_page(request: Request, user: CurrentWebUser) -> HTMLResponse | RedirectResponse:
    """Кабинет: расклады, история, профиль, тарифы. Только для своих."""
    if user is None:
        return RedirectResponse("/register", status_code=302)
    async with request.app.state.session_factory() as session:
        access = AccessService(
            request.app.state.limits,
            UserRepository(session),
            SubscriptionRepository(session),
        )
        # user из зависимости привязан к закрытой сессии — перечитываем в своей
        fresh = await UserRepository(session).get_by_id(user.id)
        if fresh is None:
            return RedirectResponse("/register", status_code=302)
        status = await access.get_status(fresh)
    plans = list(build_web_plans(settings).values())
    spreads = list(request.app.state.tarot.spreads.values())
    # Эзотерический портрет (чистые формулы) — карточка в табе «Профиль»
    portrait = None
    if fresh.birth_date:
        sign = zodiac_sign(fresh.birth_date)
        element, quality = SIGN_TRAITS[sign]
        path = life_path_number(fresh.birth_date)
        portrait = {
            "sign": sign,
            "emoji": SIGN_EMOJI[sign],
            "element": element,
            "quality": quality,
            "path": path,
            "archetype": LIFE_PATH_ARCHETYPES[path],
            "matrix": matrix_highlights(fresh.birth_date),
        }
    return templates.TemplateResponse(
        request,
        "app.html",
        {
            "email": fresh.email,
            "display_name": fresh.display_name,
            "birth_date": fresh.birth_date.strftime("%d.%m.%Y") if fresh.birth_date else "",
            "tone": fresh.tone,
            "tones": TONE_TITLES,
            "status": status,
            "free_limit": settings.web_free_readings_per_day,
            "plans": plans,
            "spreads": spreads,
            "portrait": portrait,
            "metrika_id": settings.yandex_metrika_id,
            "support_contact": settings.support_contact,
        },
    )


@app.get("/account", include_in_schema=False)
async def account_redirect() -> RedirectResponse:
    """Старый адрес кабинета — на новый."""
    return RedirectResponse("/app", status_code=301)


@app.get("/policy", response_class=HTMLResponse)
async def policy(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "policy.html", {"support_contact": settings.support_contact}
    )


@app.get("/static/cover.jpg", include_in_schema=False)
async def cover() -> FileResponse:
    if not COVER_PATH.exists():
        raise HTTPException(status_code=404)
    return FileResponse(
        COVER_PATH,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )


# Имена файлов карт: major_00..major_21, <suit>_01..10 и _page/_knight/_queen/_king
_CARD_FILE_RE = re.compile(r"^[a-z]+_(?:\d{2}|page|knight|queen|king)\.jpg$")


def _card_file_response(base_dir: Path, name: str) -> FileResponse:
    """Картинка карты по whitelist-имени — защита от traversal."""
    if not _CARD_FILE_RE.match(name):
        raise HTTPException(status_code=404)
    path = base_dir / name
    if not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/static/cards/thumbs/{name}", include_in_schema=False)
async def card_thumb(name: str) -> FileResponse:
    """Лёгкие превью карт (см. scripts/make_landing_thumbs.py)."""
    return _card_file_response(CARDS_DIR / "thumbs", name)


@app.get("/static/cards/{name}", include_in_schema=False)
async def card_image(name: str) -> FileResponse:
    return _card_file_response(CARDS_DIR, name)
