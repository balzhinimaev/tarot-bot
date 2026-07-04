"""Статистика для админки: пользователи, расклады, выручка, unit-экономика.

Все суммы по платежам считаются только по status="success" — возвраты
(status="refunded") из выручки исключаются.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Numeric, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import LandingEvent, Payment, Reading, Referral, Subscription, User
from web.landing import PAYLOAD_PREFIX


def day_start(timezone: str) -> datetime:
    """Начало текущего дня в часовом поясе проекта (aware, для фильтров по created_at)."""
    now = datetime.now(ZoneInfo(timezone))
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


@dataclass(frozen=True)
class PeriodCounts:
    today: int
    week: int
    month: int
    total: int


@dataclass(frozen=True)
class UsersStats:
    counts: PeriodCounts
    banned: int
    top_sources: list[tuple[str, int]]  # [(source, users), ...] по убыванию


@dataclass(frozen=True)
class ReadingsStats:
    counts: PeriodCounts
    cost_usd_month: float
    cost_usd_total: float


@dataclass(frozen=True)
class RevenueStats:
    stars: PeriodCounts
    rub: PeriodCounts
    payments_total: int
    paying_users: int
    by_plan: list[tuple[str, int, int]]  # [(plan, payments, stars), ...]
    active_subscriptions: int
    referrals: int


@dataclass(frozen=True)
class LandingStats:
    """Воронка лендинга: визиты → клики по CTA → регистрации в боте."""

    visits: PeriodCounts
    clicks: PeriodCounts
    registrations: PeriodCounts  # users с источником лендинга (lp / lp-...)
    # [(payload, visits, clicks, registrations), ...] — топ по визитам
    top_campaigns: list[tuple[str, int, int, int]]


@dataclass(frozen=True)
class Economics:
    """Unit-экономика. Чистая математика — считается из готовых агрегатов."""

    revenue_usd: float
    cost_usd: float
    margin_usd: float
    margin_percent: float | None  # None при нулевой выручке
    arppu_usd: float | None  # выручка на платящего, None если платящих нет
    conversion_percent: float | None  # платящие / все, None если юзеров нет
    cost_per_reading_usd: float | None  # None если раскладов нет


def build_economics(
    revenue_stars: int,
    cost_usd: float,
    paying_users: int,
    total_users: int,
    readings_count: int,
    stars_to_usd: float,
) -> Economics:
    revenue_usd = revenue_stars * stars_to_usd
    margin_usd = revenue_usd - cost_usd
    return Economics(
        revenue_usd=revenue_usd,
        cost_usd=cost_usd,
        margin_usd=margin_usd,
        margin_percent=(margin_usd / revenue_usd * 100) if revenue_usd > 0 else None,
        arppu_usd=(revenue_usd / paying_users) if paying_users > 0 else None,
        conversion_percent=(paying_users / total_users * 100) if total_users > 0 else None,
        cost_per_reading_usd=(cost_usd / readings_count) if readings_count > 0 else None,
    )


class StatsService:
    def __init__(self, session: AsyncSession, timezone: str) -> None:
        self.session = session
        self.timezone = timezone

    def _periods(self) -> tuple[datetime, datetime, datetime]:
        """(начало сегодня, 7 дней назад, 30 дней назад)."""
        now = datetime.now(UTC)
        return day_start(self.timezone), now - timedelta(days=7), now - timedelta(days=30)

    async def _period_counts(self, column, value_expr=None) -> PeriodCounts:
        """Счётчик/сумма value_expr с разбивкой по периодам по колонке created_at."""
        today, week, month = self._periods()
        expr = func.count() if value_expr is None else func.coalesce(func.sum(value_expr), 0)
        result = await self.session.execute(
            select(
                expr.filter(column >= today),
                expr.filter(column >= week),
                expr.filter(column >= month),
                expr,
            )
        )
        row = result.one()
        return PeriodCounts(today=row[0], week=row[1], month=row[2], total=row[3])

    async def users(self) -> UsersStats:
        counts = await self._period_counts(User.created_at)
        banned = (
            await self.session.execute(
                select(func.count()).select_from(User).where(User.status == "banned")
            )
        ).scalar_one()
        sources = (
            await self.session.execute(
                select(User.source, func.count())
                .where(User.source.is_not(None))
                .group_by(User.source)
                .order_by(func.count().desc())
                .limit(10)
            )
        ).all()
        return UsersStats(
            counts=counts,
            banned=banned,
            top_sources=[(s, c) for s, c in sources],
        )

    async def readings(self) -> ReadingsStats:
        counts = await self._period_counts(Reading.created_at)
        _, _, month = self._periods()
        cost_sum = func.coalesce(func.sum(Reading.cost_usd), 0)
        row = (
            await self.session.execute(
                select(cost_sum.filter(Reading.created_at >= month), cost_sum)
            )
        ).one()
        return ReadingsStats(
            counts=counts, cost_usd_month=float(row[0]), cost_usd_total=float(row[1])
        )

    async def landing(self) -> LandingStats:
        today, week, month = self._periods()
        periods = (today, week, month)

        def event_counts(event: str) -> list[ColumnElement[int]]:
            # Каждое выражение строится заново: FunctionFilter.filter() не генеративен
            exprs: list[ColumnElement[int]] = [
                func.count().filter(LandingEvent.event == event, LandingEvent.created_at >= start)
                for start in periods
            ]
            exprs.append(func.count().filter(LandingEvent.event == event))
            return exprs

        row = (
            await self.session.execute(select(*event_counts("visit"), *event_counts("click")))
        ).one()
        visits = PeriodCounts(today=row[0], week=row[1], month=row[2], total=row[3])
        clicks = PeriodCounts(today=row[4], week=row[5], month=row[6], total=row[7])

        # Регистрации с лендинга: source == "lp" (без UTM) или "lp-<метки>"
        lp_source = or_(User.source == PAYLOAD_PREFIX, User.source.like(f"{PAYLOAD_PREFIX}-%"))
        reg_exprs = [func.count().filter(lp_source, User.created_at >= start) for start in periods]
        reg_exprs.append(func.count().filter(lp_source))
        reg_row = (await self.session.execute(select(*reg_exprs))).one()
        registrations = PeriodCounts(
            today=reg_row[0], week=reg_row[1], month=reg_row[2], total=reg_row[3]
        )

        per_payload = (
            await self.session.execute(
                select(
                    LandingEvent.payload,
                    func.count().filter(LandingEvent.event == "visit"),
                    func.count().filter(LandingEvent.event == "click"),
                )
                .group_by(LandingEvent.payload)
                .order_by(func.count().filter(LandingEvent.event == "visit").desc())
                .limit(10)
            )
        ).all()
        regs_rows = (
            await self.session.execute(
                select(User.source, func.count()).where(lp_source).group_by(User.source)
            )
        ).all()
        regs_by_source: dict[str | None, int] = {source: count for source, count in regs_rows}
        top_campaigns = [
            (payload, v, c, regs_by_source.get(payload, 0)) for payload, v, c in per_payload
        ]
        return LandingStats(
            visits=visits, clicks=clicks, registrations=registrations, top_campaigns=top_campaigns
        )

    async def revenue(self) -> RevenueStats:
        success = Payment.status == "success"
        # Stars и RUB считаем раздельно — RUB-платежи сайта не должны искажать
        # Stars-выручку и юнит-экономику (курс конверсии у валют разный)
        stars_amount = case(
            ((success) & (Payment.currency == "XTR"), cast(Payment.amount, Numeric)), else_=0
        )
        stars_counts = await self._period_counts(Payment.created_at, value_expr=stars_amount)
        stars = PeriodCounts(
            today=int(stars_counts.today),
            week=int(stars_counts.week),
            month=int(stars_counts.month),
            total=int(stars_counts.total),
        )
        rub_amount = case(
            ((success) & (Payment.currency == "RUB"), cast(Payment.amount, Numeric)), else_=0
        )
        rub_counts = await self._period_counts(Payment.created_at, value_expr=rub_amount)
        rub = PeriodCounts(
            today=int(rub_counts.today),
            week=int(rub_counts.week),
            month=int(rub_counts.month),
            total=int(rub_counts.total),
        )

        payments_total = (
            await self.session.execute(select(func.count()).select_from(Payment).where(success))
        ).scalar_one()
        paying_users = (
            await self.session.execute(
                select(func.count(func.distinct(Payment.user_id))).where(success)
            )
        ).scalar_one()
        by_plan = (
            await self.session.execute(
                select(Payment.plan, func.count(), func.coalesce(func.sum(Payment.amount), 0))
                .where(success, Payment.currency == "XTR")  # блок «По тарифам» — про Stars
                .group_by(Payment.plan)
                .order_by(func.sum(Payment.amount).desc())
            )
        ).all()
        active_subscriptions = (
            await self.session.execute(
                select(func.count(func.distinct(Subscription.user_id))).where(
                    Subscription.is_active.is_(True),
                    Subscription.expires_at > datetime.now(UTC),
                )
            )
        ).scalar_one()
        referrals = (
            await self.session.execute(select(func.count()).select_from(Referral))
        ).scalar_one()
        return RevenueStats(
            stars=stars,
            rub=rub,
            payments_total=payments_total,
            paying_users=paying_users,
            by_plan=[(p or "—", c, int(s)) for p, c, s in by_plan],
            active_subscriptions=active_subscriptions,
            referrals=referrals,
        )
