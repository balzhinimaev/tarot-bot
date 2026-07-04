"""Хендлеры админ-панели: /admin → статистика, финансы, пользователи, рассылка.

Роутер защищён фильтром IsAdmin на уровне роутера: для остальных пользователей
эти апдейты проваливаются дальше по цепочке роутеров.
"""

import asyncio

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from admin import keyboards, texts
from admin.broadcast_service import BroadcastService
from admin.filters import IsAdmin, parse_user_query
from admin.stats_service import StatsService, build_economics
from core.config import Settings
from core.logging import get_logger
from db.models import Payment, User
from db.repositories import PaymentRepository, SubscriptionRepository, UserRepository

logger = get_logger(__name__)

router = Router(name="admin")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())

# Ссылки на фоновые задачи рассылок — иначе их соберёт GC до завершения
_background_tasks: set[asyncio.Task] = set()

PAYMENT_STATUS_EMOJI = {"success": "✅", "refunded": "↩️", "pending": "⏳", "failed": "✖️"}


class AdminStates(StatesGroup):
    find_user = State()
    grant_bonus = State()
    broadcast_message = State()
    broadcast_confirm = State()


# --- Панель -----------------------------------------------------------------


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.PANEL, reply_markup=keyboards.panel_kb())


@router.callback_query(F.data == "adm:panel")
async def cb_panel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    assert isinstance(callback.message, Message)
    await callback.message.answer(texts.PANEL, reply_markup=keyboards.panel_kb())
    await callback.answer()


# --- Статистика и финансы ----------------------------------------------------


@router.callback_query(F.data == "adm:stats")
async def cb_stats(callback: CallbackQuery, session: AsyncSession, settings: Settings) -> None:
    assert isinstance(callback.message, Message)
    stats = StatsService(session, settings.timezone)
    users = await stats.users()
    readings = await stats.readings()
    revenue = await stats.revenue()

    sources = (
        "\n".join(f"• {source}: {count}" for source, count in users.top_sources) or texts.NO_SOURCES
    )
    await callback.message.answer(
        texts.STATS.format(
            users_total=users.counts.total,
            users_today=users.counts.today,
            users_week=users.counts.week,
            users_month=users.counts.month,
            banned=users.banned,
            readings_total=readings.counts.total,
            readings_today=readings.counts.today,
            readings_week=readings.counts.week,
            readings_month=readings.counts.month,
            active_subs=revenue.active_subscriptions,
            referrals=revenue.referrals,
            sources=sources,
        ),
        reply_markup=keyboards.back_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "adm:finance")
async def cb_finance(callback: CallbackQuery, session: AsyncSession, settings: Settings) -> None:
    assert isinstance(callback.message, Message)
    stats = StatsService(session, settings.timezone)
    users = await stats.users()
    readings = await stats.readings()
    revenue = await stats.revenue()
    economics = build_economics(
        revenue_stars=revenue.stars.total,
        cost_usd=readings.cost_usd_total,
        paying_users=revenue.paying_users,
        total_users=users.counts.total,
        readings_count=readings.counts.total,
        stars_to_usd=settings.stars_to_usd,
    )

    by_plan = (
        "\n".join(f"• {plan}: {count} шт · {stars} ⭐️" for plan, count, stars in revenue.by_plan)
        or texts.NO_PAYMENTS
    )
    await callback.message.answer(
        texts.FINANCE.format(
            stars_today=revenue.stars.today,
            stars_week=revenue.stars.week,
            stars_month=revenue.stars.month,
            stars_total=revenue.stars.total,
            rub_today=revenue.rub.today,
            rub_week=revenue.rub.week,
            rub_month=revenue.rub.month,
            rub_total=revenue.rub.total,
            payments_total=revenue.payments_total,
            paying_users=revenue.paying_users,
            by_plan=by_plan,
            rate=settings.stars_to_usd,
            revenue=economics.revenue_usd,
            cost=economics.cost_usd,
            cost_month=readings.cost_usd_month,
            margin=economics.margin_usd,
            margin_pct=(
                f" ({economics.margin_percent:.0f}%)"
                if economics.margin_percent is not None
                else ""
            ),
            arppu=(f"${economics.arppu_usd:.2f}" if economics.arppu_usd is not None else "—"),
            conversion=(
                f"{economics.conversion_percent:.1f}%"
                if economics.conversion_percent is not None
                else "—"
            ),
            cost_per_reading=(
                f"${economics.cost_per_reading_usd:.4f}"
                if economics.cost_per_reading_usd is not None
                else "—"
            ),
        ),
        reply_markup=keyboards.back_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "adm:landing")
