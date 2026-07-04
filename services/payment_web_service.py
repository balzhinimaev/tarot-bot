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
from db.repositories import WebPaymentRepository, WebUserRepository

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

    async def get_status(self, provider_payment_id: str) -> str:
        """Перепроверяет статус платежа у ЮKassa — не доверяем телу вебхука вслепую."""
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(f"{self.API_URL}/{provider_payment_id}", auth=self.auth)
        response.raise_for_status()
        return str(response.json().get("status"))


def build_payment_provider(settings: Settings) -> PaymentProvider:
    if (
        settings.web_payment_provider == "yookassa"
        and settings.yookassa_shop_id
        and settings.yookassa_secret_key
    ):
        return YooKassaProvider(settings.yookassa_shop_id, settings.yookassa_secret_key)
    return StubPaymentProvider(settings.site_url)


class WebBilling:
    """Оркестрация покупки: создание платежа и идемпотентное начисление."""

    def __init__(
        self,
        provider: PaymentProvider,
        settings: Settings,
        web_users: WebUserRepository,
        web_payments: WebPaymentRepository,
    ) -> None:
        self.provider = provider
        self.settings = settings
        self.plans = build_web_plans(settings)
        self.web_users = web_users
        self.web_payments = web_payments

    def get_plan(self, plan_id: str) -> WebPlan | None:
        return self.plans.get(plan_id)

    async def create_checkout(self, web_user_id: int, plan: WebPlan) -> str:
        """Создаёт платёж у провайдера, пишет pending-запись, возвращает URL оплаты."""
        idempotency_key = f"{web_user_id}-{plan.id}-{secrets.token_hex(8)}"
        return_url = f"{self.settings.site_url}/account"
        created = await self.provider.create_payment(plan, return_url, idempotency_key)
        await self.web_payments.create(
            web_user_id=web_user_id,
            plan=plan.id,
            amount_rub=plan.price_rub,
            provider=self.provider.name,
            provider_payment_id=created.provider_payment_id,
            status="pending",
        )
        return created.confirmation_url

    async def mark_failed(self, provider_payment_id: str) -> bool:
        """Помечает отменённый/просроченный платёж. Успешные не трогаем."""
        payment = await self.web_payments.get_by_provider_id(provider_payment_id)
        if payment is None or payment.status != "pending":
            return False
        await self.web_payments.set_status(payment, "failed")
        logger.info("web_payment_canceled", payment_id=provider_payment_id)
        return True

    async def fulfill(self, provider_payment_id: str) -> bool:
        """Начисляет покупку один раз. True — начислили сейчас, False — нечего/уже."""
        payment = await self.web_payments.get_by_provider_id(provider_payment_id)
        if payment is None or payment.status == "success":
            return False
        plan = self.plans.get(payment.plan)
        user = await self.web_users.get_by_id(payment.web_user_id)
        if plan is None or user is None:
            return False
        if plan.is_subscription:
            await self.web_users.extend_subscription(user, plan.subscription_days)
        if plan.paid_readings:
            await self.web_users.add_paid_readings(user, plan.paid_readings)
        await self.web_payments.set_status(payment, "success")
        logger.info("web_payment_fulfilled", payment_id=provider_payment_id, plan=plan.id)
        return True
