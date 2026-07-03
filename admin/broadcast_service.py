"""Рассылка сообщения всем пользователям через copy_message.

copy_message сохраняет любой контент (текст, фото, видео), но не привязывает
сообщение к боту-источнику. Темп ограничен снизу настройкой BROADCAST_PER_SECOND:
Telegram разрешает ~30 сообщений/сек, при превышении присылает RetryAfter.
"""

import asyncio
from dataclasses import dataclass

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

from core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class BroadcastReport:
    sent: int = 0
    blocked: int = 0  # пользователь заблокировал бота
    failed: int = 0  # прочие ошибки (удалённый аккаунт и т.п.)

    @property
    def total(self) -> int:
        return self.sent + self.blocked + self.failed


class BroadcastService:
    def __init__(self, per_second: float) -> None:
        self.delay = 1.0 / per_second if per_second > 0 else 0.0

    async def _send_one(self, bot: Bot, tg_id: int, from_chat_id: int, message_id: int) -> None:
        try:
            await bot.copy_message(chat_id=tg_id, from_chat_id=from_chat_id, message_id=message_id)
        except TelegramRetryAfter as exc:
            # Упёрлись в лимит Telegram — ждём, сколько просят, и пробуем ещё раз
            await asyncio.sleep(exc.retry_after)
            await bot.copy_message(chat_id=tg_id, from_chat_id=from_chat_id, message_id=message_id)

    async def run(
        self, bot: Bot, tg_ids: list[int], from_chat_id: int, message_id: int
    ) -> BroadcastReport:
        report = BroadcastReport()
        for tg_id in tg_ids:
            try:
                await self._send_one(bot, tg_id, from_chat_id, message_id)
                report.sent += 1
            except TelegramForbiddenError:
                report.blocked += 1
            except Exception as exc:  # noqa: BLE001 — одна ошибка не должна останавливать рассылку
                report.failed += 1
                logger.warning("broadcast_send_failed", tg_id=tg_id, error=str(exc))
            await asyncio.sleep(self.delay)
        logger.info(
            "broadcast_finished",
            sent=report.sent,
            blocked=report.blocked,
            failed=report.failed,
        )
        return report
