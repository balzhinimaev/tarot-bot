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

# --- Реактивационное письмо (крон пн/пт возвращает «спящих») ---
_REACTIVATION_LINK = (
    "https://arcanabot.ru/register?utm_source=email&utm_medium=email&utm_campaign=reactivation"
)
REACTIVATION_SUBJECT = "Ваш расклад ждёт продолжения"
REACTIVATION_TEXT = (
    "Здравствуйте!\n\n"
    "Недавно вы заглядывали в Arcana и раскладывали карты. Иногда самый важный\n"
    "ответ приходит не с первого расклада, а когда возвращаешься с новым вопросом —\n"
    "тем, что по-настоящему не даёт покоя.\n\n"
    "Карты уже перетасованы. Новый расклад — бесплатно, каждый день:\n"
    f"{_REACTIVATION_LINK}\n\n"
    "Задайте вопрос своими словами и получите живое, личное толкование за 30 секунд.\n\n"
    "— Arcana, расклады таро · arcanabot.ru\n\n"
    "Вы получили это письмо, потому что регистрировались на arcanabot.ru.\n"
    "Не хотите писем — просто ответьте на это письмо словом «стоп».\n"
)
REACTIVATION_HTML = ("""\
<!doctype html>
<html lang="ru">
<body style="margin:0;padding:0;background-color:#0e0b18;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
         style="background-color:#0e0b18;padding:32px 12px;">
    <tr><td align="center">
      <table role="presentation" width="460" cellpadding="0" cellspacing="0"
             style="max-width:460px;width:100%;background-color:#1b1533;border:1px solid #2e2750;border-radius:18px;">
        <tr><td style="padding:36px 34px 30px;text-align:center;">

          <div style="font-family:Georgia,'Times New Roman',serif;font-size:26px;color:#f0ecf8;padding-bottom:4px;">
            &#10022; Arcana<span style="color:#c9a35c;">.</span>
          </div>
          <div style="font-family:Arial,sans-serif;font-size:13px;color:#aaa0c8;padding-bottom:26px;">
            расклады таро
          </div>

          <div style="font-family:Georgia,'Times New Roman',serif;font-size:22px;line-height:1.35;color:#f0ecf8;padding-bottom:18px;">
            Карты кое-что<br>не договорили
          </div>

          <div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.65;color:#c8c0e0;padding-bottom:14px;">
            Недавно вы заглядывали в&nbsp;Arcana и&nbsp;раскладывали карты. Иногда самый важный
            ответ приходит не&nbsp;с&nbsp;первого расклада&nbsp;&mdash; а&nbsp;когда возвращаешься
            с&nbsp;новым вопросом, тем, что по-настоящему не&nbsp;даёт покоя.
          </div>

          <div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.65;color:#e8d29a;padding-bottom:26px;">
            Карты уже перетасованы. Новый расклад&nbsp;&mdash; бесплатно, каждый день.
          </div>

          <table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 auto 24px;">
            <tr><td align="center" bgcolor="#c9a35c" style="border-radius:999px;">
              <a href="{link}" style="display:inline-block;padding:15px 40px;font-family:Arial,sans-serif;font-size:16px;font-weight:bold;color:#1a1326;text-decoration:none;border-radius:999px;">
                &#10022; Получить расклад &rarr;
              </a>
            </td></tr>
          </table>

          <div style="font-family:Arial,sans-serif;font-size:13px;line-height:1.6;color:#aaa0c8;padding-bottom:22px;">
            Задайте вопрос своими словами&nbsp;&mdash; и&nbsp;получите живое, личное
            толкование за&nbsp;30&nbsp;секунд.
          </div>

          <div style="border-top:1px solid #2e2750;padding-top:18px;font-family:Arial,sans-serif;font-size:11.5px;line-height:1.6;color:#7d739c;">
            Arcana&nbsp;&mdash; инструмент саморефлексии, 18+<br>
            <a href="https://arcanabot.ru" style="color:#c9a35c;text-decoration:none;">arcanabot.ru</a><br><br>
            Вы получили это письмо, потому что регистрировались на&nbsp;arcanabot.ru.<br>
            Не&nbsp;хотите писем&nbsp;&mdash; просто ответьте на&nbsp;него словом &laquo;стоп&raquo;.
          </div>

        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
""").replace("{link}", _REACTIVATION_LINK)


