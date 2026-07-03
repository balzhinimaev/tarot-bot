"""Репозиторий платежей сайта. Идемпотентность — по provider_payment_id."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import WebPayment


class WebPaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        web_user_id: int,
        plan: str,
        amount_rub: int,
        provider: str,
        provider_payment_id: str,
        status: str = "pending",
    ) -> WebPayment:
        payment = WebPayment(
            web_user_id=web_user_id,
            plan=plan,
            amount_rub=amount_rub,
            provider=provider,
            provider_payment_id=provider_payment_id,
            status=status,
        )
        self.session.add(payment)
        await self.session.commit()
        return payment

    async def get_by_provider_id(self, provider_payment_id: str) -> WebPayment | None:
        result = await self.session.execute(
            select(WebPayment).where(WebPayment.provider_payment_id == provider_payment_id)
        )
        return result.scalar_one_or_none()

    async def set_status(self, payment: WebPayment, status: str) -> None:
        payment.status = status
        await self.session.commit()
