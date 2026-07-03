"""Репозиторий платежей. Идемпотентность — по telegram_payment_charge_id."""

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

    async def set_status(self, payment: Payment, status: str) -> None:
        payment.status = status
        await self.session.commit()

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
