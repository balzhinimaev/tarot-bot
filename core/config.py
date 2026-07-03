"""Конфигурация приложения. Все значения берутся из переменных окружения (.env)."""

from functools import lru_cache
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Системный промпт таролога. Редактируется здесь или переопределяется
# переменной окружения TAROT_SYSTEM_PROMPT.
DEFAULT_SYSTEM_PROMPT = """\
Ты — опытный таролог с многолетней практикой. Твой стиль — тёплый,
образный, но понятный. Ты делаешь расклад на основе выпавших карт и
вопроса человека.

Правила:
- Всегда связывай каждую карту с конкретным вопросом и позицией в раскладе.
- Говори образно, но без воды; давай практичный смысл, а не общие фразы.
- Учитывай прямое/перевёрнутое положение карты.
- Структурируй ответ: по каждой карте — затем общий вывод.
- НЕ давай медицинских, юридических и финансовых директив и диагнозов.
- Подавай расклад как инструмент саморефлексии и взгляд под новым углом,
  а не как предсказание судьбы.
- Пиши на русском, тёплым уважительным тоном.\
"""

# Дополнения к промпту в зависимости от выбранного пользователем тона
TONE_PROMPTS: dict[str, str] = {
    "warm": "Тон ответа: тёплый и поддерживающий, как разговор с мудрым другом.",
    "mystic": "Тон ответа: мистический и атмосферный, с образами стихий и символов.",
    "direct": "Тон ответа: прямой и конкретный, по делу, без лишних украшений.",
}

TONE_TITLES: dict[str, str] = {
    "warm": "🌞 Тёплый",
    "mystic": "🔮 Мистический",
    "direct": "🎯 Прямой",
}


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
    # gpt-5-mini — reasoning-модель: токены «думанья» съедают бюджет вывода.
    # Для таро глубокое рассуждение не нужно — важен богатый текст, поэтому minimal.
    openai_reasoning_effort: str = "minimal"
    openai_price_input_per_1m: float = 0.13
    openai_price_output_per_1m: float = 1.00
    openai_timeout: float = 60.0
    tarot_system_prompt: str = DEFAULT_SYSTEM_PROMPT

    # Хранилища
    database_url: str = "postgresql+asyncpg://tarot:tarot@localhost:5432/tarot"
    redis_url: str = "redis://localhost:6379/0"

    # Лимиты и логика
    free_readings_per_day: int = 3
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
    price_sub_week_rub: int = 199
    price_sub_month_rub: int = 499
    price_pack_5_rub: int = 149
    price_pack_15_rub: int = 349

    # Бесплатное гадание по дате рождения (тизер на лендинге)
    # Жёсткий потолок гаданий с одного IP в сутки — анти-абьюз поверх cookie
    teaser_ip_daily_cap: int = 10
    # Короткий ответ — держим стоимость низкой
    teaser_max_output_tokens: int = 700

    # Регистрация по телефону + SMS
    # Провайдер SMS: console (печатает код в лог, для dev) | smsru
    sms_provider: str = "console"
    sms_ru_api_id: str = ""
    # Отправитель (одобренное в SMS.ru имя), пусто — дефолтное имя провайдера
    sms_ru_from: str = ""
    # Длина кода и время жизни, секунды
    sms_code_length: int = 5
    sms_code_ttl: int = 300
    # Лимиты запроса кода: на телефон и на IP в час
    sms_per_phone_hourly: int = 5
    sms_per_ip_hourly: int = 20
    # Время жизни веб-сессии, дней
    session_ttl_days: int = 30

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
