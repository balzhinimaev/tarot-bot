"""Inline-клавиатуры бота."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from core.plans import Plan
from core.prompts import TONE_TITLES
from services.tarot_service import Spread


def main_menu_kb(spreads: dict[str, Spread]) -> InlineKeyboardMarkup:
    """Меню раскладов: по одной кнопке на расклад."""
    builder = InlineKeyboardBuilder()
    for spread in spreads.values():
        label = f"{spread.emoji} {spread.title}"
        if spread.premium:
            label += " 💎"
        builder.button(text=label, callback_data=f"spread:{spread.id}")
    builder.adjust(1)
    return builder.as_markup()


def start_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🃏 Сделать расклад", callback_data="open_menu")]
        ]
    )


def skip_question_kb() -> InlineKeyboardMarkup:
    """Для раскладов с необязательным вопросом."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Без вопроса ➡️", callback_data="skip_question")],
            [InlineKeyboardButton(text="◀️ Назад в меню", callback_data="open_menu")],
        ]
    )


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🃏 Ещё расклад", callback_data="open_menu")]]
    )


def plans_kb(plans: dict[str, Plan]) -> InlineKeyboardMarkup:
    """Витрина тарифов: по кнопке на тариф + возврат в меню."""
    builder = InlineKeyboardBuilder()
    for plan in plans.values():
        builder.button(text=plan.button_label, callback_data=f"buy:{plan.id}")
    builder.button(text="◀️ Назад в меню", callback_data="open_menu")
    builder.adjust(1)
    return builder.as_markup()


def buy_entry_kb() -> InlineKeyboardMarkup:
    """Кнопка перехода к тарифам (показывается на лимите и премиум-раскладах)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💎 Подписка и пакеты", callback_data="plans_menu")],
            [InlineKeyboardButton(text="◀️ Назад в меню", callback_data="open_menu")],
        ]
    )


def profile_kb() -> InlineKeyboardMarkup:
    """Профиль: тон, персональные данные, история раскладов."""
    builder = InlineKeyboardBuilder()
    for tone_id, title in TONE_TITLES.items():
        builder.button(text=title, callback_data=f"tone:{tone_id}")
    builder.button(text="✏️ Имя", callback_data="profile:set_name")
    builder.button(text="🎂 Дата рождения", callback_data="profile:set_birth")
    builder.button(text="📜 История раскладов", callback_data="history")
    builder.adjust(1, 1, 1, 2, 1)
    return builder.as_markup()


def profile_nudge_kb() -> InlineKeyboardMarkup:
    """Предложение заполнить профиль после первого расклада."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎂 Указать дату рождения", callback_data="profile:set_birth"
                )
            ],
            [InlineKeyboardButton(text="Не сейчас", callback_data="profile:nudge_skip")],
        ]
    )


def partner_kb(saved_name: str | None, saved_date: str | None) -> InlineKeyboardMarkup:
    """Шаг данных партнёра в раскладе на отношения: сохранённый партнёр + пропуск."""
    rows = []
    if saved_name and saved_date:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"💞 Про {saved_name} ({saved_date})", callback_data="partner:saved"
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="Без данных партнёра ➡️", callback_data="partner:skip")])
    rows.append([InlineKeyboardButton(text="◀️ Назад в меню", callback_data="open_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def reading_result_kb(reading_id: int) -> InlineKeyboardMarkup:
    """Клавиатура под толкованием: одно бесплатное уточнение + меню."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💬 Уточнить по раскладу", callback_data=f"followup:{reading_id}"
                )
            ],
            [InlineKeyboardButton(text="🃏 Ещё расклад", callback_data="open_menu")],
        ]
    )


def history_kb(items: list[tuple[int, str]]) -> InlineKeyboardMarkup:
    """Список последних раскладов: (id расклада, подпись кнопки)."""
    builder = InlineKeyboardBuilder()
    for reading_id, label in items:
        builder.button(text=label, callback_data=f"hist:{reading_id}")
    builder.button(text="🃏 Ещё расклад", callback_data="open_menu")
    builder.adjust(1)
    return builder.as_markup()
