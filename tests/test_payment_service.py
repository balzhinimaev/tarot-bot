"""Тесты применения платежей: идемпотентность, активация подписки/пакета."""

from dataclasses import dataclass

from core.plans import Plan
from services.payment_service import PaymentService

SUB_WEEK = Plan(
    id="sub_week",
    kind="subscription",
    title="Подписка на неделю",
    emoji="✨",
    stars=99,
    duration_days=7,
    description="",
)
PACK_5 = Plan(
    id="pack_5",
    kind="pack",
    title="Пакет: 5 раскладов",
    emoji="🃏",
    stars=75,
    readings=5,
    description="",
)
PLANS = {p.id: p for p in (SUB_WEEK, PACK_5)}


@dataclass
class FakeUser:
    id: int = 1
    tg_id: int = 100
    paid_readings: int = 0


class FakeUserRepo:
    async def add_paid_readings(self, user: FakeUser, count: int) -> None:
        user.paid_readings += count


class FakeSubscriptionRepo:
    def __init__(self) -> None:
        self.added: list[tuple[int, str, int]] = []

    async def add(self, user_id: int, plan: str, duration_days: int) -> None:
        self.added.append((user_id, plan, duration_days))


class FakePaymentRepo:
    def __init__(self) -> None:
        self.by_charge_id: dict[str, dict] = {}

    async def get_by_charge_id(self, charge_id: str) -> dict | None:
        return self.by_charge_id.get(charge_id)

    async def create(self, **kwargs: object) -> dict:
        self.by_charge_id[str(kwargs["idempotency_key"])] = kwargs
        return kwargs


def make_service() -> tuple[PaymentService, FakeSubscriptionRepo, FakePaymentRepo]:
    sub_repo = FakeSubscriptionRepo()
    payment_repo = FakePaymentRepo()
    service = PaymentService(PLANS, FakeUserRepo(), sub_repo, payment_repo)  # type: ignore[arg-type]
    return service, sub_repo, payment_repo


def test_parse_payload() -> None:
    service, _, _ = make_service()
    assert service.parse_payload("plan:sub_week") is SUB_WEEK
    assert service.parse_payload("plan:unknown") is None
    assert service.parse_payload("sub_week") is None


async def test_subscription_payment_activates_subscription() -> None:
    service, sub_repo, payment_repo = make_service()
    user = FakeUser()
    assert await service.apply_successful_payment(user, SUB_WEEK, 99, "charge-1")  # type: ignore[arg-type]
    assert sub_repo.added == [(1, "sub_week", 7)]
    assert "charge-1" in payment_repo.by_charge_id


async def test_pack_payment_adds_readings() -> None:
    service, _, _ = make_service()
    user = FakeUser()
    assert await service.apply_successful_payment(user, PACK_5, 75, "charge-2")  # type: ignore[arg-type]
    assert user.paid_readings == 5


async def test_duplicate_charge_id_not_applied_twice() -> None:
    service, sub_repo, _ = make_service()
    user = FakeUser()
    assert await service.apply_successful_payment(user, PACK_5, 75, "charge-3")  # type: ignore[arg-type]
    assert not await service.apply_successful_payment(user, PACK_5, 75, "charge-3")  # type: ignore[arg-type]
    assert user.paid_readings == 5  # не зачислилось второй раз
    assert sub_repo.added == []
