"""Справка и фолбэк для нераспознанных сообщений."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from bot import texts

router = Router(name="help")


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(texts.HELP)


# Фолбэк: любые прочие текстовые сообщения вне FSM-состояний.
# Роутер подключается последним в bot/main.py, поэтому не перехватывает остальное.
@router.message(F.text)
async def msg_unknown(message: Message) -> None:
    await message.answer(texts.UNKNOWN_MESSAGE)
