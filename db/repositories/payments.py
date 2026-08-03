"""Репозиторий платежей. Идемпотентность — по telegram_payment_charge_id."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Payment


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, payment_id: int) -> Payment | None:
        return await self.session.get(Payment, payment_id)

    async def list_recent_by_user(self, user_id: int, limit: int = 5) -> list[Payment]:
        result = await self.session.execute(
            select(Payment)
            .where(Payment.user_id == user_id)
            .order_by(Payment.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def set_status(
        self, payment: Payment, status: str, failure_reason: str | None = None
    ) -> None:
        payment.status = status
        if failure_reason:
            payment.failure_reason = failure_reason[:64]
        await self.session.commit()

    async def get_latest_pending(
        self, user_id: int, provider: str, max_age_minutes: int = 60
    ) -> Payment | None:
        """Свежий незавершённый платёж юзера — для дожима брошенного чекаута."""
        cutoff = datetime.now(UTC) - timedelta(minutes=max_age_minutes)
        result = await self.session.execute(
            select(Payment)
            .where(
                Payment.user_id == user_id,
                Payment.provider == provider,
                Payment.status == "pending",
                Payment.created_at >= cutoff,
            )
            .order_by(Payment.created_at.desc())
            .limit(1)
        )
        return result.scalars().first()

    async def has_any_successful(self, user_id: int) -> bool:
        """Платил ли пользователь хоть раз (durable-признак клиента → полные толкования)."""
        result = await self.session.execute(
            select(Payment.id)
            .where(Payment.user_id == user_id, Payment.status == "success")
            .limit(1)
        )
        return result.first() is not None

    async def get_by_charge_id(self, charge_id: str) -> Payment | None:
        result = await self.session.execute(
            select(Payment).where(Payment.idempotency_key == charge_id)
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        user_id: int,
        plan: str,
        amount: int,
        currency: str,
        provider: str,
        status: str,
        idempotency_key: str,
    ) -> Payment:
        payment = Payment(
            user_id=user_id,
            plan=plan,
            amount=amount,
            currency=currency,
            provider=provider,
            status=status,
            idempotency_key=idempotency_key,
        )
        self.session.add(payment)
        await self.session.commit()
        return payment
