"""Поток расклада: выбор → (вопрос) → карты → толкование OpenAI."""

import html
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InputMediaAudio,
    InputMediaDocument,
    InputMediaLivePhoto,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
)
from aiogram.types import User as TgUser
from aiogram.utils.chat_action import ChatActionSender

from bot import texts
from bot.keyboards.menu import (
    back_to_menu_kb,
    buy_entry_kb,
    profile_nudge_kb,
    reading_result_kb,
    skip_question_kb,
)
from bot.states.reading import ReadingStates
from bot.utils import split_long_message
from core.config import Settings
from core.logging import get_logger
from core.personalization import build_profile_block
from db.models import User
from db.repositories import ReadingRepository, UserRepository
from services.access_service import AccessService
from services.card_image_service import CardImageService
from services.html_sanitizer import sanitize_telegram_html
from services.openai_service import OpenAIService
from services.tarot_service import DrawnCard, Spread, TarotService

logger = get_logger(__name__)
router = Router(name="readings")

MAX_QUESTION_LENGTH = 500
MAX_CAPTION_LENGTH = 1024  # лимит Telegram на подпись к фото


@router.callback_query(F.data.startswith("spread:"))
async def cb_choose_spread(
    callback: CallbackQuery,
    state: FSMContext,
    tarot: TarotService,
    openai_service: OpenAIService,
    access: AccessService,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    card_images: CardImageService,
    settings: Settings,
) -> None:
    """Пользователь выбрал расклад в меню."""
    assert callback.data is not None and isinstance(callback.message, Message)
    spread_id = callback.data.split(":", 1)[1]
    if spread_id not in tarot.spreads:
        await callback.answer("Такого расклада нет", show_alert=True)
        return
    spread = tarot.get_spread(spread_id)
    await callback.answer()

    # Премиум-расклады доступны только с активной подпиской
    if spread.premium:
        user, _ = await user_repo.get_or_create(
            tg_id=callback.from_user.id,
            username=callback.from_user.username,
            first_name=callback.from_user.first_name,
            language_code=callback.from_user.language_code,
        )
        if not await access.can_use_premium(user):
            await callback.message.answer(
                texts.PREMIUM_ONLY.format(spread_title=spread.title),
                reply_markup=buy_entry_kb(),
            )
            return

    if spread.question_mode == "required":
        await state.set_state(ReadingStates.waiting_question)
        await state.update_data(spread_id=spread.id)
        await callback.message.answer(texts.ASK_QUESTION.format(spread_title=spread.title))
    elif spread.question_mode == "optional":
        await state.set_state(ReadingStates.waiting_question)
        await state.update_data(spread_id=spread.id)
        await callback.message.answer(
            texts.ASK_QUESTION_OPTIONAL.format(spread_title=spread.title),
            reply_markup=skip_question_kb(),
        )
    else:
        await _run_reading(
            callback.message,
            callback.from_user,
            state,
            spread,
            None,
            tarot,
            openai_service,
            access,
            user_repo,
            reading_repo,
            card_images,
            settings,
        )


@router.message(ReadingStates.waiting_question, F.text)
async def msg_question(
    message: Message,
    state: FSMContext,
    tarot: TarotService,
    openai_service: OpenAIService,
    access: AccessService,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    card_images: CardImageService,
    settings: Settings,
) -> None:
    """Получили текст вопроса — делаем расклад."""
    assert message.text is not None and message.from_user is not None
    if len(message.text) > MAX_QUESTION_LENGTH:
        await message.answer(texts.QUESTION_TOO_LONG)
        return
    data = await state.get_data()
    spread = tarot.get_spread(data["spread_id"])
    await _run_reading(
        message,
        message.from_user,
        state,
        spread,
        message.text.strip(),
        tarot,
        openai_service,
        access,
        user_repo,
        reading_repo,
        card_images,
        settings,
    )


@router.callback_query(ReadingStates.waiting_question, F.data == "skip_question")
async def cb_skip_question(
    callback: CallbackQuery,
    state: FSMContext,
    tarot: TarotService,
    openai_service: OpenAIService,
    access: AccessService,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    card_images: CardImageService,
    settings: Settings,
) -> None:
    """Расклад с необязательным вопросом — пользователь решил без вопроса."""
    assert isinstance(callback.message, Message)
    data = await state.get_data()
    spread = tarot.get_spread(data["spread_id"])
    await callback.answer()
    await _run_reading(
        callback.message,
        callback.from_user,
        state,
        spread,
        None,
        tarot,
        openai_service,
        access,
        user_repo,
        reading_repo,
        card_images,
        settings,
    )


