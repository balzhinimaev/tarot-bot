"""Поток расклада: выбор → (вопрос) → карты → толкование OpenAI.

Ядро (списание, контекст, генерация, сохранение) — в services/reading_service.py,
общем с веб-версией. Здесь — только Telegram-специфика: фото, клавиатуры, FSM.
"""

import html
import re
from datetime import date, datetime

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
    partner_kb,
    profile_nudge_kb,
    reading_result_kb,
    skip_question_kb,
)
from bot.states.reading import ReadingStates
from bot.utils import split_long_message
from core.config import Settings
from core.logging import get_logger
from core.personalization import analyze_pair
from db.models import User
from db.repositories import ReadingRepository, UserRepository
from services.access_service import AccessService
from services.card_image_service import CardImageService
from services.html_sanitizer import sanitize_telegram_html
from services.openai_service import OpenAIService
from services.reading_service import (
    MAX_QUESTION_LENGTH,
    FollowUpAlreadyUsedError,
    FollowUpNotFoundError,
    GenerationFailedError,
    NoAccessError,
    PremiumRequiredError,
    ReadingService,
)
from services.tarot_service import DrawnCard, Spread, TarotService

logger = get_logger(__name__)
router = Router(name="readings")

MAX_CAPTION_LENGTH = 1024  # лимит Telegram на подпись к фото
# «Имя ДД.ММ.ГГГГ» — имя опционально, дата обязательна
_PARTNER_DATE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
MIN_BIRTH_YEAR = 1900


def _parse_partner(text: str) -> tuple[str | None, date] | None:
    """Разбирает «Имя ДД.ММ.ГГГГ» (имя опционально). None — дата не распознана."""
    match = _PARTNER_DATE_RE.search(text)
    if not match:
        return None
    try:
        birth = datetime.strptime(match.group(0), "%d.%m.%Y").date()
    except ValueError:
        return None
    if birth.year < MIN_BIRTH_YEAR or birth > date.today():
        return None
    name = (text[: match.start()] + text[match.end() :]).strip(" ,.-—")
    return (name[:64] or None), birth


