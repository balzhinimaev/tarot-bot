"""Профиль пользователя: статистика, подписка, балансы, тон, реферальная ссылка."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.keyboards.menu import profile_kb
from core.config import TONE_TITLES, Settings
from db.repositories import ReferralRepository, UserRepository
from services.access_service import AccessService

router = Router(name="profile")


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
