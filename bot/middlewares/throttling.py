"""Антифлуд-мидлварь: ограничивает частоту сообщений и колбэков от пользователя."""

import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from bot import texts


def _is_payment_update(event: TelegramObject) -> bool:
    """Платёжные апдейты нельзя гасить: pre_checkout ждёт ответа 10 секунд,
    а successful_payment приходит сразу за ним — потеря = деньги списаны без зачисления."""
    if not isinstance(event, Update):
        return False
    if event.pre_checkout_query is not None:
        return True
    return event.message is not None and event.message.successful_payment is not None


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self, interval: float = 0.7) -> None:
        self.interval = interval
        self._last_seen: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None or _is_payment_update(event):
            return await handler(event, data)

        now = time.monotonic()
        last = self._last_seen.get(user.id, 0.0)
        self._last_seen[user.id] = now

        if now - last < self.interval:
            # Слишком часто — молча гасим, на колбэк отвечаем тостом
            if isinstance(event, CallbackQuery):
                await event.answer(texts.THROTTLED.replace("⏳ ", ""), show_alert=False)
            elif isinstance(event, Message):
                pass  # не отвечаем на каждый флуд-месседж, чтобы не флудить самим
            return None

        # Простейшая защита словаря от разрастания
        if len(self._last_seen) > 100_000:
            self._last_seen.clear()

        return await handler(event, data)
