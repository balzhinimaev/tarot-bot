"""FSM-состояния редактирования профиля (персонализация раскладов)."""

from aiogram.fsm.state import State, StatesGroup


class ProfileStates(StatesGroup):
    # Ожидаем имя (как обращаться в раскладах)
    waiting_name = State()
    # Ожидаем дату рождения в формате ДД.ММ.ГГГГ
    waiting_birth_date = State()
