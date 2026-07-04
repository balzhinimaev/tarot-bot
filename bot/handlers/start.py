"""Онбординг: /start с захватом источника трафика и реферальной программой."""

from aiogram import Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import Message

from bot import texts
from bot.keyboards.menu import start_kb
from bot.utils import parse_ref_inviter, parse_start_payload, send_cover_photo
from core.config import Settings
from core.logging import get_logger
from db.models import User
from db.repositories import ReferralRepository, UserRepository
from services.card_image_service import CardImageService

logger = get_logger(__name__)
router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    command: CommandObject,
    user_repo: UserRepository,
    referral_repo: ReferralRepository,
    settings: Settings,
    card_images: CardImageService,
) -> None:
    assert message.from_user is not None
    source = parse_start_payload(command.args)

    user, created = await user_repo.get_or_create(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        language_code=message.from_user.language_code,
        source=source,
    )
    if created:
        logger.info("user_registered", tg_id=user.tg_id, source=source)
        await _process_referral(message, user, source, user_repo, referral_repo, settings)

    name = message.from_user.first_name or "друг"
    greeting = texts.START.format(name=name)
    if not await send_cover_photo(message, card_images, greeting, reply_markup=start_kb()):
        await message.answer(greeting, reply_markup=start_kb())


async def _process_referral(
    message: Message,
    invited: User,
    source: str | None,
    user_repo: UserRepository,
    referral_repo: ReferralRepository,
    settings: Settings,
) -> None:
    """Начисляет бонусы за приглашение — только при первой регистрации приглашённого."""
    inviter_tg_id = parse_ref_inviter(source)
    if inviter_tg_id is None or inviter_tg_id == invited.tg_id:
        return
    inviter = await user_repo.get_by_tg_id(inviter_tg_id)
    if inviter is None:
        logger.info("referral_inviter_not_found", inviter_tg_id=inviter_tg_id)
        return
    if await referral_repo.get_by_invited(invited.id) is not None:
        return  # страховка от двойного начисления

    bonus = settings.referral_bonus_readings
    await referral_repo.create(inviter_id=inviter.id, invited_id=invited.id, bonus_granted=True)
    await user_repo.add_bonus_readings(inviter, bonus)
    await user_repo.add_bonus_readings(invited, bonus)
    logger.info("referral_bonus_granted", inviter_tg_id=inviter.tg_id, invited_tg_id=invited.tg_id)

    await message.answer(texts.REFERRAL_BONUS_INVITED.format(bonus=bonus))
    # Уведомление пригласившему: он мог заблокировать бота — это не должно ломать /start
    assert message.bot is not None
    if inviter.tg_id is None:  # пригласивший — веб-пользователь, слать некуда
        return
    try:
        await message.bot.send_message(
            inviter.tg_id, texts.REFERRAL_BONUS_INVITER.format(bonus=bonus)
        )
    except Exception:  # noqa: BLE001 — недоставленное уведомление не критично
        logger.info("referral_inviter_notify_failed", inviter_tg_id=inviter.tg_id)
