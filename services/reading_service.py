"""Ядро расклада, общее для бота и веба.

Извлечено из bot/handlers/readings.py: списание доступа → карты → персональный
контекст (профиль + память) → толкование → сохранение, и уточняющий вопрос.
Транспортная специфика (фото в Telegram, клавиатуры, HTTP-коды) остаётся
в вызывающем слое.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from core.config import Settings
from core.logging import get_logger
from core.personalization import build_profile_block
from db.models import Reading, User
from db.repositories import ReadingRepository
from services.access_service import AccessService
from services.openai_service import OpenAIService
from services.tarot_service import DrawnCard, Spread, TarotService

logger = get_logger(__name__)

MAX_QUESTION_LENGTH = 500


class ReadingError(Exception):
    """Базовая ошибка потока расклада."""


class PremiumRequiredError(ReadingError):
    """Премиум-расклад без активной подписки."""


class NoAccessError(ReadingError):
    """Закончились расклады (лимит/пакеты/бонусы)."""


class GenerationFailedError(ReadingError):
    """Сбой генерации толкования (списание возвращено)."""


class FollowUpNotFoundError(ReadingError):
    """Расклад для уточнения не найден или не принадлежит пользователю."""


class FollowUpAlreadyUsedError(ReadingError):
    """Уточнение по этому раскладу уже использовано."""


@dataclass(frozen=True)
class ReadingOutcome:
    reading: Reading
    drawn: list[DrawnCard]
    spread: Spread
    interpretation: str


class ReadingService:
    def __init__(
        self,
        tarot: TarotService,
        openai_service: OpenAIService,
        access: AccessService,
        reading_repo: ReadingRepository,
        settings: Settings,
    ) -> None:
        self.tarot = tarot
        self.openai = openai_service
        self.access = access
        self.reading_repo = reading_repo
        self.settings = settings

    async def _build_personal_context(self, user: User) -> tuple[str | None, str | None]:
        """Профильный блок и блок памяти прошлых раскладов для контекста."""
        today = datetime.now(ZoneInfo(self.settings.timezone)).date()
        profile_block = build_profile_block(user.display_name, user.birth_date, today)
        past = await self.reading_repo.list_recent(
            user.id, limit=self.settings.memory_readings_count
        )
        memory_block = self.tarot.build_memory_block(
            [(r.created_at, r.spread_id, r.question, r.cards) for r in past],
            self.settings.timezone,
        )
        return profile_block, memory_block

    async def run(
        self,
        user: User,
        spread: Spread,
        question: str | None,
        on_cards_drawn: Callable[[list[DrawnCard]], Awaitable[None]] | None = None,
        pair_block: str | None = None,
    ) -> ReadingOutcome:
        """Полный поток расклада. Бросает Premium/NoAccess/GenerationFailed.

        on_cards_drawn вызывается сразу после вытягивания карт, ДО генерации
        толкования — бот показывает фото карт, пока пишется текст.
        pair_block — астро-нумерологический портрет пары (расклады на отношения).
        """
        if spread.premium and not await self.access.can_use_premium(user):
            raise PremiumRequiredError(spread.id)

        source = await self.access.consume(user)
        if source is None:
            raise NoAccessError

        drawn = self.tarot.draw(spread)
        try:
            if on_cards_drawn is not None:
                await on_cards_drawn(drawn)
            profile_block, memory_block = await self._build_personal_context(user)
            context = self.tarot.build_llm_context(
                spread,
                drawn,
                question,
                profile_block=profile_block,
                memory_block=memory_block,
                pair_block=pair_block,
            )
            result = await self.openai.interpret(context, tone=user.tone)
        except Exception as e:
            logger.exception("reading_generation_failed", user_id=user.id, spread=spread.id)
            await self.access.refund(user, source)  # не списываем расклад за наш сбой
            raise GenerationFailedError from e

        reading = await self.reading_repo.create(
            user_id=user.id,
            spread_id=spread.id,
            question=question,
            cards=drawn,
            interpretation=result.text,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=result.cost_usd,
        )
        return ReadingOutcome(
            reading=reading, drawn=drawn, spread=spread, interpretation=result.text
        )

    async def follow_up(self, user: User, reading_id: int, question: str) -> tuple[Reading, str]:
        """Одно бесплатное уточнение по раскладу. Возвращает (reading, ответ)."""
        reading = await self.reading_repo.get_for_user(reading_id, user.id)
        if reading is None:
            raise FollowUpNotFoundError
        if reading.follow_up_question is not None:
            raise FollowUpAlreadyUsedError

        spread = self.tarot.spreads.get(reading.spread_id)
        drawn = self.tarot.restore_drawn(reading.cards)
        if spread is None or not drawn:
            raise FollowUpNotFoundError

        try:
            context = self.tarot.build_llm_context(spread, drawn, reading.question)
            result = await self.openai.follow_up(
                context, reading.interpretation or "", question, user.tone
            )
        except Exception as e:
            logger.exception("follow_up_failed", user_id=user.id, reading=reading.id)
            raise GenerationFailedError from e

        await self.reading_repo.add_follow_up(
            reading,
            question=question,
            answer=result.text,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=result.cost_usd,
        )
        return reading, result.text
