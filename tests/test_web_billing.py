"""Тесты биллинга сайта: создание платежа и идемпотентное начисление."""

import os
from dataclasses import dataclass
from datetime import datetime

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

from core.config import get_settings  # noqa: E402
from services.payment_web_service import StubPaymentProvider, WebBilling  # noqa: E402

settings = get_settings()


@dataclass
class FakeWebUser:
    id: int = 1
    paid_readings: int = 0
    subscription_until: datetime | None = None


@dataclass
class FakeWebPayment:
    web_user_id: int
    plan: str
    amount_rub: int
    provider: str
    provider_payment_id: str
    status: str = "pending"


class FakeWebUsers:
    def __init__(self, user: FakeWebUser) -> None:
        self.user = user

    async def get_by_id(self, _id: int) -> FakeWebUser:
        return self.user

    async def add_paid_readings(self, user: FakeWebUser, count: int) -> None:
        user.paid_readings += count

    async def extend_subscription(self, user: FakeWebUser, days: int) -> None:
        user.subscription_until = datetime(2099, 1, 1)


class FakeWebPayments:
    def __init__(self) -> None:
        self.items: dict[str, FakeWebPayment] = {}

    async def create(
        self, web_user_id, plan, amount_rub, provider, provider_payment_id, status="pending"
    ):
        payment = FakeWebPayment(
            web_user_id, plan, amount_rub, provider, provider_payment_id, status
        )
        self.items[provider_payment_id] = payment
        return payment

    async def get_by_provider_id(self, provider_payment_id: str):
        return self.items.get(provider_payment_id)

    async def set_status(self, payment: FakeWebPayment, status: str) -> None:
        payment.status = status


def make_billing(user: FakeWebUser):
    provider = StubPaymentProvider(settings.site_url or "https://example.com")
    payments = FakeWebPayments()
    billing = WebBilling(provider, settings, FakeWebUsers(user), payments)  # type: ignore[arg-type]
    return billing, payments


async def test_create_checkout_records_pending_payment():
    user = FakeWebUser()
    billing, payments = make_billing(user)
    plan = billing.get_plan("pack_5")
    url = await billing.create_checkout(user.id, plan)
    assert "stub-" in url
    assert len(payments.items) == 1
    assert next(iter(payments.items.values())).status == "pending"


async def test_fulfill_credits_pack_once():
    user = FakeWebUser()
    billing, payments = make_billing(user)
    plan = billing.get_plan("pack_5")
    await billing.create_checkout(user.id, plan)
    pid = next(iter(payments.items))

    assert await billing.fulfill(pid) is True
    assert user.paid_readings == 5
    # повторный вызов ничего не начисляет (идемпотентность)
    assert await billing.fulfill(pid) is False
    assert user.paid_readings == 5


async def test_fulfill_extends_subscription():
    user = FakeWebUser()
    billing, payments = make_billing(user)
    plan = billing.get_plan("sub_month")
    await billing.create_checkout(user.id, plan)
    pid = next(iter(payments.items))
    assert await billing.fulfill(pid) is True
    assert user.subscription_until is not None


async def test_fulfill_unknown_payment_is_noop():
    billing, _ = make_billing(FakeWebUser())
    assert await billing.fulfill("nope") is False


async def test_mark_failed_only_pending():
    """payment.canceled: pending → failed; успешный платёж не трогаем."""
    user = FakeWebUser()
    billing, payments = make_billing(user)
    plan = billing.get_plan("pack_5")
    await billing.create_checkout(user.id, plan)
    pid = next(iter(payments.items))

    assert await billing.mark_failed(pid) is True
    assert payments.items[pid].status == "failed"
    # повторно — уже не pending
    assert await billing.mark_failed(pid) is False
    # неизвестный платёж — noop
    assert await billing.mark_failed("nope") is False


async def test_mark_failed_does_not_touch_success():
    user = FakeWebUser()
    billing, payments = make_billing(user)
    plan = billing.get_plan("pack_5")
    await billing.create_checkout(user.id, plan)
    pid = next(iter(payments.items))
    await billing.fulfill(pid)
    assert await billing.mark_failed(pid) is False
    assert payments.items[pid].status == "success"
