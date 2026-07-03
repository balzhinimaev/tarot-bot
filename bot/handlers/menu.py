"""Главное меню раскладов."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.keyboards.menu import main_menu_kb
from services.tarot_service import TarotService

router = Router(name="menu")


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, tarot: TarotService) -> None:
    await state.clear()
    await message.answer(texts.MENU, reply_markup=main_menu_kb(tarot.spreads))


@router.callback_query(F.data == "open_menu")
async def cb_open_menu(callback: CallbackQuery, state: FSMContext, tarot: TarotService) -> None:
    await state.clear()
    assert isinstance(callback.message, Message)
    await callback.message.answer(texts.MENU, reply_markup=main_menu_kb(tarot.spreads))
    await callback.answer()