async def _build_personal_context(
    user: User,
    tarot: TarotService,
    reading_repo: ReadingRepository,
    settings: Settings,
) -> tuple[str | None, str | None]:
    """Профильный блок и блок памяти прошлых раскладов для контекста."""
    today = datetime.now(ZoneInfo(settings.timezone)).date()
    profile_block = build_profile_block(user.display_name, user.birth_date, today)
    past = await reading_repo.list_recent(user.id, limit=settings.memory_readings_count)
    memory_block = tarot.build_memory_block(
        [(r.created_at, r.spread_id, r.question, r.cards) for r in past],
        settings.timezone,
    )
    return profile_block, memory_block


async def _run_reading(
    message: Message,
    tg_user: TgUser,
    state: FSMContext,
    spread: Spread,
    question: str | None,
    tarot: TarotService,
    openai_service: OpenAIService,
    access: AccessService,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    card_images: CardImageService,
    settings: Settings,
) -> None:
    """Общий поток: лимит → карты → OpenAI → сохранение → ответ."""
    assert message.bot is not None
    await state.clear()

    user, _ = await user_repo.get_or_create(
        tg_id=tg_user.id,
        username=tg_user.username,
        first_name=tg_user.first_name,
        language_code=tg_user.language_code,
    )
    if user.status == "banned":
        return

    # Списание: подписка (безлимит) → дневной бесплатный лимит → пакеты → бонусы
    source = await access.consume(user)
    if source is None:
        await message.answer(
            texts.LIMIT_REACHED.format(limit=access.limits.free_per_day),
            reply_markup=buy_entry_kb(),
        )
        return

    drawn = tarot.draw(spread)
    await message.answer(texts.SHUFFLING)
    await _send_drawn_cards(message, spread, drawn, question, card_images)

    # Генерация занимает несколько секунд — держим индикатор «печатает…»
    try:
        async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
            profile_block, memory_block = await _build_personal_context(
                user, tarot, reading_repo, settings
            )
            context = tarot.build_llm_context(
                spread,
                drawn,
                question,
                profile_block=profile_block,
                memory_block=memory_block,
            )
            result = await openai_service.interpret(context, tone=user.tone)
    except Exception:
        logger.exception("reading_generation_failed", tg_id=tg_user.id, spread=spread.id)
        await access.refund(user, source)  # не списываем расклад за наш сбой
        await message.answer(texts.GENERATION_ERROR, reply_markup=back_to_menu_kb())
        return

    reading = await reading_repo.create(
        user_id=user.id,
        spread_id=spread.id,
        question=question,
        cards=drawn,
        interpretation=result.text,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cost_usd=result.cost_usd,
    )

    # Модель пишет ограниченным HTML — санитизируем (баланс тегов, allowlist)
    full_text = f"{sanitize_telegram_html(result.text)}\n\n{texts.DISCLAIMER}"
    parts = split_long_message(full_text)
    for i, part in enumerate(parts):
        is_last = i == len(parts) - 1
        await message.answer(part, reply_markup=reading_result_kb(reading.id) if is_last else None)

    # Один раз после первого расклада мягко предлагаем персонализацию
    if user.birth_date is None and await user_repo.count_readings(user.id) == 1:
        await message.answer(texts.PROFILE_NUDGE, reply_markup=profile_nudge_kb())


@router.callback_query(F.data.startswith("followup:"))
async def cb_follow_up(
    callback: CallbackQuery,
    state: FSMContext,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
) -> None:
    """Кнопка «Уточнить по раскладу» — одно бесплатное уточнение на расклад."""
    assert callback.data is not None and isinstance(callback.message, Message)
    reading_id = int(callback.data.split(":", 1)[1])
    user, _ = await user_repo.get_or_create(
        tg_id=callback.from_user.id,
        username=callback.from_user.username,
        first_name=callback.from_user.first_name,
    )
    reading = await reading_repo.get_for_user(reading_id, user.id)
    if reading is None:
        await callback.answer(texts.FOLLOW_UP_NOT_FOUND, show_alert=True)
        return
    if reading.follow_up_question is not None:
        await callback.answer(texts.FOLLOW_UP_USED, show_alert=True)
        return
    await callback.answer()
    # Убираем кнопку сразу — уточнение одно
    try:
        await callback.message.edit_reply_markup(reply_markup=back_to_menu_kb())
    except TelegramBadRequest:
        pass
    await state.set_state(ReadingStates.waiting_follow_up)
    await state.update_data(reading_id=reading_id)
    await callback.message.answer(texts.FOLLOW_UP_PROMPT)