async def _ask_partner(
    message: Message, state: FSMContext, user: User, spread_id: str, question: str | None
) -> None:
    """Шаг данных партнёра для расклада на отношения."""
    await state.set_state(ReadingStates.waiting_partner)
    await state.update_data(spread_id=spread_id, question=question)
    saved_date = user.partner_birth_date.strftime("%d.%m.%Y") if user.partner_birth_date else None
    await message.answer(texts.ASK_PARTNER, reply_markup=partner_kb(user.partner_name, saved_date))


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
    """Получили текст вопроса — делаем расклад (для «Любви» — сначала шаг партнёра)."""
    assert message.text is not None and message.from_user is not None
    if len(message.text) > MAX_QUESTION_LENGTH:
        await message.answer(texts.QUESTION_TOO_LONG)
        return
    data = await state.get_data()
    spread = tarot.get_spread(data["spread_id"])
    question = message.text.strip()
    if spread.id == "love":
        user, _ = await user_repo.get_or_create(
            tg_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
        )
        await _ask_partner(message, state, user, spread.id, question)
        return
    await _run_reading(
        message,
        message.from_user,
        state,
        spread,
        question,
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
    if spread.id == "love":
        user, _ = await user_repo.get_or_create(
            tg_id=callback.from_user.id,
            username=callback.from_user.username,
            first_name=callback.from_user.first_name,
        )
        await _ask_partner(callback.message, state, user, spread.id, None)
        return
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


# --- Шаг данных партнёра (расклад «Любовь и отношения») -------------------------


async def _partner_step_context(
    callback_or_message: Message,
    tg_user: TgUser,
    state: FSMContext,
    user_repo: UserRepository,
    tarot: TarotService,
) -> tuple[User, Spread, str | None]:
    data = await state.get_data()
    user, _ = await user_repo.get_or_create(
        tg_id=tg_user.id, username=tg_user.username, first_name=tg_user.first_name
    )
    return user, tarot.get_spread(data["spread_id"]), data.get("question")


async def _run_pair_reading(
    message: Message,
    tg_user: TgUser,
    state: FSMContext,
    user: User,
    spread: Spread,
    question: str | None,
    partner_name: str | None,
    partner_birth: date,
    tarot: TarotService,
    openai_service: OpenAIService,
    access: AccessService,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    card_images: CardImageService,
    settings: Settings,
) -> None:
    """Карточка пары → расклад с парным блоком в контексте."""
    analysis = analyze_pair(
        user.display_name or user.first_name, user.birth_date, partner_name, partner_birth
    )
    await message.answer(analysis.card_html + texts.PARTNER_SAVED_HINT)
    await _run_reading(
        message,
        tg_user,
        state,
        spread,
        question,
        tarot,
        openai_service,
        access,
        user_repo,
        reading_repo,
        card_images,
        settings,
        pair_block=analysis.llm_block,
    )


@router.callback_query(ReadingStates.waiting_partner, F.data == "partner:skip")
async def cb_partner_skip(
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
    assert isinstance(callback.message, Message)
    await callback.answer()
    _, spread, question = await _partner_step_context(
        callback.message, callback.from_user, state, user_repo, tarot
    )
    await _run_reading(
        callback.message,
        callback.from_user,
        state,
        spread,
        question,
        tarot,
        openai_service,
        access,
        user_repo,
        reading_repo,
        card_images,
        settings,
    )


@router.callback_query(ReadingStates.waiting_partner, F.data == "partner:saved")
async def cb_partner_saved(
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
    """Расклад про сохранённого партнёра — в один тап."""
    assert isinstance(callback.message, Message)
    await callback.answer()
    user, spread, question = await _partner_step_context(
        callback.message, callback.from_user, state, user_repo, tarot
    )
    if user.partner_birth_date is None:  # кнопка из старого сообщения
        await _run_reading(
            callback.message,
            callback.from_user,
            state,
            spread,
            question,
            tarot,
            openai_service,
            access,
            user_repo,
            reading_repo,
            card_images,
            settings,
        )
        return
    await _run_pair_reading(
        callback.message,
        callback.from_user,
        state,
        user,
        spread,
        question,
        user.partner_name,
        user.partner_birth_date,
        tarot,
        openai_service,
        access,
        user_repo,
        reading_repo,
        card_images,
        settings,
    )


@router.message(ReadingStates.waiting_partner, F.text)
async def msg_partner(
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
    """«Имя ДД.ММ.ГГГГ» — сохраняем партнёра, показываем портрет пары, раскладываем."""
    assert message.text is not None and message.from_user is not None
    parsed = _parse_partner(message.text)
    if parsed is None:
        await message.answer(texts.PARTNER_INVALID)
        return
    partner_name, partner_birth = parsed
    user, spread, question = await _partner_step_context(
        message, message.from_user, state, user_repo, tarot
    )
    await user_repo.set_partner(user, partner_name, partner_birth)
    await _run_pair_reading(
        message,
        message.from_user,
        state,
        user,
        spread,
        question,
        partner_name,
        partner_birth,
        tarot,
        openai_service,
        access,
        user_repo,
        reading_repo,
        card_images,
        settings,
    )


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
    pair_block: str | None = None,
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

    service = ReadingService(tarot, openai_service, access, reading_repo, settings)

    async def show_cards(drawn: list[DrawnCard]) -> None:
        """Фото карт уходят сразу после вытягивания, пока пишется толкование."""
        await message.answer(texts.SHUFFLING)
        await _send_drawn_cards(message, spread, drawn, question, card_images)

    try:
        # Генерация занимает несколько секунд — держим индикатор «печатает…»
        async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
            outcome = await service.run(
                user, spread, question, on_cards_drawn=show_cards, pair_block=pair_block
            )
    except NoAccessError:
        await message.answer(
            texts.LIMIT_REACHED.format(limit=access.limits.free_per_day),
            reply_markup=buy_entry_kb(),
        )
        return
    except PremiumRequiredError:
        # Гейт уже проверяется в cb_choose_spread; страховка на случай гонки
        await message.answer(
            texts.PREMIUM_ONLY.format(spread_title=spread.title),
            reply_markup=buy_entry_kb(),
        )
        return
    except GenerationFailedError:
        await message.answer(texts.GENERATION_ERROR, reply_markup=back_to_menu_kb())
        return

    # Модель пишет ограниченным HTML — санитизируем (баланс тегов, allowlist)
    full_text = f"{sanitize_telegram_html(outcome.interpretation)}\n\n{texts.DISCLAIMER}"
    parts = split_long_message(full_text)
    for i, part in enumerate(parts):
        is_last = i == len(parts) - 1
        await message.answer(
            part, reply_markup=reading_result_kb(outcome.reading.id) if is_last else None
        )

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
    access: AccessService,
    user_repo: UserRepository,
    reading_repo: ReadingRepository,
    settings: Settings,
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

    service = ReadingService(tarot, openai_service, access, reading_repo, settings)
    try:
        async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
            _, answer = await service.follow_up(user, int(data["reading_id"]), question)
    except FollowUpNotFoundError:
        await message.answer(texts.FOLLOW_UP_NOT_FOUND, reply_markup=back_to_menu_kb())
        return
    except FollowUpAlreadyUsedError:
        # Гонка double-submit: уточнение могло уйти параллельным сообщением
        await message.answer(texts.FOLLOW_UP_USED, reply_markup=back_to_menu_kb())
        return
    except GenerationFailedError:
        await message.answer(texts.GENERATION_ERROR, reply_markup=back_to_menu_kb())
        return

    header = texts.FOLLOW_UP_HEADER.format(question=html.escape(question))
    parts = split_long_message(f"{header}{sanitize_telegram_html(answer)}")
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
