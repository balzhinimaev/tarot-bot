"""Сборка бота и диспетчера. Используется и для polling, и для webhook."""

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import BotCommand, BotCommandScopeChat, ErrorEvent
from redis.asyncio import Redis

from admin import handlers as admin_handlers
from bot.handlers import help as help_handlers
from bot.handlers import history, menu, payments, profile, readings, start
from bot.middlewares.db_session import DbSessionMiddleware
from bot.middlewares.throttling import ThrottlingMiddleware
from core.config import Settings, get_settings
from core.logging import get_logger
from core.plans import build_plans
from db.base import create_engine, create_session_factory
from services.card_image_service import CardImageService
from services.limit_service import LimitService
from services.openai_service import OpenAIService
from services.tarot_service import TarotService

logger = get_logger(__name__)

BOT_COMMANDS = [
    BotCommand(command="menu", description="🃏 Выбрать расклад"),
    BotCommand(command="history", description="📜 Последние расклады"),
    BotCommand(command="premium", description="💎 Подписка и пакеты"),
    BotCommand(command="profile", description="👤 Профиль и настройки"),
    BotCommand(command="help", description="ℹ️ Справка"),
    BotCommand(command="paysupport", description="🛟 Поддержка по платежам"),
]


def create_bot(settings: Settings) -> Bot:
    return Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_dispatcher(settings: Settings) -> Dispatcher:
    storage = RedisStorage.from_url(settings.redis_url)
    dp = Dispatcher(storage=storage)

    engine = create_engine()
    session_factory = create_session_factory(engine)
    redis = Redis.from_url(settings.redis_url)
    limits = LimitService(
        redis, free_per_day=settings.free_readings_per_day, timezone=settings.timezone
    )
    plans = build_plans(settings)

    # Зависимости, доступные хендлерам по имени аргумента
    dp["settings"] = settings
    dp["tarot"] = TarotService()
    dp["openai_service"] = OpenAIService(settings)
    dp["card_images"] = CardImageService(redis)
    dp["limits"] = limits
    dp["plans"] = plans
    dp["session_factory"] = session_factory
    dp["engine"] = engine

    # Порядок важен: сначала антифлуд, потом сессия БД
    dp.update.outer_middleware(ThrottlingMiddleware(interval=settings.throttle_interval))
    dp.update.outer_middleware(DbSessionMiddleware(session_factory, limits, plans))

    # Админ-роутер первым (защищён IsAdmin), фолбэк-роутер help — последним
    dp.include_routers(
        admin_handlers.router,
        start.router,
        menu.router,
        readings.router,
        payments.router,
        profile.router,
        history.router,
        help_handlers.router,
    )

    @dp.errors()
    async def on_error(event: ErrorEvent, bot: Bot) -> None:
        """Логируем ошибку и шлём алерт админам — бот не должен падать молча."""
        logger.exception("update_processing_failed", exception=str(event.exception))
        for admin_id in settings.admin_ids:
            try:
                await bot.send_message(
                    admin_id,
                    f"⚠️ Ошибка в боте:\n<code>{type(event.exception).__name__}: "
                    f"{str(event.exception)[:500]}</code>",
                )
            except Exception:  # noqa: BLE001 — алерт не должен ронять обработку
                logger.warning("admin_alert_failed", admin_id=admin_id)

    return dp


async def on_startup(bot: Bot) -> None:
    await bot.set_my_commands(BOT_COMMANDS)
    # Админам — расширенный список команд (только в их личных чатах)
    admin_commands = [BotCommand(command="admin", description="🛠 Админ-панель"), *BOT_COMMANDS]
    for admin_id in get_settings().admin_ids:
        try:
            await bot.set_my_commands(admin_commands, scope=BotCommandScopeChat(chat_id=admin_id))
        except Exception:  # noqa: BLE001 — админ мог ещё не открыть чат с ботом
            logger.warning("admin_commands_set_failed", admin_id=admin_id)