# --- Общая «карточка» кампанейских писем: те же цвета/вёрстка, разные тексты ---
_CAMPAIGN_HTML_TEMPLATE = """\
<!doctype html>
<html lang="ru">
<body style="margin:0;padding:0;background-color:#0e0b18;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
         style="background-color:#0e0b18;padding:32px 12px;">
    <tr><td align="center">
      <table role="presentation" width="460" cellpadding="0" cellspacing="0"
             style="max-width:460px;width:100%;background-color:#1b1533;border:1px solid #2e2750;border-radius:18px;">
        <tr><td style="padding:36px 34px 30px;text-align:center;">

          <div style="font-family:Georgia,'Times New Roman',serif;font-size:26px;color:#f0ecf8;padding-bottom:4px;">
            &#10022; Arcana<span style="color:#c9a35c;">.</span>
          </div>
          <div style="font-family:Arial,sans-serif;font-size:13px;color:#aaa0c8;padding-bottom:26px;">
            расклады таро
          </div>

          <div style="font-family:Georgia,'Times New Roman',serif;font-size:22px;line-height:1.35;color:#f0ecf8;padding-bottom:18px;">
            {headline}
          </div>

          <div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.65;color:#c8c0e0;padding-bottom:14px;">
            {body}
          </div>

          <div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.65;color:#e8d29a;padding-bottom:26px;">
            {accent}
          </div>

          <table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 auto 24px;">
            <tr><td align="center" bgcolor="#c9a35c" style="border-radius:999px;">
              <a href="{link}" style="display:inline-block;padding:15px 40px;font-family:Arial,sans-serif;font-size:16px;font-weight:bold;color:#1a1326;text-decoration:none;border-radius:999px;">
                {cta}
              </a>
            </td></tr>
          </table>

          <div style="border-top:1px solid #2e2750;padding-top:18px;font-family:Arial,sans-serif;font-size:11.5px;line-height:1.6;color:#7d739c;">
            Arcana&nbsp;&mdash; инструмент саморефлексии, 18+<br>
            <a href="https://arcanabot.ru" style="color:#c9a35c;text-decoration:none;">arcanabot.ru</a><br><br>
            Вы получили это письмо, потому что регистрировались на&nbsp;arcanabot.ru.<br>
            Не&nbsp;хотите писем&nbsp;&mdash; просто ответьте на&nbsp;него словом &laquo;стоп&raquo;.
          </div>

        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
"""

# --- Дожим брошенного чекаута (шлётся вебхуком payment.canceled, ≤1/сутки) ---
_PAYRECOVERY_LINK = (
    "https://arcanabot.ru/app?utm_source=email&utm_medium=email&utm_campaign=payrecovery"
)
PAYRECOVERY_SUBJECT = "Оплата не прошла — ваше толкование всё ещё ждёт"
PAYRECOVERY_TEXT = (
    "Здравствуйте!\n\n"
    "Вы начали оплату «{plan}», но она не завершилась — так бывает, если страница\n"
    "закрылась или банк отклонил операцию. Ничего не списано.\n\n"
    "Карты уже разложены под ваш вопрос — толкование держим для вас.\n"
    "Вернуться и завершить можно здесь:\n"
    f"{_PAYRECOVERY_LINK}\n\n"
    "Если оплата не проходит или деньги всё же списались — просто ответьте\n"
    "на это письмо, разберёмся и вернём.\n\n"
    "— Arcana, расклады таро · arcanabot.ru\n\n"
    "Вы получили это письмо, потому что начали оплату на arcanabot.ru.\n"
    "Не хотите писем — просто ответьте на это письмо словом «стоп».\n"
)
PAYRECOVERY_HTML = _CAMPAIGN_HTML_TEMPLATE.format(
    headline="Оплата не прошла&nbsp;&mdash;<br>толкование ждёт",
    body=(
        "Вы начали оплату &laquo;{plan}&raquo;, но&nbsp;она не&nbsp;завершилась&nbsp;&mdash; "
        "так бывает, если страница закрылась или банк отклонил операцию. "
        "Ничего не&nbsp;списано."
    ),
    accent="Карты уже разложены под&nbsp;ваш вопрос&nbsp;&mdash; мы держим толкование для&nbsp;вас.",
    link=_PAYRECOVERY_LINK,
    cta="Вернуться и&nbsp;завершить &rarr;",
)