async def cb_landing(callback: CallbackQuery, session: AsyncSession, settings: Settings) -> None:
    assert isinstance(callback.message, Message)
    stats = StatsService(session, settings.timezone)
    landing = await stats.landing()

    ctr = (
        f"{landing.clicks.total / landing.visits.total * 100:.1f}%"
        if landing.visits.total > 0
        else "—"
    )
    conversion = (
        f"{landing.registrations.total / landing.clicks.total * 100:.1f}%"
        if landing.clicks.total > 0
        else "—"
    )
    campaigns = (
        "\n".join(
            texts.CAMPAIGN_LINE.format(payload=payload, visits=visits, clicks=clicks, regs=regs)
            for payload, visits, clicks, regs in landing.top_campaigns
        )
        or texts.NO_LANDING_TRAFFIC
    )
    await callback.message.answer(
        texts.LANDING.format(
            v_total=landing.visits.total,
            v_today=landing.visits.today,
            v_week=landing.visits.week,
            v_month=landing.visits.month,
            c_total=landing.clicks.total,
            c_today=landing.clicks.today,
            c_week=landing.clicks.week,
            c_month=landing.clicks.month,
            r_total=landing.registrations.total,
            r_today=landing.registrations.today,
            r_week=landing.registrations.week,
            r_month=landing.registrations.month,
            ctr=ctr,
            conversion=conversion,
            campaigns=campaigns,
        ),
        reply_markup=keyboards.back_kb(),
    )
    await callback.answer()


# --- Карточка пользователя ----------------------------------------------------


def _format_payment_line(payment: Payment) -> str:
    currency = (
        "⭐️"
        if payment.currency == "XTR"
        else "₽" if payment.currency == "RUB" else payment.currency
    )
    return texts.PAYMENT_LINE.format(
        status_emoji=PAYMENT_STATUS_EMOJI.get(payment.status, "•"),
        id=payment.id,
        plan=payment.plan or "—",
        amount=int(payment.amount),
        currency=currency,
        date=payment.created_at.strftime("%d.%m.%Y"),
        charge_id=payment.idempotency_key or "—",
    )


async def _send_user_card(
    message: Message,
    user: User,
    user_repo: UserRepository,
    payment_repo: PaymentRepository,
    subscription_repo: SubscriptionRepository,
) -> None:
    payments = await payment_repo.list_recent_by_user(user.id)
    readings_count = await user_repo.count_readings(user.id)
    subscription = await subscription_repo.get_active(user.id)
    sub_text = (
        f"до {subscription.expires_at.strftime('%d.%m.%Y')} ({subscription.plan})"
        if subscription and subscription.expires_at
        else "нет"
    )
    payments_text = "\n".join(_format_payment_line(p) for p in payments) or texts.USER_NO_PAYMENTS
    identity = (
        f"tg_id: <code>{user.tg_id}</code>"
        if user.tg_id is not None
        else f"🌐 email: <code>{user.email}</code>"
    )
    await message.answer(
        texts.USER_CARD.format(
            name=user.first_name or user.display_name or "—",
            username=f"@{user.username}" if user.username else "",
            identity=identity,
            status="🚫 banned" if user.status == "banned" else "✅ active",
            created=user.created_at.strftime("%d.%m.%Y"),
            source=user.source or "органика",
            readings_count=readings_count,
            subscription=sub_text,
            paid=user.paid_readings,
            bonus=user.bonus_readings,
            payments=payments_text,
        ),
        reply_markup=keyboards.user_card_kb(user, payments),
    )


