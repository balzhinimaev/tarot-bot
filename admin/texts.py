"""Тексты админ-панели."""

PANEL = "🛠 <b>Админ-панель</b>\n\nВыберите раздел:"

STATS = (
    "📊 <b>Статистика</b>\n\n"
    "👥 <b>Пользователи:</b> {users_total}\n"
    "Новых: сегодня {users_today} · 7 дн {users_week} · 30 дн {users_month}\n"
    "Забанено: {banned}\n\n"
    "🃏 <b>Расклады:</b> {readings_total}\n"
    "Сегодня {readings_today} · 7 дн {readings_week} · 30 дн {readings_month}\n\n"
    "💳 Активных подписок: {active_subs}\n"
    "🤝 Рефералов приведено: {referrals}\n\n"
    "📈 <b>Источники (топ-10):</b>\n{sources}"
)

NO_SOURCES = "<i>органика — все пришли без deep-link</i>"

FINANCE = (
    "💰 <b>Финансы и unit-экономика</b>\n\n"
    "⭐️ <b>Выручка (Stars):</b>\n"
    "Сегодня {stars_today} · 7 дн {stars_week} · 30 дн {stars_month} · всего {stars_total}\n"
    "Платежей: {payments_total} · платящих: {paying_users}\n\n"
    "🌐 <b>Сайт (₽):</b> сегодня {rub_today} · 7 дн {rub_week} · "
    "30 дн {rub_month} · всего {rub_total}\n\n"
    "<b>По тарифам:</b>\n{by_plan}\n\n"
    "🧮 <b>Экономика за всё время</b> (курс {rate} $/⭐️):\n"
    "Выручка: ${revenue:.2f}\n"
    "Расходы OpenAI: ${cost:.2f} (за 30 дн: ${cost_month:.2f})\n"
    "Маржа: ${margin:.2f}{margin_pct}\n"
    "ARPPU: {arppu}\n"
    "Конверсия в покупку: {conversion}\n"
    "Себестоимость расклада: {cost_per_reading}"
)

NO_PAYMENTS = "<i>платежей пока нет</i>"

LANDING = (
    "🌐 <b>Лендинг</b>\n\n"
    "👁 <b>Визиты:</b> {v_total}\n"
    "Сегодня {v_today} · 7 дн {v_week} · 30 дн {v_month}\n\n"
    "👆 <b>Клики по кнопке:</b> {c_total}\n"
    "Сегодня {c_today} · 7 дн {c_week} · 30 дн {c_month}\n\n"
    "📲 <b>Регистраций с лендинга:</b> {r_total}\n"
    "Сегодня {r_today} · 7 дн {r_week} · 30 дн {r_month}\n\n"
    "CTR (клик/визит): {ctr}\n"
    "Конверсия клик → регистрация: {conversion}\n\n"
    "📈 <b>Кампании (топ-10 по визитам):</b>\n{campaigns}"
)

NO_LANDING_TRAFFIC = "<i>визитов пока нет — лендинг ждёт трафика</i>"

# Строка одной кампании в разделе «Лендинг»
CAMPAIGN_LINE = "• <code>{payload}</code>: {visits} виз · {clicks} кл · {regs} рег"

USER_FIND = (
    "👤 Пришлите <b>tg_id</b>, <b>@username</b> или <b>email</b> пользователя одним сообщением.\n"
    "<i>Для отмены — /admin</i>"
)

USER_NOT_FOUND = "Пользователь не найден. Проверьте tg_id/@username/email и попробуйте ещё раз."

USER_CARD = (
    "👤 <b>{name}</b> {username}\n"
    "{identity} · статус: {status}\n"
    "Зарегистрирован: {created} · источник: {source}\n\n"
    "🃏 Раскладов: {readings_count}\n"
    "💳 Подписка: {subscription}\n"
    "Балансы: купленных {paid} · бонусных {bonus}\n\n"
    "💰 <b>Последние платежи:</b>\n{payments}"
)

USER_NO_PAYMENTS = "<i>платежей нет</i>"

# Строка одного платежа в карточке пользователя
PAYMENT_LINE = (
    "{status_emoji} #{id} {plan} — {amount} {currency} · {date} · <code>{charge_id}</code>"
)

GRANT_BONUS_ASK = (
    "🎁 Сколько бонусных раскладов начислить пользователю <code>{identity}</code>?\n"
    "Пришлите число (отрицательное — списать). <i>Для отмены — /admin</i>"
)

GRANT_BONUS_DONE = "✅ Начислено {count} бонусных раскладов. Новый баланс: {balance}."

GRANT_BONUS_INVALID = "Нужно целое число, например 2 или -1. Попробуйте ещё раз."

BANNED_DONE = "🚫 Пользователь забанен — расклады ему больше недоступны."
UNBANNED_DONE = "✅ Пользователь разбанен."

REFUND_CONFIRM = (
    "↩️ Вернуть платёж #{id} ({plan}, {amount} ⭐️) пользователю <code>{identity}</code>?\n\n"
    "<i>Звёзды вернутся на счёт пользователя. Уже начисленные расклады/подписка "
    "не отзываются — при необходимости скорректируйте балансы вручную.</i>"
)

REFUND_DONE = "✅ Возврат выполнен, платёж #{id} помечен как refunded."
REFUND_ALREADY = "Этот платёж уже возвращён."
REFUND_NOT_STARS = (
    "Возврат из бота доступен только для платежей в Stars. "
    "Веб-платежи (ЮKassa) возвращайте в личном кабинете ЮKassa."
)
REFUND_FAILED = "⚠️ Telegram отклонил возврат: {error}"

BROADCAST_ASK = (
    "📣 Пришлите сообщение для рассылки (текст, фото — что угодно).\n"
    "Оно будет скопировано всем активным пользователям как есть.\n"
    "<i>Для отмены — /admin</i>"
)

BROADCAST_CONFIRM = "Выше — превью рассылки. Отправить <b>{count}</b> пользователям?"

BROADCAST_STARTED = "🚀 Рассылка запущена. По завершении пришлю отчёт."

BROADCAST_REPORT = (
    "📣 <b>Рассылка завершена</b>\n\n"
    "✅ Доставлено: {sent}\n"
    "🚫 Заблокировали бота: {blocked}\n"
    "⚠️ Прочие ошибки: {failed}"
)

BROADCAST_CANCELLED = "Рассылка отменена."
