"""Реактивационная рассылка «спящим» пользователям (крон пн/пт).

Кого берём: есть email, не забанен, зарегистрировался достаточно давно, не делал
раскладов N дней, не получал реактивацию последние cooldown дней и всего получил
меньше max_sends писем. Внутренние адреса @arcanabot.ru и suppress-список — мимо.

После успешной отправки помечаем users.reactivation_sent_at/reactivation_count,
чтобы пн+пт не слали одному человеку дважды и чтобы со временем отстать от
неответивших. Коммит после каждого письма — падение на середине не задваивает.

Запуск:  python -m scripts.send_reactivation
Превью:  REACTIVATION_DRY_RUN=1 python -m scripts.send_reactivation
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update

from core.config import get_settings
from core.logging import get_logger
from db.base import create_engine, create_session_factory
from db.models import Reading, User
from services.email_service import EmailError, build_email_sender

logger = get_logger(__name__)

_SEND_PAUSE_SEC = 1.5  # пауза между письмами — щадим SMTP и репутацию


def _suppressed(settings) -> set[str]:
    raw = settings.reactivation_suppress_emails or ""
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


async def _select_candidates(session, settings) -> list[User]:
    now = datetime.now(UTC)
    age_cutoff = now - timedelta(days=settings.reactivation_min_age_days)
    inactive_cutoff = now - timedelta(days=settings.reactivation_inactive_days)
    cooldown_cutoff = now - timedelta(days=settings.reactivation_cooldown_days)

    last_reading = (
        select(func.max(Reading.created_at))
        .where(Reading.user_id == User.id)
        .correlate(User)
        .scalar_subquery()
    )

    stmt = (
        select(User)
        .where(
            User.email.is_not(None),
            User.status == "active",
            User.created_at <= age_cutoff,
            User.reactivation_count < settings.reactivation_max_sends,
            or_(
                User.reactivation_sent_at.is_(None),
                User.reactivation_sent_at <= cooldown_cutoff,
            ),
            or_(last_reading.is_(None), last_reading <= inactive_cutoff),
            User.email.notilike("%@arcanabot.ru"),
        )
        .order_by(User.reactivation_count, User.created_at)
        .limit(settings.reactivation_batch_cap)
    )
    rows = (await session.execute(stmt)).scalars().all()
    suppress = _suppressed(settings)
    return [u for u in rows if (u.email or "").lower() not in suppress]


async def main() -> None:
    settings = get_settings()
    dry_run = os.environ.get("REACTIVATION_DRY_RUN", "").lower() in ("1", "true", "yes")
    sender = build_email_sender(settings)
    engine = create_engine()
    session_factory = create_session_factory(engine)

    sent = failed = 0
    try:
        async with session_factory() as session:
            candidates = await _select_candidates(session, settings)
            logger.info(
                "reactivation_run_start",
                candidates=len(candidates),
                dry_run=dry_run,
                provider=settings.email_provider,
            )
            for user in candidates:
                if dry_run:
                    logger.info(
                        "reactivation_would_send", email=user.email, count=user.reactivation_count
                    )
                    continue
                try:
                    await sender.send_reactivation(user.email)
                except EmailError:
                    failed += 1
                    continue  # колонки не трогаем → повтор в следующий запуск
                await session.execute(
                    update(User)
                    .where(User.id == user.id)
                    .values(
                        reactivation_sent_at=datetime.now(UTC),
                        reactivation_count=User.reactivation_count + 1,
                    )
                )
                await session.commit()
                sent += 1
                await asyncio.sleep(_SEND_PAUSE_SEC)
    finally:
        await engine.dispose()

    logger.info("reactivation_run_done", sent=sent, failed=failed, dry_run=dry_run)


if __name__ == "__main__":
    asyncio.run(main())