@router.callback_query(F.data == "adm:user")
async def cb_user_find(callback: CallbackQuery, state: FSMContext) -> None:
    assert isinstance(callback.message, Message)
    await state.set_state(AdminStates.find_user)
    await callback.message.answer(texts.USER_FIND)
    await callback.answer()


@router.message(StateFilter(AdminStates.find_user), F.text)
async def on_user_query(
    message: Message,
    state: FSMContext,
    user_repo: UserRepository,
    payment_repo: PaymentRepository,
    subscription_repo: SubscriptionRepository,
) -> None:
    assert message.text is not None
    tg_id, username, email = parse_user_query(message.text)
    user = None
    if tg_id is not None:
        user = await user_repo.get_by_tg_id(tg_id)
    elif email is not None:
        user = await user_repo.get_by_email(email)
    elif username is not None:
        user = await user_repo.get_by_username(username)
    if user is None:
        await message.answer(texts.USER_NOT_FOUND)
        return
    await state.clear()
    await _send_user_card(message, user, user_repo, payment_repo, subscription_repo)


@router.callback_query(F.data.startswith("adm:ban:") | F.data.startswith("adm:unban:"))
async def cb_ban_toggle(
    callback: CallbackQuery,
    user_repo: UserRepository,
    payment_repo: PaymentRepository,
    subscription_repo: SubscriptionRepository,
) -> None:
    assert callback.data is not None and isinstance(callback.message, Message)
    action, user_id = callback.data.split(":")[1], int(callback.data.split(":")[2])
    user = await user_repo.get_by_id(user_id)
    if user is None:
        await callback.answer(texts.USER_NOT_FOUND, show_alert=True)
        return
    await user_repo.set_status(user, "banned" if action == "ban" else "active")
    await callback.answer(texts.BANNED_DONE if action == "ban" else texts.UNBANNED_DONE)
    await _send_user_card(callback.message, user, user_repo, payment_repo, subscription_repo)


@router.callback_query(F.data.startswith("adm:bonus:"))
async def cb_grant_bonus(
    callback: CallbackQuery, state: FSMContext, user_repo: UserRepository
) -> None:
    assert callback.data is not None and isinstance(callback.message, Message)
    user = await user_repo.get_by_id(int(callback.data.split(":")[2]))
    if user is None:
        await callback.answer(texts.USER_NOT_FOUND, show_alert=True)
        return
    await state.set_state(AdminStates.grant_bonus)
    await state.update_data(user_id=user.id)
    identity = user.tg_id if user.tg_id is not None else user.email
    await callback.message.answer(texts.GRANT_BONUS_ASK.format(identity=identity))
    await callback.answer()


@router.message(StateFilter(AdminStates.grant_bonus), F.text)
async def on_grant_bonus(message: Message, state: FSMContext, user_repo: UserRepository) -> None:
    assert message.text is not None
    try:
        count = int(message.text.strip())
    except ValueError:
        await message.answer(texts.GRANT_BONUS_INVALID)
        return
    data = await state.get_data()
    user = await user_repo.get_by_id(data["user_id"])
    if user is None:
        await message.answer(texts.USER_NOT_FOUND)
        await state.clear()
        return
    # Не даём увести баланс в минус при списании
    count = max(count, -user.bonus_readings)
    await user_repo.add_bonus_readings(user, count)
    await state.clear()
    await message.answer(texts.GRANT_BONUS_DONE.format(count=count, balance=user.bonus_readings))
    logger.info("admin_bonus_granted", user_id=user.id, count=count)


# --- Возврат платежа ----------------------------------------------------------


