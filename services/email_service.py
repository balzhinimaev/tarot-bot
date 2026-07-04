"""Отправка кодов подтверждения на почту (вход на сайте).

Провайдеры: console (код в лог — dev) и smtp (stdlib smtplib в отдельном
потоке — без новых зависимостей). Выбор через EMAIL_PROVIDER в .env.
"""

import asyncio
import smtplib
from email.message import EmailMessage
from typing import Protocol

from core.config import Settings
from core.logging import get_logger

logger = get_logger(__name__)


class EmailError(Exception):
    """Не удалось отправить письмо."""


class EmailSender(Protocol):
    async def send_code(self, email: str, code: str) -> None: ...


class ConsoleEmailSender:
    """Dev-заглушка: печатает код в лог вместо отправки письма."""

    async def send_code(self, email: str, code: str) -> None:
        logger.info("email_console", email=email, code=code)


class SmtpEmailSender:
    """SMTP через stdlib: SMTP_SSL для порта 465, иначе STARTTLS."""

    SUBJECT = "Arcana: код подтверждения"
    BODY_TEMPLATE = (
        "Ваш код для входа в Arcana: {code}\n\n"
        "Код действует 10 минут. Если вы не запрашивали вход — просто "
        "проигнорируйте это письмо.\n\n"
        "— Arcana, расклады таро"
    )

    def __init__(self, host: str, port: int, user: str, password: str, sender: str) -> None:
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.sender = sender

    def _send_sync(self, message: EmailMessage) -> None:
        if self.port == 465:
            with smtplib.SMTP_SSL(self.host, self.port, timeout=15) as smtp:
                if self.user:
                    smtp.login(self.user, self.password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
                smtp.starttls()
                if self.user:
                    smtp.login(self.user, self.password)
                smtp.send_message(message)

    async def send_code(self, email: str, code: str) -> None:
        message = EmailMessage()
        message["Subject"] = self.SUBJECT
        message["From"] = self.sender
        message["To"] = email
        message.set_content(self.BODY_TEMPLATE.format(code=code))
        try:
            await asyncio.to_thread(self._send_sync, message)
        except (smtplib.SMTPException, OSError) as e:
            logger.warning("email_send_failed", email=email, error=type(e).__name__)
            raise EmailError(str(e)) from e
        logger.info("email_sent", email=email)


def build_email_sender(settings: Settings) -> EmailSender:
    if settings.email_provider == "smtp" and settings.smtp_host and settings.email_from:
        return SmtpEmailSender(
            host=settings.smtp_host,
            port=settings.smtp_port,
            user=settings.smtp_user,
            password=settings.smtp_password,
            sender=settings.email_from,
        )
    return ConsoleEmailSender()