# --- D1: назавтра после регистрации — «бесплатный расклад обновился» ---
_DAY1_LINK = "https://arcanabot.ru/register?utm_source=email&utm_medium=email&utm_campaign=day1"
DAY1_SUBJECT = "Ваш бесплатный расклад обновился"
DAY1_TEXT = (
    "Здравствуйте!\n\n"
    "Карты отдохнули — ваш бесплатный расклад на сегодня снова доступен.\n"
    "Вчерашняя ситуация наверняка получила продолжение: спросите карты,\n"
    "что изменилось, или задайте новый вопрос.\n\n"
    f"{_DAY1_LINK}\n\n"
    "Каждый день — один расклад бесплатно.\n\n"
    "— Arcana, расклады таро · arcanabot.ru\n\n"
    "Вы получили это письмо, потому что регистрировались на arcanabot.ru.\n"
    "Не хотите писем — просто ответьте на это письмо словом «стоп».\n"
)
DAY1_HTML = _CAMPAIGN_HTML_TEMPLATE.format(
    headline="Карты отдохнули&nbsp;&mdash;<br>и снова готовы",
    body=(
        "Ваш бесплатный расклад на&nbsp;сегодня обновился. Вчерашняя ситуация "
        "наверняка получила продолжение&nbsp;&mdash; спросите карты, что изменилось, "
        "или задайте новый вопрос."
    ),
    accent="Каждый день&nbsp;&mdash; один расклад бесплатно.",
    link=_DAY1_LINK,
    cta="&#10022; Разложить карты &rarr;",
)


class EmailError(Exception):
    """Не удалось отправить письмо."""


class EmailSender(Protocol):
    async def send_code(self, email: str, code: str) -> None: ...
    async def send_reactivation(self, email: str) -> None: ...
    async def send_payment_recovery(self, email: str, plan_title: str) -> None: ...
    async def send_day1(self, email: str) -> None: ...


class ConsoleEmailSender:
    """Dev-заглушка: печатает код в лог вместо отправки письма."""

    async def send_code(self, email: str, code: str) -> None:
        logger.info("email_console", email=email, code=code)

    async def send_reactivation(self, email: str) -> None:
        logger.info("email_console_reactivation", email=email)

    async def send_payment_recovery(self, email: str, plan_title: str) -> None:
        logger.info("email_console_payrecovery", email=email, plan=plan_title)

    async def send_day1(self, email: str) -> None:
        logger.info("email_console_day1", email=email)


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

    def _build(self, to: str, subject: str, text: str, html: str) -> EmailMessage:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = f"Arcana <{self.sender}>"
        message["To"] = to
        message["Reply-To"] = self.sender
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        return message

    async def _send(self, message: EmailMessage, email: str, event: str) -> None:
        try:
            await asyncio.to_thread(self._send_sync, message)
        except (smtplib.SMTPException, OSError) as e:
            logger.warning("email_send_failed", email=email, kind=event, error=type(e).__name__)
            raise EmailError(str(e)) from e
        logger.info(event, email=email)

    async def send_code(self, email: str, code: str) -> None:
        message = self._build(
            email,
            self.SUBJECT_TEMPLATE.format(code=code),
            self.BODY_TEMPLATE.format(code=code),
            self.HTML_TEMPLATE.format(code=code),
        )
        await self._send(message, email, "email_sent")

    async def send_reactivation(self, email: str) -> None:
        message = self._build(
            email,
            REACTIVATION_SUBJECT,
            REACTIVATION_TEXT,
            REACTIVATION_HTML,
        )
        await self._send(message, email, "email_reactivation_sent")

    async def send_payment_recovery(self, email: str, plan_title: str) -> None:
        message = self._build(
            email,
            PAYRECOVERY_SUBJECT,
            PAYRECOVERY_TEXT.format(plan=plan_title),
            PAYRECOVERY_HTML.replace("{plan}", plan_title),
        )
        await self._send(message, email, "email_payrecovery_sent")

    async def send_day1(self, email: str) -> None:
        message = self._build(email, DAY1_SUBJECT, DAY1_TEXT, DAY1_HTML)
        await self._send(message, email, "email_day1_sent")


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
