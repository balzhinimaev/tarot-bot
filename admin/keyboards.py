"""Inline-клавиатуры админ-панели."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from db.models import Payment, User


def panel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📊 Статистика", callback_data="adm:stats")],
            [InlineKeyboardButton(text="💰 Финансы", callback_data="adm:finance")],
            [InlineKeyboardButton(text="🌐 Лендинг", callback_data="adm:landing")],
            [InlineKeyboardButton(text="👤 Пользователь", callback_data="adm:user")],
            [InlineKeyboardButton(text="📣 Рассылка", callback_data="adm:broadcast")],
        ]
    )


def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="◀️ В панель", callback_data="adm:panel")]]
    )


def user_card_kb(user: User, payments: list[Payment]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if user.status == "banned":
        builder.button(text="✅ Разбанить", callback_data=f"adm:unban:{user.id}")
    else:
        builder.button(text="🚫 Забанить", callback_data=f"adm:ban:{user.id}")
    builder.button(text="🎁 Бонусные расклады", callback_data=f"adm:bonus:{user.id}")
    for payment in payments:
        if payment.status == "success":
            builder.button(
                text=f"↩️ Вернуть платёж #{payment.id}",
                callback_data=f"adm:refund:{payment.id}",
            )
    builder.button(text="◀️ В панель", callback_data="adm:panel")
    builder.adjust(1)
    return builder.as_markup()


def refund_confirm_kb(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="↩️ Да, вернуть", callback_data=f"adm:refund_yes:{payment_id}"
                ),
                InlineKeyboardButton(text="✖️ Отмена", callback_data="adm:panel"),
            ]
        ]
    )


def broadcast_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🚀 Отправить", callback_data="adm:bc_yes"),
                InlineKeyboardButton(text="✖️ Отмена", callback_data="adm:bc_no"),
            ]
        ]
    )
