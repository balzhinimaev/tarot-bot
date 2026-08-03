"""Конфигурация приложения. Все значения берутся из переменных окружения (.env)."""

from functools import lru_cache
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from core.prompts import DEFAULT_SYSTEM_PROMPT


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Telegram
    bot_token: str
    bot_mode: str = "polling"  # polling | webhook
    webhook_base_url: str = ""
    webhook_secret: str = "change-me"
    bot_username: str = ""
    # NoDecode: разбираем «1,2,3» сами в валидаторе, а не как JSON
    admin_ids: Annotated[list[int], NoDecode] = []

    # OpenAI
    openai_api_key: str
    openai_model: str = "gpt-5-mini"
    openai_max_output_tokens: int = 8000
    # Расклады: medium — модель реально синтезирует карты между собой и с вопросом.
    # Reasoning-токены считаются в output (см. бюджет: ~1-3k на расклад).
    openai_reasoning_effort: str = "medium"
    # Тизер на лендинге — короткий и дешёвый, глубокое рассуждение не нужно.
    openai_reasoning_effort_teaser: str = "minimal"
    # Уточняющий вопрос по раскладу: короткий ответ, бюджет меньше основного
    openai_followup_max_output_tokens: int = 4000
    openai_price_input_per_1m: float = 0.13
    openai_price_output_per_1m: float = 1.00
    openai_timeout: float = 60.0
    tarot_system_prompt: str = DEFAULT_SYSTEM_PROMPT
    # Сколько последних раскладов подмешивать в контекст как «память»
    memory_readings_count: int = 3

    # Хранилища
    database_url: str = "postgresql+asyncpg://tarot:tarot@localhost:5432/tarot"
    redis_url: str = "redis://localhost:6379/0"

    # Лимиты и логика
    free_readings_per_day: int = 3
    # Сайт: холодному трафику даём 1 бесплатный расклад/день — стена ловит юзера
    # на пике интереса в конце первой сессии (тизер на лендинге — проба до входа).
    web_free_readings_per_day: int = 1
    timezone: str = "Europe/Moscow"
    throttle_interval: float = 0.7

    # Монетизация: цены в Telegram Stars (XTR)
    price_sub_week_stars: int = 99
    price_sub_month_stars: int = 249
    price_pack_5_stars: int = 75
    price_pack_15_stars: int = 179

    # --- Веб-продукт (arcanabot.ru) ---
    # Базовый URL сайта без слэша на конце — для ссылок возврата с оплаты.
    # По умолчанию совпадает с webhook_base_url (тот же домен).
    site_base_url: str = ""
    # Цены тарифов на сайте, в рублях (placeholder — поправьте под реальные)
    price_single_rub: int = 69  # tripwire: 1 расклад, входной микро-платёж
    price_sub_week_rub: int = 199
    price_sub_month_rub: int = 499
    price_pack_5_rub: int = 149
    price_pack_15_rub: int = 349

    # Бесплатное гадание по дате рождения (тизер на лендинге)
    # Жёсткий потолок гаданий с одного IP в сутки — анти-абьюз поверх cookie
    teaser_ip_daily_cap: int = 10
    # Короткий ответ — держим стоимость низкой
    teaser_max_output_tokens: int = 700

    # Вход на сайте по почте (passwordless: код на email)
    # Провайдер: console (код в лог, для dev) | smtp
    email_provider: str = "console"
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    # Адрес отправителя, например noreply@arcanabot.ru
    email_from: str = ""
    # Длина кода и время жизни, секунды
    email_code_length: int = 6
    email_code_ttl: int = 600
    # Лимиты запроса кода: на адрес и на IP в час
    email_per_address_hourly: int = 5
    email_per_ip_hourly: int = 20
    # Время жизни веб-сессии, дней
    session_ttl_days: int = 30
    # Демо-вход (модерация ЮKassa и т.п.): почта входит фиксированным кодом,
    # письмо не отправляется. Пустые значения — демо-вход выключен.
    demo_login_email: str = ""
    demo_login_code: str = ""

    # Реактивационная рассылка (крон пн/пт). Кого возвращаем и как часто.
    # Не трогаем тех, кто зарегистрировался только что (дать шанс самому вернуться)
    reactivation_min_age_days: int = 2
    # «Спящий» = не делал раскладов за столько дней
    reactivation_inactive_days: int = 7
    # Не слать одному человеку чаще, чем раз в столько дней (пн+пт → максимум 1/нед)
    reactivation_cooldown_days: int = 6
    # Совсем перестать писать после стольких писем (уважение к неответившим)
    reactivation_max_sends: int = 4
    # Потолок писем за один запуск — предохранитель от массовой отправки
    reactivation_batch_cap: int = 300
    # Всегда пропускаемые адреса (через запятую); плюс встроенно @arcanabot.ru
    reactivation_suppress_emails: str = ""

    # Платежи на сайте: stub (заглушка для dev) | yookassa
    web_payment_provider: str = "stub"
    yookassa_shop_id: str = ""
    yookassa_secret_key: str = ""
    # Бонусных раскладов за приглашённого друга (обоим участникам)
    referral_bonus_readings: int = 2
    # Курс выплаты за 1 Star в USD — для unit-экономики в админке
    stars_to_usd: float = 0.013
    # Темп рассылки, сообщений в секунду (лимит Telegram ~30/с)
    broadcast_per_second: float = 20.0
    # Контакт поддержки для /paysupport (например @username)
    support_contact: str = ""
    # Счётчик Яндекс Метрики на лендинге (пусто — не подключать)
    yandex_metrika_id: str = ""

    log_level: str = "INFO"

    @field_validator("admin_ids", mode="before")
    @classmethod
    def parse_admin_ids(cls, value: object) -> object:
        # ADMIN_IDS=1,2,3 — список через запятую
        if isinstance(value, str):
            return [int(x) for x in value.split(",") if x.strip()]
        return value

    @property
    def webhook_path(self) -> str:
        return "/webhook/telegram"

    @property
    def webhook_url(self) -> str:
        return f"{self.webhook_base_url}{self.webhook_path}"

    @property
    def site_url(self) -> str:
        """Базовый URL сайта без слэша. Падает обратно на webhook_base_url."""
        return (self.site_base_url or self.webhook_base_url).rstrip("/")

    @property
    def signing_secret(self) -> str:
        """Секрет для HMAC-подписи cookie (тизер, сессии). Тот же, что у вебхука."""
        return self.webhook_secret


@lru_cache
def get_settings() -> Settings:
    # Обязательные поля приходят из окружения — mypy этого не видит
    return Settings()  # type: ignore[call-arg]
