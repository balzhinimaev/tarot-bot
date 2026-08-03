"""Тесты биллинга сайта: платежи и начисления в единые таблицы бота."""

import os
from dataclasses import dataclass

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

from core.config import get_settings  # noqa: E402
from services.payment_web_service import StubPaymentProvider, WebBilling  # noqa: E402

settings = get_settings()


@dataclass
class FakeUser:
    id: int = 1
    paid_readings: int = 0


@dataclass
class FakePayment:
    user_id: int
    plan: str
    amount: int
    currency: str
    provider: str
    status: str
    idempotency_key: str
    failure_reason: str | None = None


@dataclass
class FakeSub:
    user_id: int
    plan: str
    duration_days: int


class FakeUserRepo:
    def __init__(self, user: FakeUser) -> None:
        self.user = user

    async def get_by_id(self, _id: int) -> FakeUser:
        return self.user

    async def add_paid_readings(self, user: FakeUser, count: int) -> None:
        user.paid_readings += count


class FakeSubRepo:
    def __init__(self) -> None:
        self.added: list[FakeSub] = []

    async def add(self, user_id: int, plan: str, duration_days: int) -> FakeSub:
        sub = FakeSub(user_id, plan, duration_days)
        self.added.append(sub)
        return sub


class FakePaymentRepo:
    def __init__(self) -> None:
        self.items: dict[str, FakePayment] = {}

    async def create(self, user_id, plan, amount, currency, provider, status, idempotency_key):
        payment = FakePayment(user_id, plan, amount, currency, provider, status, idempotency_key)
        self.items[idempotency_key] = payment
        return payment

    async def get_by_charge_id(self, charge_id: str):
        return self.items.get(charge_id)

    async def set_status(
        self, payment: FakePayment, status: str, failure_reason: str | None = None
    ) -> None:
        payment.status = status
        if failure_reason:
            payment.failure_reason = failure_reason[:64]


def make_billing(user: FakeUser):
    provider = StubPaymentProvider(settings.site_url or "https://example.com")
    payments = FakePaymentRepo()
    subs = FakeSubRepo()
    billing = WebBilling(provider, settings, FakeUserRepo(user), subs, payments)  # type: ignore[arg-type]
    return billing, payments, subs


async def test_create_checkout_records_pending_rub_payment():
    user = FakeUser()
    billing, payments, _ = make_billing(user)
    plan = billing.get_plan("pack_5")
    url = await billing.create_checkout(user.id, plan)
    assert "stub-" in url
    payment = next(iter(payments.items.values()))
    assert payment.status == "pending"
    assert payment.currency == "RUB"
    assert payment.provider == "stub"
    assert payment.amount == plan.price_rub


async def test_fulfill_credits_pack_once():
    user = FakeUser()
    billing, payments, _ = make_billing(user)
    await billing.create_checkout(user.id, billing.get_plan("pack_5"))
    pid = next(iter(payments.items))

    assert await billing.fulfill(pid) is True
    assert user.paid_readings == 5
    assert payments.items[pid].status == "success"
    # повторный вызов ничего не начисляет (идемпотентность)
    assert await billing.fulfill(pid) is False
    assert user.paid_readings == 5


async def test_fulfill_subscription_goes_to_subscriptions_table():
    user = FakeUser()
    billing, payments, subs = make_billing(user)
    plan = billing.get_plan("sub_month")
    await billing.create_checkout(user.id, plan)
    pid = next(iter(payments.items))
    assert await billing.fulfill(pid) is True
    assert len(subs.added) == 1
    assert subs.added[0].user_id == user.id
    assert subs.added[0].duration_days == plan.subscription_days


async def test_fulfill_unknown_payment_is_noop():
    billing, _, _ = make_billing(FakeUser())
    assert await billing.fulfill("nope") is False


async def test_mark_failed_only_pending():
    user = FakeUser()
    billing, payments, _ = make_billing(user)
    await billing.create_checkout(user.id, billing.get_plan("pack_5"))
    pid = next(iter(payments.items))

    # первый перевод в failed возвращает платёж (для дожим-письма)
    assert await billing.mark_failed(pid) is payments.items[pid]
    assert payments.items[pid].status == "failed"
    assert await billing.mark_failed(pid) is None
    assert await billing.mark_failed("nope") is None


async def test_mark_failed_stores_provider_reason():
    user = FakeUser()
    billing, payments, _ = make_billing(user)
    await billing.create_checkout(user.id, billing.get_plan("single"))
    pid = next(iter(payments.items))
    await billing.mark_failed(pid, reason="expired_on_confirmation")
    assert payments.items[pid].failure_reason == "expired_on_confirmation"


async def test_mark_failed_does_not_touch_success():
    user = FakeUser()
    billing, payments, _ = make_billing(user)
    await billing.create_checkout(user.id, billing.get_plan("pack_5"))
    pid = next(iter(payments.items))
    await billing.fulfill(pid)
    assert await billing.mark_failed(pid) is None
    assert payments.items[pid].status == "success"
