"""Тарифы сайта в рублях. Цены берутся из настроек (.env), ничего не хардкодим."""

from dataclasses import dataclass

from core.config import Settings


@dataclass(frozen=True)
class WebPlan:
    id: str
    title: str
    price_rub: int
    # Что начисляется при оплате:
    subscription_days: int = 0  # >0 — продлевает подписку-безлимит
    paid_readings: int = 0  # >0 — добавляет разовые расклады

    @property
    def is_subscription(self) -> bool:
        return self.subscription_days > 0


def build_web_plans(settings: Settings) -> dict[str, WebPlan]:
    plans = [
        WebPlan("single", "1 расклад", settings.price_single_rub, paid_readings=1),
        WebPlan("sub_week", "Подписка на неделю", settings.price_sub_week_rub, subscription_days=7),
        WebPlan(
            "sub_month", "Подписка на месяц", settings.price_sub_month_rub, subscription_days=30
        ),
        WebPlan("pack_5", "5 раскладов", settings.price_pack_5_rub, paid_readings=5),
        WebPlan("pack_15", "15 раскладов", settings.price_pack_15_rub, paid_readings=15),
    ]
    return {p.id: p for p in plans}
