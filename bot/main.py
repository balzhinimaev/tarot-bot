"""Входная точка бота.

BOT_MODE=polling — локальная разработка, бот сам забирает апдейты.
BOT_MODE=webhook — апдейты принимает сервис web (web/app.py), этот процесс не нужен.
"""

import asyncio

from bot.setup import create_bot, create_dispatcher, on_startup
from core.config import get_settings
from core.logging import get_logger, setup_logging


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    logger = get_logger(__name__)

    if settings.bot_mode == "webhook":
        # В webhook-режиме апдейты обслуживает сервис web — просто ждём,
        # чтобы контейнер не уходил в crash-loop
        logger.info("bot_idle_webhook_mode", hint="апдейты принимает сервис web")
        await asyncio.Event().wait()
        return

    bot = create_bot(settings)
    dp = create_dispatcher(settings)
    dp.startup.register(on_startup)

    # Перед polling убираем вебхук, если он был установлен ранее
    await bot.delete_webhook(drop_pending_updates=False)
    logger.info("bot_starting", mode="polling")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
