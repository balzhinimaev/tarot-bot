"""Профиль пользователя: статистика, подписка, балансы, тон, персонализация,
реферальная ссылка."""

from datetime import date, datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.keyboards.menu import back_to_menu_kb, profile_kb
from bot.states.profile import ProfileStates
from core.config import Settings
from core.personalization import life_path_number, zodiac_sign
from core.prompts import TONE_TITLES
from db.repositories import ReferralRepository, UserRepository
from services.access_service import AccessService

router = Router(name="profile")

MAX_NAME_LENGTH = 64
MIN_BIRTH_YEAR = 1900


@router.message(Command("profile"))
async def cmd_profile(
    message: Message,
    user_repo: UserRepository,
    referral_repo: ReferralRepository,
    access: AccessService,
    settings: Settings,
) -> None:
    assert message.from_user is not None
    user, _ = await user_repo.get_or_create(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        language_code=message.from_user.language_code,
    )
    readings_count = await user_repo.count_readings(user.id)
    status = await access.get_status(user)
    invited_count = await referral_repo.count_invited(user.id)
    ref_link = f"https://t.me/{settings.bot_username}?start=ref_{user.tg_id}"

    if status.subscription is not None and status.subscription.expires_at is not None:
        subscription = texts.SUBSCRIPTION_UNTIL.format(
            date=status.subscription.expires_at.strftime("%d.%m.%Y")
        )
    else:
        subscription = texts.NO_SUBSCRIPTION

    await message.answer(
        texts.PROFILE.format(
            readings_count=readings_count,
            remaining=status.free_remaining,
            limit=settings.free_readings_per_day,
            paid=status.paid_readings,
            bonus=status.bonus_readings,
            subscription=subscription,
            tone=TONE_TITLES.get(user.tone, TONE_TITLES["warm"]),
            display_name=user.display_name or texts.PROFILE_NOT_SET,
            birth_date=(
                user.birth_date.strftime("%d.%m.%Y") if user.birth_date else texts.PROFILE_NOT_SET
            ),
            ref_link=ref_link,
            ref_bonus=settings.referral_bonus_readings,
            invited_count=invited_count,
        ),
        reply_markup=profile_kb(),
    )


@router.callback_query(F.data.startswith("tone:"))
async def cb_set_tone(callback: CallbackQuery, user_repo: UserRepository) -> None:
    assert callback.data is not None and isinstance(callback.message, Message)
    tone = callback.data.split(":", 1)[1]
    if tone not in TONE_TITLES:
        await callback.answer()
        return
    user, _ = await user_repo.get_or_create(
        tg_id=callback.from_user.id,
        username=callback.from_user.username,
        first_name=callback.from_user.first_name,
    )
    await user_repo.set_tone(user, tone)
    await callback.answer("Тон изменён ✅")
    await callback.message.answer(texts.TONE_CHANGED.format(tone=TONE_TITLES[tone]))


@router.callback_query(F.data == "profile:set_name")
async def cb_set_name(callback: CallbackQuery, state: FSMContext) -> None:
    assert isinstance(callback.message, Message)
    await callback.answer()
    await state.set_state(ProfileStates.waiting_name)
    await callback.message.answer(texts.ASK_NAME)


@router.message(ProfileStates.waiting_name, F.text)
async def msg_name(message: Message, state: FSMContext, user_repo: UserRepository) -> None:
    assert message.text is not None and message.from_user is not None
    name = message.text.strip()
    if not name or len(name) > MAX_NAME_LENGTH:
        await message.answer(texts.NAME_TOO_LONG)
        return
    user, _ = await user_repo.get_or_create(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    await user_repo.set_display_name(user, name)
    await state.clear()
    await message.answer(texts.NAME_SAVED.format(name=name), reply_markup=back_to_menu_kb())


@router.callback_query(F.data == "profile:set_birth")
async def cb_set_birth(callback: CallbackQuery, state: FSMContext) -> None:
    assert isinstance(callback.message, Message)
    await callback.answer()
    await state.set_state(ProfileStates.waiting_birth_date)
    await callback.message.answer(texts.ASK_BIRTH)


@router.message(ProfileStates.waiting_birth_date, F.text)
async def msg_birth(message: Message, state: FSMContext, user_repo: UserRepository) -> None:
    assert message.text is not None and message.from_user is not None
    try:
        birth = datetime.strptime(message.text.strip(), "%d.%m.%Y").date()
    except ValueError:
        await message.answer(texts.BIRTH_INVALID)
        return
    if birth.year < MIN_BIRTH_YEAR or birth > date.today():
        await message.answer(texts.BIRTH_INVALID)
        return
    user, _ = await user_repo.get_or_create(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    await user_repo.set_birth_date(user, birth)
    await state.clear()
    await message.answer(
        texts.BIRTH_SAVED.format(
            date=birth.strftime("%d.%m.%Y"),
            sign=zodiac_sign(birth),
            path=life_path_number(birth),
        ),
        reply_markup=back_to_menu_kb(),
    )


@router.callback_query(F.data == "profile:nudge_skip")
async def cb_nudge_skip(callback: CallbackQuery) -> None:
    """«Не сейчас» на предложении заполнить профиль — просто убираем кнопки."""
    await callback.answer()
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:  # noqa: BLE001 - сообщение могло быть удалено
            pass
