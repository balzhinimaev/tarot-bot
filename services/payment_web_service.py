"""Оплата на сайте: провайдеры (ЮKassa / dev-заглушка) и начисление покупок.

Провайдер создаёт платёж и отдаёт confirmation_url, куда уводим пользователя.
Подтверждение приходит вебхуком/возвратом → WebBilling.fulfill начисляет покупку
ровно один раз (идемпотентность по provider_payment_id в таблице web_payments).
"""

import secrets
from dataclasses import dataclass
from typing import Protocol

import httpx

from core.config import Settings
from core.logging import get_logger
from core.web_plans import WebPlan, build_web_plans
from db.repositories import PaymentRepository, SubscriptionRepository, UserRepository

logger = get_logger(__name__)


@dataclass(frozen=True)
class CreatedPayment:
    provider_payment_id: str
    confirmation_url: str


class PaymentProvider(Protocol):
    name: str

    async def create_payment(
        self, plan: WebPlan, return_url: str, idempotency_key: str
    ) -> CreatedPayment: ...


class StubPaymentProvider:
    """Dev-провайдер: «оплата» подтверждается переходом по локальной ссылке."""

    name = "stub"

    def __init__(self, site_url: str) -> None:
        self.site_url = site_url

    async def create_payment(
        self, plan: WebPlan, return_url: str, idempotency_key: str
    ) -> CreatedPayment:
        payment_id = f"stub-{idempotency_key}"
        confirmation_url = f"{self.site_url}/api/payments/stub/confirm?payment_id={payment_id}"
        return CreatedPayment(payment_id, confirmation_url)


class YooKassaProvider:
    """ЮKassa REST API v3 (https://api.yookassa.ru/v3/payments)."""

    name = "yookassa"
    API_URL = "https://api.yookassa.ru/v3/payments"

    def __init__(self, shop_id: str, secret_key: str) -> None:
        self.auth = (shop_id, secret_key)

    async def create_payment(
        self, plan: WebPlan, return_url: str, idempotency_key: str
    ) -> CreatedPayment:
        body = {
            "amount": {"value": f"{plan.price_rub}.00", "currency": "RUB"},
            "capture": True,
            "confirmation": {"type": "redirect", "return_url": return_url},
            "description": plan.title,
            "metadata": {"plan": plan.id},
        }
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                self.API_URL,
                json=body,
                auth=self.auth,
                headers={"Idempotence-Key": idempotency_key},
            )
        response.raise_for_status()
        data = response.json()
        return CreatedPayment(
            provider_payment_id=data["id"],
            confirmation_url=data["confirmation"]["confirmation_url"],
        )

    async def get_payment(self, provider_payment_id: str) -> dict:
        """Полный объект платежа от ЮKassa: статус, причина отмены, confirmation_url."""
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(f"{self.API_URL}/{provider_payment_id}", auth=self.auth)
        response.raise_for_status()
        return dict(response.json())

    async def get_status(self, provider_payment_id: str) -> str:
        """Перепроверяет статус платежа у ЮKassa — не доверяем телу вебхука вслепую."""
        return str((await self.get_payment(provider_payment_id)).get("status"))


def build_payment_provider(settings: Settings) -> PaymentProvider:
    if (
        settings.web_payment_provider == "yookassa"
        and settings.yookassa_shop_id
        and settings.yookassa_secret_key
    ):
        return YooKassaProvider(settings.yookassa_shop_id, settings.yookassa_secret_key)
    return StubPaymentProvider(settings.site_url)


class WebBilling:
    """Оркестрация покупки на сайте: платежи и начисления — в ЕДИНЫЕ таблицы бота.

    Pending-запись живёт в payments (idempotency_key = id платежа у провайдера),
    начисление — через subscriptions/users, как у Stars-платежей бота.
    """

    def __init__(
        self,
        provider: PaymentProvider,
        settings: Settings,
        user_repo: UserRepository,
        subscription_repo: SubscriptionRepository,
        payment_repo: PaymentRepository,
    ) -> None:
        self.provider = provider
        self.settings = settings
        self.plans = build_web_plans(settings)
        self.user_repo = user_repo
        self.subscription_repo = subscription_repo
        self.payment_repo = payment_repo

    def get_plan(self, plan_id: str) -> WebPlan | None:
        return self.plans.get(plan_id)

    async def create_checkout(self, user_id: int, plan: WebPlan) -> str:
        """Создаёт платёж у провайдера, пишет pending-запись, возвращает URL оплаты."""
        idempotency_key = f"{user_id}-{plan.id}-{secrets.token_hex(8)}"
        # ?paid=1 — маркер возврата с оплаты: кабинет покажет статус и дообновит баланс
        return_url = f"{self.settings.site_url}/app?paid=1"
        created = await self.provider.create_payment(plan, return_url, idempotency_key)
        await self.payment_repo.create(
            user_id=user_id,
            plan=plan.id,
            amount=plan.price_rub,
            currency="RUB",
            provider=self.provider.name,
            status="pending",
            idempotency_key=created.provider_payment_id,
        )
        return created.confirmation_url

    async def mark_failed(self, provider_payment_id: str, reason: str | None = None):
        """Помечает отменённый/просроченный платёж, сохраняя причину провайдера.

        Возвращает Payment, если платёж переведён в failed прямо сейчас (для
        дожим-письма), иначе None. Успешные не трогаем.
        """
        payment = await self.payment_repo.get_by_charge_id(provider_payment_id)
        if payment is None or payment.status != "pending":
            return None
        await self.payment_repo.set_status(payment, "failed", failure_reason=reason)
        logger.info("web_payment_canceled", payment_id=provider_payment_id, reason=reason)
        return payment

    async def fulfill(self, provider_payment_id: str) -> bool:
        """Начисляет покупку один раз. True — начислили сейчас, False — нечего/уже."""
        payment = await self.payment_repo.get_by_charge_id(provider_payment_id)
        if payment is None or payment.status == "success":
            return False
        plan = self.plans.get(payment.plan or "")
        user = await self.user_repo.get_by_id(payment.user_id)
        if plan is None or user is None:
            return False
        if plan.is_subscription:
            await self.subscription_repo.add(user.id, plan.id, plan.subscription_days)
        if plan.paid_readings:
            await self.user_repo.add_paid_readings(user, plan.paid_readings)
        await self.payment_repo.set_status(payment, "success")
        logger.info("web_payment_fulfilled", payment_id=provider_payment_id, plan=plan.id)
        return True
