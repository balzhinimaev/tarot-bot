"""Репозиторий рефералов."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Referral


class ReferralRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_invited(self, invited_id: int) -> Referral | None:
        result = await self.session.execute(
            select(Referral).where(Referral.invited_id == invited_id)
        )
        return result.scalar_one_or_none()

    async def create(self, inviter_id: int, invited_id: int, bonus_granted: bool) -> Referral:
        referral = Referral(
            inviter_id=inviter_id, invited_id=invited_id, bonus_granted=bonus_granted
        )
        self.session.add(referral)
        await self.session.commit()
        return referral

    async def count_invited(self, inviter_id: int) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(Referral).where(Referral.inviter_id == inviter_id)
        )
        return result.scalar_one()
