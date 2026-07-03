"""Мидлварь, выдающая каждому апдейту свою сессию БД, репозитории и сервисы."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.plans import Plan
from db.repositories import (
    PaymentRepository,
    ReadingRepository,
    ReferralRepository,
    SubscriptionRepository,
    UserRepository,
)
from services.access_service import AccessService
from services.limit_service import LimitService
from services.payment_service import PaymentService


class DbSessionMiddleware(BaseMiddleware):
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        limits: LimitService,
        plans: dict[str, Plan],
    ) -> None:
        self.session_factory = session_factory
        self.limits = limits
        self.plans = plans

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        async with self.session_factory() as session:
            user_repo = UserRepository(session)
            subscription_repo = SubscriptionRepository(session)
            data["session"] = session
            data["user_repo"] = user_repo
            data["reading_repo"] = ReadingRepository(session)
            data["subscription_repo"] = subscription_repo
            data["referral_repo"] = ReferralRepository(session)
            payment_repo = PaymentRepository(session)
            data["payment_repo"] = payment_repo
            data["access"] = AccessService(self.limits, user_repo, subscription_repo)
            data["payment_service"] = PaymentService(
                self.plans, user_repo, subscription_repo, payment_repo
            )
            return await handler(event, data)