@router.callback_query(F.data.startswith("adm:refund:"))
async def cb_refund(
    callback: CallbackQuery, payment_repo: PaymentRepository, user_repo: UserRepository
) -> None:
    assert callback.data is not None and isinstance(callback.message, Message)
    payment = await payment_repo.get(int(callback.data.split(":")[2]))
    if payment is None or payment.status != "success":
        await callback.answer(texts.REFUND_ALREADY, show_alert=True)
        return
    if payment.provider != "telegram_stars":
        await callback.answer(texts.REFUND_NOT_STARS, show_alert=True)
        return
    user = await user_repo.get_by_id(payment.user_id)
    assert user is not None
    await callback.message.answer(
        texts.REFUND_CONFIRM.format(
            id=payment.id,
            plan=payment.plan or "—",
            amount=int(payment.amount),
            identity=user.tg_id if user.tg_id is not None else user.email,
        ),
        reply_markup=keyboards.refund_confirm_kb(payment.id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:refund_yes:"))
async def cb_refund_yes(
    callback: CallbackQuery,
    bot: Bot,
    payment_repo: PaymentRepository,
    user_repo: UserRepository,
) -> None:
    assert callback.data is not None and isinstance(callback.message, Message)
    payment = await payment_repo.get(int(callback.data.split(":")[2]))
    if payment is None or payment.status != "success" or payment.idempotency_key is None:
        await callback.answer(texts.REFUND_ALREADY, show_alert=True)
        return
    user = await user_repo.get_by_id(payment.user_id)
    assert user is not None
    if payment.provider != "telegram_stars" or user.tg_id is None:
        # Веб-платежи (ЮKassa) возвращаются вручную в ЛК провайдера
        await callback.answer(texts.REFUND_NOT_STARS, show_alert=True)
        return
    try:
        await bot.refund_star_payment(
            user_id=user.tg_id, telegram_payment_charge_id=payment.idempotency_key
        )
    except TelegramBadRequest as exc:
        await callback.message.answer(texts.REFUND_FAILED.format(error=exc.message))
        await callback.answer()
        return
    await payment_repo.set_status(payment, "refunded")
    await callback.message.answer(texts.REFUND_DONE.format(id=payment.id))
    await callback.answer()
    logger.info("payment_refunded", payment_id=payment.id, tg_id=user.tg_id)


# --- Рассылка ------------------------------------------------------------------


@router.callback_query(F.data == "adm:broadcast")
async def cb_broadcast(callback: CallbackQuery, state: FSMContext) -> None:
    assert isinstance(callback.message, Message)
    await state.set_state(AdminStates.broadcast_message)
    await callback.message.answer(texts.BROADCAST_ASK)
    await callback.answer()


@router.message(StateFilter(AdminStates.broadcast_message))
async def on_broadcast_message(
    message: Message, state: FSMContext, bot: Bot, user_repo: UserRepository
) -> None:
    count = len(await user_repo.list_active_tg_ids())
    await state.update_data(from_chat_id=message.chat.id, message_id=message.message_id)
    await state.set_state(AdminStates.broadcast_confirm)
    # Превью: показываем админу копию ровно в том виде, в котором уйдёт рассылка
    await bot.copy_message(
        chat_id=message.chat.id, from_chat_id=message.chat.id, message_id=message.message_id
    )
    await message.answer(
        texts.BROADCAST_CONFIRM.format(count=count),
        reply_markup=keyboards.broadcast_confirm_kb(),
    )


@router.callback_query(StateFilter(AdminStates.broadcast_confirm), F.data == "adm:bc_yes")
async def cb_broadcast_yes(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    user_repo: UserRepository,
    settings: Settings,
) -> None:
    assert isinstance(callback.message, Message)
    data = await state.get_data()
    tg_ids = await user_repo.list_active_tg_ids()
    await state.clear()
    await callback.message.answer(texts.BROADCAST_STARTED)
    await callback.answer()

    broadcast = BroadcastService(per_second=settings.broadcast_per_second)
    admin_chat_id = callback.message.chat.id

    async def run_and_report() -> None:
        report = await broadcast.run(bot, tg_ids, data["from_chat_id"], data["message_id"])
        await bot.send_message(
            admin_chat_id,
            texts.BROADCAST_REPORT.format(
                sent=report.sent, blocked=report.blocked, failed=report.failed
            ),
        )

    task = asyncio.create_task(run_and_report())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


@router.callback_query(StateFilter(AdminStates.broadcast_confirm), F.data == "adm:bc_no")
async def cb_broadcast_no(callback: CallbackQuery, state: FSMContext) -> None:
    assert isinstance(callback.message, Message)
    await state.clear()
    await callback.message.answer(texts.BROADCAST_CANCELLED)
    await callback.answer()
