"""Применение успешного платежа Telegram Stars: запись + активация тарифа.

Идемпотентность: telegram_payment_charge_id хранится как idempotency_key,
повторный апдейт с тем же charge_id не зачисляется второй раз.
"""

from core.logging import get_logger
from core.plans import Plan
from db.models import User
from db.repositories import PaymentRepository, SubscriptionRepository, UserRepository

logger = get_logger(__name__)


class PaymentService:
    def __init__(
        self,
        plans: dict[str, Plan],
        user_repo: UserRepository,
        subscription_repo: SubscriptionRepository,
        payment_repo: PaymentRepository,
    ) -> None:
        self.plans = plans
        self.user_repo = user_repo
        self.subscription_repo = subscription_repo
        self.payment_repo = payment_repo

    def parse_payload(self, payload: str) -> Plan | None:
        """Достаёт тариф из payload инвойса вида 'plan:<id>'."""
        if not payload.startswith("plan:"):
            return None
        return self.plans.get(payload.removeprefix("plan:"))

    async def apply_successful_payment(
        self, user: User, plan: Plan, stars_amount: int, charge_id: str
    ) -> bool:
        """Зачисляет покупку. False — платёж уже был обработан ранее."""
        if await self.payment_repo.get_by_charge_id(charge_id) is not None:
            logger.warning("duplicate_payment_ignored", charge_id=charge_id, tg_id=user.tg_id)
            return False

        await self.payment_repo.create(
            user_id=user.id,
            plan=plan.id,
            amount=stars_amount,
            currency="XTR",
            provider="telegram_stars",
            status="success",
            idempotency_key=charge_id,
        )
        if plan.kind == "subscription":
            await self.subscription_repo.add(user.id, plan.id, plan.duration_days)
        else:
            await self.user_repo.add_paid_readings(user, plan.readings)

        logger.info(
            "payment_applied",
            tg_id=user.tg_id,
            plan=plan.id,
            stars=stars_amount,
            charge_id=charge_id,
        )
        return True
