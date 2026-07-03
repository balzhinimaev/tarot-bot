"""Репозиторий истории раскладов."""

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Reading
from services.tarot_service import DrawnCard


class ReadingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        user_id: int,
        spread_id: str,
        question: str | None,
        cards: list[DrawnCard],
        interpretation: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
    ) -> Reading:
        reading = Reading(
            user_id=user_id,
            spread_id=spread_id,
            question=question,
            cards=json.dumps(
                [
                    {"card_id": c.card.id, "reversed": c.reversed, "position": c.position}
                    for c in cards
                ],
                ensure_ascii=False,
            ),
            interpretation=interpretation,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
        )
        self.session.add(reading)
        await self.session.commit()
        return reading

    async def list_recent(self, user_id: int, limit: int = 5) -> list[Reading]:
        """Последние расклады пользователя — для /history."""
        result = await self.session.execute(
            select(Reading)
            .where(Reading.user_id == user_id)
            .order_by(Reading.created_at.desc(), Reading.id.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_for_user(self, reading_id: int, user_id: int) -> Reading | None:
        """Расклад по id строго в рамках своего пользователя."""
        result = await self.session.execute(
            select(Reading).where(Reading.id == reading_id, Reading.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def add_follow_up(
        self,
        reading: Reading,
        question: str,
        answer: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
    ) -> None:
        """Сохраняет уточнение и доначисляет токены/стоимость на тот же расклад,
        чтобы финансы в админке (суммирующие расклады) оставались точными."""
        reading.follow_up_question = question
        reading.follow_up_answer = answer
        reading.input_tokens += input_tokens
        reading.output_tokens += output_tokens
        reading.cost_usd = float(reading.cost_usd) + cost_usd
        await self.session.commit()
