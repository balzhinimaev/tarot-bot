"""D1-письмо «бесплатный расклад обновился» — назавтра после регистрации (крон, ежедневно).

Кого берём: веб-юзеры (есть email), активные, ещё ничего не купили,
зарегистрированные 20–44 часа назад. Окно ровно 24 часа шириной, поэтому
ежедневный крон физически не может отправить одному человеку дважды:
следующий запуск увидит возраст регистрации уже за пределами окна.
Внутренние адреса @arcanabot.ru и REACTIVATION_SUPPRESS_EMAILS — мимо.

Запуск:  python -m scripts.send_day1
Превью:  DAY1_DRY_RUN=1 python -m scripts.send_day1
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from core.config import get_settings
from core.logging import get_logger
from db.base import create_engine, create_session_factory
from db.models import Payment, User
from services.email_service import EmailError, build_email_sender

logger = get_logger(__name__)

_SEND_PAUSE_SEC = 1.5  # пауза между письмами — щадим SMTP и репутацию
_WINDOW_START_H = 44  # регистрация не раньше 44 часов назад…
_WINDOW_END_H = 20  # …и не позже 20 часов назад (окно ровно 24 ч)
_BATCH_CAP = 300


def _suppressed(settings) -> set[str]:
    raw = settings.reactivation_suppress_emails or ""
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


async def _select_candidates(session, settings) -> list[User]:
    now = datetime.now(UTC)
    newest = now - timedelta(hours=_WINDOW_END_H)
    oldest = now - timedelta(hours=_WINDOW_START_H)

    has_purchase = (
        select(Payment.id)
        .where(Payment.user_id == User.id, Payment.status == "success")
        .correlate(User)
        .exists()
    )

    stmt = (
        select(User)
        .where(
            User.email.is_not(None),
            User.status == "active",
            User.created_at >= oldest,
            User.created_at < newest,
            ~has_purchase,
            User.email.notilike("%@arcanabot.ru"),
        )
        .order_by(User.created_at)
        .limit(_BATCH_CAP)
    )
    rows = (await session.execute(stmt)).scalars().all()
    suppress = _suppressed(settings)
    return [u for u in rows if (u.email or "").lower() not in suppress]


async def main() -> None:
    settings = get_settings()
    dry_run = os.environ.get("DAY1_DRY_RUN", "").lower() in ("1", "true", "yes")
    sender = build_email_sender(settings)
    engine = create_engine()
    session_factory = create_session_factory(engine)

    sent = failed = 0
    try:
        async with session_factory() as session:
            candidates = await _select_candidates(session, settings)
            logger.info(
                "day1_run_start",
                candidates=len(candidates),
                dry_run=dry_run,
                provider=settings.email_provider,
            )
            for user in candidates:
                if dry_run:
                    logger.info("day1_would_send", email=user.email)
                    continue
                try:
                    await sender.send_day1(user.email)
                except EmailError:
                    failed += 1
                    continue
                sent += 1
                await asyncio.sleep(_SEND_PAUSE_SEC)
    finally:
        await engine.dispose()

    logger.info("day1_run_done", sent=sent, failed=failed, dry_run=dry_run)


if __name__ == "__main__":
    asyncio.run(main())
