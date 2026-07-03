"""Оплата Telegram Stars: витрина тарифов → инвойс → pre_checkout → зачисление.

Требования Telegram для цифровых товаров: currency=XTR, ровно одна позиция
в prices, пустой provider_token, ответ на pre_checkout_query за 10 секунд,
обязательная команда /paysupport.
"""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from bot import texts
from bot.keyboards.menu import back_to_menu_kb, plans_kb
from bot.utils import send_cover_photo
from core.config import Settings
from core.logging import get_logger
from core.plans import Plan
from db.repositories import UserRepository
from services.card_image_service import CardImageService
from services.payment_service import PaymentService

logger = get_logger(__name__)
router = Router(name="payments")


@router.message(Command("premium"))
async def cmd_premium(
    message: Message, plans: dict[str, Plan], card_images: CardImageService
) -> None:
    if not await send_cover_photo(message, card_images, texts.PLANS_MENU, plans_kb(plans)):
        await message.answer(texts.PLANS_MENU, reply_markup=plans_kb(plans))


@router.callback_query(F.data == "plans_menu")
async def cb_plans_menu(
    callback: CallbackQuery, plans: dict[str, Plan], card_images: CardImageService
) -> None:
    assert isinstance(callback.message, Message)
    await callback.answer()
    message = callback.message
    if not await send_cover_photo(message, card_images, texts.PLANS_MENU, plans_kb(plans)):
        await message.answer(texts.PLANS_MENU, reply_markup=plans_kb(plans))


@router.callback_query(F.data.startswith("buy:"))
async def cb_buy(callback: CallbackQuery, plans: dict[str, Plan]) -> None:
    """Выставляет инвойс в Telegram Stars за выбранный тариф."""
    assert callback.data is not None and isinstance(callback.message, Message)
    plan = plans.get(callback.data.split(":", 1)[1])
    if plan is None:
        await callback.answer("Такого тарифа больше нет", show_alert=True)
        return
    await callback.answer()
    await callback.message.answer_invoice(
        title=plan.title,
        description=plan.description,
        payload=f"plan:{plan.id}",
        currency="XTR",
        # Для Stars — ровно одна позиция, сумма в звёздах
        prices=[LabeledPrice(label=plan.title, amount=plan.stars)],
    )


@router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery, payment_service: PaymentService) -> None:
    """Telegram ждёт ответ не дольше 10 секунд, иначе оплата отменится."""
    plan = payment_service.parse_payload(query.invoice_payload)
    if plan is None or plan.stars != query.total_amount or query.currency != "XTR":
        logger.warning(
            "pre_checkout_rejected",
            payload=query.invoice_payload,
            amount=query.total_amount,
            currency=query.currency,
        )
        await query.answer(ok=False, error_message=texts.PRE_CHECKOUT_FAILED)
        return
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_successful_payment(
    message: Message,
    user_repo: UserRepository,
    payment_service: PaymentService,
) -> None:
    """Зачисляет покупку. Повторный апдейт с тем же charge_id игнорируется."""
    assert message.successful_payment is not None and message.from_user is not None
    payment = message.successful_payment

    plan = payment_service.parse_payload(payment.invoice_payload)
    if plan is None:
        # Платёж прошёл, а тариф не нашёлся (каталог изменили?) — алерт через общий error-хендлер
        logger.error("paid_unknown_plan", payload=payment.invoice_payload)
        raise ValueError(f"Оплачен неизвестный тариф: {payment.invoice_payload}")

    user, _ = await user_repo.get_or_create(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        language_code=message.from_user.language_code,
    )
    applied = await payment_service.apply_successful_payment(
        user=user,
        plan=plan,
        stars_amount=payment.total_amount,
        charge_id=payment.telegram_payment_charge_id,
    )
    if not applied:
        return

    if plan.kind == "subscription":
        text = texts.PAYMENT_SUCCESS_SUB.format(days=plan.duration_days)
    else:
        text = texts.PAYMENT_SUCCESS_PACK.format(readings=plan.readings)
    await message.answer(text, reply_markup=back_to_menu_kb())


@router.message(Command("paysupport"))
async def cmd_paysupport(message: Message, settings: Settings) -> None:
    """Обязательная команда поддержки по платежам (требование Telegram)."""
    contact = settings.support_contact or "администратору бота"
    await message.answer(texts.PAYSUPPORT.format(contact=contact))
