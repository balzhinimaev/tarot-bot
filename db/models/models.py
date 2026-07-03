"""Модели БД. Subscriptions/Payments/Referrals созданы заранее под Фазу 2."""

from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str | None] = mapped_column(String(128))
    language_code: Mapped[str | None] = mapped_column(String(8))
    # Источник трафика из deep-link /start <source> — фиксируется один раз при регистрации
    source: Mapped[str | None] = mapped_column(String(128), index=True)
    # Тон толкований: warm | mystic | direct
    tone: Mapped[str] = mapped_column(String(16), default="warm", server_default="warm")
    # Персонализация раскладов (опционально): как обращаться и дата рождения
    display_name: Mapped[str | None] = mapped_column(String(64))
    birth_date: Mapped[date | None] = mapped_column(Date)
    # Статус: active | banned
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    # Купленные расклады (пакеты) — не сгорают
    paid_readings: Mapped[int] = mapped_column(default=0, server_default="0")
    # Бонусные расклады (рефералка и подарки) — не сгорают
    bonus_readings: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    readings: Mapped[list["Reading"]] = relationship(back_populates="user")


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (Index("ix_readings_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    spread_id: Mapped[str] = mapped_column(String(32))
    question: Mapped[str | None] = mapped_column(Text)
    # Выпавшие карты: JSON-строка вида [{"card_id": ..., "reversed": ..., "position": ...}]
    cards: Mapped[str] = mapped_column(Text)
    interpretation: Mapped[str | None] = mapped_column(Text)
    # Одно бесплатное уточнение по раскладу (null — ещё не использовано)
    follow_up_question: Mapped[str | None] = mapped_column(Text)
    follow_up_answer: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(default=0, server_default="0")
    # Стоимость запроса к OpenAI в USD — для unit-экономики
    cost_usd: Mapped[float] = mapped_column(Numeric(10, 6), default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="readings")


class Subscription(Base):
    """Заготовка под Фазу 2: подписки."""

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    plan: Mapped[str] = mapped_column(String(32))  # week | month | pack_5 и т.п.
    is_active: Mapped[bool] = mapped_column(default=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Payment(Base):
    """Платежи (Telegram Stars и др.)."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # Какой тариф куплен (id из core/plans.py)
    plan: Mapped[str | None] = mapped_column(String(32))
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(8))  # XTR | RUB | USDT ...
    provider: Mapped[str] = mapped_column(String(32))  # telegram_stars | yookassa | crypto
    status: Mapped[str] = mapped_column(String(16))  # pending | success | failed
    # Идемпотентный ключ (telegram_payment_charge_id) — защита от двойного зачисления
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Referral(Base):
    """Заготовка под Фазу 2: рефералы."""

    __tablename__ = "referrals"

    id: Mapped[int] = mapped_column(primary_key=True)
    inviter_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    invited_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    bonus_granted: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebUser(Base):
    """Пользователь сайта (регистрация по телефону). Отдельно от Telegram-User."""

    __tablename__ = "web_users"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    # Источник трафика с лендинга (UTM payload), фиксируется при регистрации
    source: Mapped[str | None] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    # Купленные расклады (пакеты) — не сгорают
    paid_readings: Mapped[int] = mapped_column(default=0, server_default="0")
    # Подписка-безлимит активна до этого момента (null — нет подписки)
    subscription_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebPayment(Base):
    """Платёж на сайте (ЮKassa и др.). Идемпотентность — по provider_payment_id."""

    __tablename__ = "web_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    web_user_id: Mapped[int] = mapped_column(ForeignKey("web_users.id"), index=True)
    plan: Mapped[str] = mapped_column(String(32))
    amount_rub: Mapped[int] = mapped_column()
    provider: Mapped[str] = mapped_column(String(32))  # yookassa | stub
    # id платежа на стороне провайдера — защита от двойного зачисления
    provider_payment_id: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16))  # pending | success | failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LandingEvent(Base):
    """События лендинга (Фаза 4): визиты страницы и клики по CTA-кнопке.

    payload — то, что уйдёт в deep-link /start <payload>; по нему события
    лендинга сопоставляются с users.source для воронки визит → клик → регистрация.
    """

    __tablename__ = "landing_events"
    __table_args__ = (Index("ix_landing_events_event_created", "event", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event: Mapped[str] = mapped_column(String(8))  # visit | click
    payload: Mapped[str] = mapped_column(String(64), index=True)
    utm_source: Mapped[str | None] = mapped_column(String(64))
    utm_medium: Mapped[str | None] = mapped_column(String(64))
    utm_campaign: Mapped[str | None] = mapped_column(String(64))
    utm_content: Mapped[str | None] = mapped_column(String(64))
    referer: Mapped[str | None] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
