"""Отправка SMS с кодом подтверждения. Провайдер выбирается в настройках.

ConsoleSmsSender печатает код в лог — для локальной разработки без затрат.
SmsRuSender шлёт через SMS.ru (https://sms.ru/api/send). Реальный ключ — в .env.
Оба бэкенда за общим протоколом SmsSender, чтобы код авторизации их не различал.
"""

from typing import Protocol

import httpx

from core.config import Settings
from core.logging import get_logger

logger = get_logger(__name__)


class SmsError(Exception):
    """Не удалось отправить SMS — авторизация показывает мягкую ошибку."""


class SmsSender(Protocol):
    async def send_code(self, phone: str, code: str) -> None: ...


class ConsoleSmsSender:
    """Dev-заглушка: код виден в логах сервиса, реальная SMS не уходит."""

    async def send_code(self, phone: str, code: str) -> None:
        logger.info("sms_console", phone=phone, code=code)


class SmsRuSender:
    SEND_URL = "https://sms.ru/sms/send"

    def __init__(self, api_id: str, sender: str = "") -> None:
        self.api_id = api_id
        self.sender = sender

    async def send_code(self, phone: str, code: str) -> None:
        params = {
            "api_id": self.api_id,
            "to": phone,
            "msg": f"Arcana: код подтверждения {code}",
            "json": "1",
        }
        if self.sender:
            params["from"] = self.sender
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(self.SEND_URL, params=params)
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("sms_ru_request_failed", error=str(exc))
            raise SmsError("sms_request_failed") from exc

        if data.get("status") != "OK":
            logger.warning("sms_ru_rejected", status=data.get("status_text"))
            raise SmsError(str(data.get("status_text") or "sms_rejected"))


def build_sms_sender(settings: Settings) -> SmsSender:
    if settings.sms_provider == "smsru" and settings.sms_ru_api_id:
        return SmsRuSender(settings.sms_ru_api_id, settings.sms_ru_from)
    return ConsoleSmsSender()
