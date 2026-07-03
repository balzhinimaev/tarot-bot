"""Репозиторий подписок."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Subscription


class SubscriptionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_active(self, user_id: int) -> Subscription | None:
        """Действующая подписка с самой поздней датой окончания."""
        result = await self.session.execute(
            select(Subscription)
            .where(
                Subscription.user_id == user_id,
                Subscription.is_active.is_(True),
                Subscription.expires_at > datetime.now(UTC),
            )
            .order_by(Subscription.expires_at.desc())
            .limit(1)
        )
        return result.scalars().first()

    async def add(self, user_id: int, plan: str, duration_days: int) -> Subscription:
        """Оформляет подписку. Если уже есть активная — срок добавляется к её концу."""
        now = datetime.now(UTC)
        active = await self.get_active(user_id)
        base = active.expires_at if active and active.expires_at else now
        if base < now:
            base = now
        subscription = Subscription(
            user_id=user_id,
            plan=plan,
            starts_at=now,
            expires_at=base + timedelta(days=duration_days),
        )
        self.session.add(subscription)
        await self.session.commit()
        return subscription
