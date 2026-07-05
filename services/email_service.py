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
    """SMTP через stdlib: SMTP_SSL для порта 465, иначе STARTTLS.

    Письмо multipart: plain-text фолбэк + фирменная HTML-версия в стиле сайта
    (тёмная мистика с золотом). Код продублирован в теме — виден в уведомлении
    и вводится без открытия письма.
    """

    SUBJECT_TEMPLATE = "{code} — ваш код для входа в Arcana"
    BODY_TEMPLATE = (
        "Ваш код для входа в Arcana: {code}\n\n"
        "Код действует 10 минут. Если вы не запрашивали вход — просто "
        "проигнорируйте это письмо.\n\n"
        "— Arcana, расклады таро · arcanabot.ru"
    )
    # Вёрстка для почтовых клиентов: таблицы + инлайн-стили, без внешних картинок.
    # noqa для длинных строк не работает внутри строкового литерала — исключение в ruff per-file
    HTML_TEMPLATE = """\
<!doctype html>
<html lang="ru">
<body style="margin:0;padding:0;background-color:#0e0b18;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
         style="background-color:#0e0b18;padding:32px 12px;">
    <tr><td align="center">
      <table role="presentation" width="440" cellpadding="0" cellspacing="0"
             style="max-width:440px;width:100%;background-color:#1b1533;border:1px solid #2e2750;border-radius:18px;">
        <tr><td style="padding:34px 34px 28px;text-align:center;">

          <div style="font-family:Georgia,'Times New Roman',serif;font-size:26px;color:#f0ecf8;padding-bottom:6px;">
            &#10022; Arcana<span style="color:#c9a35c;">.</span>
          </div>
          <div style="font-family:Arial,sans-serif;font-size:13px;color:#aaa0c8;padding-bottom:26px;">
            расклады таро
          </div>

          <div style="font-family:Arial,sans-serif;font-size:15px;color:#f0ecf8;padding-bottom:18px;">
            &#128302; Ваш код для входа
          </div>

          <!-- Код: крупно, выделяется одним тапом -->
          <div style="background-color:#120d24;border:1px dashed #c9a35c;border-radius:14px;padding:22px 10px;margin:0 0 18px;">
            <span style="font-family:'Courier New',Courier,monospace;font-size:38px;font-weight:bold;letter-spacing:10px;color:#e8d29a;">{code}</span>
          </div>

          <div style="font-family:Arial,sans-serif;font-size:13px;line-height:1.6;color:#aaa0c8;padding-bottom:24px;">
            Код действует 10&nbsp;минут.<br>
            Если вы не запрашивали вход — просто проигнорируйте это письмо:
            без кода в ваш аккаунт никто не попадёт.
          </div>

          <div style="border-top:1px solid #2e2750;padding-top:18px;font-family:Arial,sans-serif;font-size:11.5px;line-height:1.6;color:#7d739c;">
            Arcana — инструмент саморефлексии, 18+<br>
            <a href="https://arcanabot.ru" style="color:#c9a35c;text-decoration:none;">arcanabot.ru</a>
          </div>

        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
"""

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
        message["Subject"] = self.SUBJECT_TEMPLATE.format(code=code)
        message["From"] = f"Arcana <{self.sender}>"
        message["To"] = email
        message.set_content(self.BODY_TEMPLATE.format(code=code))
        message.add_alternative(self.HTML_TEMPLATE.format(code=code), subtype="html")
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
