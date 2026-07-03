"""Каталог тарифов: подписки (безлимит + премиум-расклады) и пакеты раскладов.

Цены в Telegram Stars (XTR) задаются в .env — см. Settings.
"""

from dataclasses import dataclass

from core.config import Settings


@dataclass(frozen=True)
class Plan:
    id: str
    kind: str  # subscription | pack
    title: str
    emoji: str
    stars: int  # цена в Telegram Stars (XTR)
    description: str
    duration_days: int = 0  # для kind=subscription
    readings: int = 0  # для kind=pack

    @property
    def button_label(self) -> str:
        return f"{self.emoji} {self.title} — {self.stars} ⭐️"


def build_plans(settings: Settings) -> dict[str, Plan]:
    plans = [
        Plan(
            id="sub_week",
            kind="subscription",
            title="Подписка на неделю",
            emoji="✨",
            stars=settings.price_sub_week_stars,
            duration_days=7,
            description="7 дней: безлимитные расклады и доступ к премиум-раскладам",
        ),
        Plan(
            id="sub_month",
            kind="subscription",
            title="Подписка на месяц",
            emoji="🌙",
            stars=settings.price_sub_month_stars,
            duration_days=30,
            description="30 дней: безлимитные расклады и доступ к премиум-раскладам",
        ),
        Plan(
            id="pack_5",
            kind="pack",
            title="Пакет: 5 раскладов",
            emoji="🃏",
            stars=settings.price_pack_5_stars,
            readings=5,
            description="5 дополнительных раскладов без срока сгорания",
        ),
        Plan(
            id="pack_15",
            kind="pack",
            title="Пакет: 15 раскладов",
            emoji="🎴",
            stars=settings.price_pack_15_stars,
            readings=15,
            description="15 дополнительных раскладов без срока сгорания",
        ),
    ]
    return {p.id: p for p in plans}
