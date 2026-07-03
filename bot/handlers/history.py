"""История раскладов: список последних и повторный просмотр толкования."""

import html
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.keyboards.menu import back_to_menu_kb, history_kb
from bot.utils import split_long_message
from core.config import Settings
from db.models import Reading
from db.repositories import ReadingRepository, UserRepository
from services.html_sanitizer import sanitize_telegram_html
from services.tarot_service import TarotService

router = Router(name="history")

HISTORY_LIMIT = 5


def _local_date(reading: Reading, settings: Settings) -> str:
    return reading.created_at.astimezone(ZoneInfo(settings.timezone)).strftime("%d.%m.%Y %H:%M")


def _spread_label(reading: Reading, tarot: TarotService) -> str:
    spread = tarot.spreads.get(reading.spread_id)
    return f"{spread.emoji} {spread.title}" if spread else reading.spread_id


async def _show_history(
    message: Message,
    tg_id: int,
    username: str | None,
    first_name: str | None,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    tarot: TarotService,
    settings: Settings,
) -> None:
    user, _ = await user_repo.get_or_create(tg_id=tg_id, username=username, first_name=first_name)
    readings = await reading_repo.list_recent(user.id, limit=HISTORY_LIMIT)
    if not readings:
        await message.answer(texts.HISTORY_EMPTY, reply_markup=back_to_menu_kb())
        return
    items = [(r.id, f"{_spread_label(r, tarot)} · {_local_date(r, settings)}") for r in readings]
    await message.answer(texts.HISTORY_HEADER, reply_markup=history_kb(items))


@router.message(Command("history"))
async def cmd_history(
    message: Message,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    tarot: TarotService,
    settings: Settings,
) -> None:
    assert message.from_user is not None
    await _show_history(
        message,
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        user_repo,
        reading_repo,
        tarot,
        settings,
    )


@router.callback_query(F.data == "history")
async def cb_history(
    callback: CallbackQuery,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    tarot: TarotService,
    settings: Settings,
) -> None:
    assert isinstance(callback.message, Message)
    await callback.answer()
    await _show_history(
        callback.message,
        callback.from_user.id,
        callback.from_user.username,
        callback.from_user.first_name,
        user_repo,
        reading_repo,
        tarot,
        settings,
    )


@router.callback_query(F.data.startswith("hist:"))
async def cb_history_item(
    callback: CallbackQuery,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    tarot: TarotService,
    settings: Settings,
) -> None:
    """Показывает сохранённый расклад: карты + толкование."""
    assert callback.data is not None and isinstance(callback.message, Message)
    user, _ = await user_repo.get_or_create(
        tg_id=callback.from_user.id,
        username=callback.from_user.username,
        first_name=callback.from_user.first_name,
    )
    reading = await reading_repo.get_for_user(int(callback.data.split(":", 1)[1]), user.id)
    if reading is None:
        await callback.answer("Расклад не найден", show_alert=True)
        return
    await callback.answer()

    question_block = (
        texts.QUESTION_BLOCK.format(question=html.escape(reading.question))
        if reading.question
        else ""
    )
    drawn = tarot.restore_drawn(reading.cards)
    # Санитайзер: старые plain-расклады рендерятся как раньше (escape),
    # новые с ограниченным HTML — с форматированием
    full_text = texts.HISTORY_ITEM.format(
        title=_spread_label(reading, tarot),
        date=_local_date(reading, settings),
        question_block=question_block,
        cards=TarotService.format_drawn_cards(drawn),
        interpretation=sanitize_telegram_html(reading.interpretation or ""),
    )
    if reading.follow_up_question and reading.follow_up_answer:
        full_text += texts.HISTORY_FOLLOW_UP_BLOCK.format(
            question=html.escape(reading.follow_up_question),
            answer=sanitize_telegram_html(reading.follow_up_answer),
        )
    parts = split_long_message(full_text)
    for i, part in enumerate(parts):
        is_last = i == len(parts) - 1
        await callback.message.answer(part, reply_markup=back_to_menu_kb() if is_last else None)
