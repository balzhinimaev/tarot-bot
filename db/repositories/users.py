"""Репозиторий пользователей."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Reading, User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_tg_id(self, tg_id: int) -> User | None:
        result = await self.session.execute(select(User).where(User.tg_id == tg_id))
        return result.scalar_one_or_none()

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)

    async def get_by_username(self, username: str) -> User | None:
        result = await self.session.execute(
            select(User).where(func.lower(User.username) == username.lower())
        )
        return result.scalars().first()

    async def set_status(self, user: User, status: str) -> None:
        user.status = status
        await self.session.commit()

    async def list_active_tg_ids(self) -> list[int]:
        """tg_id всех незабаненных Telegram-пользователей — аудитория рассылки.

        Веб-пользователи (tg_id IS NULL) в рассылку не попадают.
        """
        result = await self.session.execute(
            select(User.tg_id).where(User.status != "banned", User.tg_id.is_not(None))
        )
        return [tg_id for tg_id in result.scalars().all() if tg_id is not None]

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(
            select(User).where(func.lower(User.email) == email.lower())
        )
        return result.scalar_one_or_none()

    async def get_or_create_by_email(
        self, email: str, source: str | None = None
    ) -> tuple[User, bool]:
        """Email-идентичность (веб). Возвращает (user, created).

        Email хранится в нижнем регистре. Гонка двух одновременных verify
        разрешается через IntegrityError → повторное чтение.
        """
        normalized = email.lower()
        user = await self.get_by_email(normalized)
        if user is not None:
            return user, False
        user = User(email=normalized, source=source)
        self.session.add(user)
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            existing = await self.get_by_email(normalized)
            if existing is None:  # pragma: no cover - крайне маловероятно
                raise
            return existing, False
        return user, True

    async def get_or_create(
        self,
        tg_id: int,
        username: str | None = None,
        first_name: str | None = None,
        language_code: str | None = None,
        source: str | None = None,
    ) -> tuple[User, bool]:
        """Возвращает (user, created). Источник пишется только при первом входе."""
        user = await self.get_by_tg_id(tg_id)
        if user is not None:
            # Обновляем username/имя — они могут меняться, источник не трогаем
            user.username = username or user.username
            user.first_name = first_name or user.first_name
            await self.session.commit()
            return user, False

        user = User(
            tg_id=tg_id,
            username=username,
            first_name=first_name,
            language_code=language_code,
            source=source,
        )
        self.session.add(user)
        await self.session.commit()
        return user, True

    async def set_tone(self, user: User, tone: str) -> None:
        user.tone = tone
        await self.session.commit()

    async def set_display_name(self, user: User, name: str) -> None:
        user.display_name = name
        await self.session.commit()

    async def set_birth_date(self, user: User, birth: date) -> None:
        user.birth_date = birth
        await self.session.commit()

    async def set_partner(self, user: User, name: str | None, birth: date) -> None:
        user.partner_name = name
        user.partner_birth_date = birth
        await self.session.commit()

    async def add_paid_readings(self, user: User, count: int) -> None:
        user.paid_readings += count
        await self.session.commit()

    async def add_bonus_readings(self, user: User, count: int) -> None:
        user.bonus_readings += count
        await self.session.commit()

    async def consume_paid_reading(self, user: User) -> bool:
        if user.paid_readings <= 0:
            return False
        user.paid_readings -= 1
        await self.session.commit()
        return True

    async def consume_bonus_reading(self, user: User) -> bool:
        if user.bonus_readings <= 0:
            return False
        user.bonus_readings -= 1
        await self.session.commit()
        return True

    async def count_readings(self, user_id: int) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(Reading).where(Reading.user_id == user_id)
        )
        return result.scalar_one()
