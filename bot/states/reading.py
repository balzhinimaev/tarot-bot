"""FSM-состояния потока расклада."""

from aiogram.fsm.state import State, StatesGroup


class ReadingStates(StatesGroup):
    # Ожидаем от пользователя текст вопроса к раскладу
    waiting_question = State()
    # Ожидаем текст уточняющего вопроса по уже сделанному раскладу
    waiting_follow_up = State()
