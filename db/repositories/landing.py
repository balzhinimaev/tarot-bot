"""Репозиторий событий лендинга (Фаза 4)."""

from sqlalchemy.ext.asyncio import AsyncSession

from db.models import LandingEvent


class LandingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_event(
        self,
        event: str,
        payload: str,
        utm_source: str | None = None,
        utm_medium: str | None = None,
        utm_campaign: str | None = None,
        utm_content: str | None = None,
        referer: str | None = None,
    ) -> LandingEvent:
        record = LandingEvent(
            event=event,
            payload=payload,
            utm_source=utm_source,
            utm_medium=utm_medium,
            utm_campaign=utm_campaign,
            utm_content=utm_content,
            referer=referer,
        )
        self.session.add(record)
        await self.session.commit()
        return record