@router.message(ReadingStates.waiting_follow_up, F.text)
async def msg_follow_up(
    message: Message,
    state: FSMContext,
    tarot: TarotService,
    openai_service: OpenAIService,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
) -> None:
    """Текст уточняющего вопроса — отвечаем по картам исходного расклада."""
    assert message.text is not None and message.from_user is not None and message.bot is not None
    question = message.text.strip()
    if len(question) > MAX_QUESTION_LENGTH:
        await message.answer(texts.QUESTION_TOO_LONG)
        return
    data = await state.get_data()
    await state.clear()

    user, _ = await user_repo.get_or_create(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    if user.status == "banned":
        return
    reading = await reading_repo.get_for_user(int(data["reading_id"]), user.id)
    if reading is None:
        await message.answer(texts.FOLLOW_UP_NOT_FOUND, reply_markup=back_to_menu_kb())
        return
    # Гонка double-submit: уточнение могло уйти параллельным сообщением
    if reading.follow_up_question is not None:
        await message.answer(texts.FOLLOW_UP_USED, reply_markup=back_to_menu_kb())
        return

    spread = tarot.spreads.get(reading.spread_id)
    drawn = tarot.restore_drawn(reading.cards)
    if spread is None or not drawn:
        await message.answer(texts.FOLLOW_UP_NOT_FOUND, reply_markup=back_to_menu_kb())
        return

    try:
        async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
            context = tarot.build_llm_context(spread, drawn, reading.question)
            result = await openai_service.follow_up(
                context, reading.interpretation or "", question, user.tone
            )
    except Exception:
        logger.exception("follow_up_failed", tg_id=message.from_user.id, reading=reading.id)
        await message.answer(texts.GENERATION_ERROR, reply_markup=back_to_menu_kb())
        return

    await reading_repo.add_follow_up(
        reading,
        question=question,
        answer=result.text,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cost_usd=result.cost_usd,
    )

    header = texts.FOLLOW_UP_HEADER.format(question=html.escape(question))
    parts = split_long_message(f"{header}{sanitize_telegram_html(result.text)}")
    for i, part in enumerate(parts):
        is_last = i == len(parts) - 1
        await message.answer(part, reply_markup=back_to_menu_kb() if is_last else None)


def _drawn_cards_text(spread: Spread, drawn: list[DrawnCard], question: str | None) -> str:
    question_block = texts.QUESTION_BLOCK.format(question=html.escape(question)) if question else ""
    return texts.CARDS_DRAWN.format(
        spread_emoji=spread.emoji,
        spread_title=spread.title,
        question_block=question_block,
        cards=TarotService.format_drawn_cards(drawn),
    )


async def _send_drawn_cards(
    message: Message,
    spread: Spread,
    drawn: list[DrawnCard],
    question: str | None,
    card_images: CardImageService,
) -> None:
    """Шлёт фото выпавших карт с подписью; если картинок нет — просто текст."""
    cards_text = _drawn_cards_text(spread, drawn, question)
    if not card_images.available(drawn):
        await message.answer(cards_text)
        return

    assert message.bot is not None
    bot_id = message.bot.id
    caption = cards_text if len(cards_text) <= MAX_CAPTION_LENGTH else None
    try:
        sent = await _send_card_photos(message, drawn, card_images, caption)
    except TelegramBadRequest:
        # Кэшированный file_id мог протухнуть — сбрасываем и заново грузим файлы
        await card_images.forget(bot_id, drawn)
        try:
            sent = await _send_card_photos(message, drawn, card_images, caption, force_files=True)
        except Exception:
            logger.exception("card_photos_failed", spread=spread.id)
            await message.answer(cards_text)
            return

    for drawn_card, sent_message in zip(drawn, sent, strict=False):
        if sent_message.photo:
            await card_images.remember(bot_id, drawn_card, sent_message.photo[-1].file_id)
    if caption is None:
        await message.answer(cards_text)


async def _send_card_photos(
    message: Message,
    drawn: list[DrawnCard],
    card_images: CardImageService,
    caption: str | None,
    force_files: bool = False,
) -> list[Message]:
    """Одна карта — фото с подписью, несколько — альбом с подписью на первой."""
    assert message.bot is not None
    bot_id = message.bot.id
    media: list[str | FSInputFile] = []
    for drawn_card in drawn:
        if force_files:
            media.append(FSInputFile(card_images.file_for(drawn_card)))
        else:
            media.append(await card_images.get_media(bot_id, drawn_card))

    if len(media) == 1:
        return [await message.answer_photo(media[0], caption=caption)]
    # answer_media_group ждёт список union-типа InputMedia* — list инвариантен
    group: list[
        InputMediaAudio
        | InputMediaDocument
        | InputMediaLivePhoto
        | InputMediaPhoto
        | InputMediaVideo
    ] = [
        InputMediaPhoto(media=item, caption=caption if i == 0 else None)
        for i, item in enumerate(media)
    ]
    return list(await message.answer_media_group(group))
