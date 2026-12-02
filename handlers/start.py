from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import models
import scheduler
from config import DEFAULT_PLAN_TIME, DEFAULT_TIMEZONE
from handlers import tasks
from handlers.common import get_user_or_prompt
from utils.time_parse import parse_time

HTML = ParseMode.HTML

# Shown in Telegram's own "/" command menu
BOT_COMMANDS = [
    BotCommand("menu", "Show the main menu"),
    BotCommand("plan", "Plan tomorrow's tasks"),
    BotCommand("today", "Today's tasks"),
    BotCommand("tomorrow", "Tomorrow's tasks"),
    BotCommand("list", "List tasks (optionally for a date)"),
    BotCommand("edit", "Edit a task"),
    BotCommand("delete", "Delete a task"),
    BotCommand("settings", "Settings"),
    BotCommand("settime", "Change planning reminder time"),
    BotCommand("settimezone", "Change timezone"),
    BotCommand("cancel", "Stop what I'm doing"),
]

MENU_KB = InlineKeyboardMarkup([
    [InlineKeyboardButton("📝 Plan tomorrow", callback_data="plan_start")],
    [
        InlineKeyboardButton("📅 Today", callback_data="menu:today"),
        InlineKeyboardButton("🌅 Tomorrow", callback_data="menu:tomorrow"),
    ],
    [InlineKeyboardButton("📋 Today + tomorrow", callback_data="menu:list")],
    [
        InlineKeyboardButton("✏️ Edit task", callback_data="menu:edit"),
        InlineKeyboardButton("🗑 Delete task", callback_data="menu:delete"),
    ],
    [InlineKeyboardButton("⚙️ Settings", callback_data="menu:settings")],
])

BACK_KB = InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="menu:home")]])

PLAN_TIMES = ["18:00", "19:00", "20:00", "21:00", "22:00", "23:00"]


def _settings_kb() -> InlineKeyboardMarkup:
    btns = [InlineKeyboardButton(t, callback_data=f"st:{t}") for t in PLAN_TIMES]
    return InlineKeyboardMarkup([btns[:3], btns[3:], [InlineKeyboardButton("🏠 Menu", callback_data="menu:home")]])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    user = models.get_user(chat_id)
    if user is None:
        models.create_user(chat_id, DEFAULT_TIMEZONE, DEFAULT_PLAN_TIME)
        user = models.get_user(chat_id)
        scheduler.schedule_plan_reminder(context.job_queue, user)
    await update.effective_chat.send_message(
        "👋 Hi! I help you plan your days.\n\n"
        f"Every evening at <b>{user['plan_reminder_time']}</b> ({user['timezone']}) "
        "I'll ask you to plan tomorrow. Each task gets a time, and when it comes "
        "I'll ask if you did it.\n\nWhat would you like to do?",
        parse_mode=HTML,
        reply_markup=MENU_KB,
    )


async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_chat.send_message("What would you like to do?", reply_markup=MENU_KB)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_chat.send_message(
        "Choose an action below. You can also use the slash commands.",
        reply_markup=MENU_KB,
    )


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    action = query.data.split(":", 1)[1]
    if action == "home":
        await query.edit_message_text("What would you like to do?", reply_markup=MENU_KB)
        return
    handlers = {
        "today": tasks.today_cmd,
        "tomorrow": tasks.tomorrow_cmd,
        "list": tasks.list_cmd,
        "edit": tasks.edit_cmd,
        "delete": tasks.delete_cmd,
        "settings": settings,
    }
    if action in handlers:
        await handlers[action](update, context)


async def settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_user_or_prompt(update)
    if not user:
        return
    await update.effective_chat.send_message(
        f"⚙️ <b>Settings</b>\nPlanning reminder: <code>{user['plan_reminder_time']}</code>\n"
        f"Timezone: <code>{user['timezone']}</code>\n\n"
        "Tap a time to change when I ask you to plan. "
        "For another time use /settime 21:30. "
        "To change timezone use /settimezone Africa/Addis_Ababa.",
        parse_mode=HTML,
        reply_markup=_settings_kb(),
    )


async def set_time_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = query.message.chat_id
    t = parse_time(query.data.split(":", 1)[1])
    if not models.get_user(chat_id) or t is None:
        await query.answer()
        return
    models.update_user(chat_id, plan_reminder_time=f"{t:%H:%M}")
    scheduler.schedule_plan_reminder(context.job_queue, models.get_user(chat_id))
    await query.answer("Saved")
    await query.edit_message_text(
        f"✔ I'll ask you to plan every day at {t:%H:%M}.", reply_markup=BACK_KB
    )


async def set_time(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_user_or_prompt(update)
    if not user:
        return
    t = parse_time(" ".join(context.args)) if context.args else None
    if t is None:
        await update.effective_chat.send_message("Usage: /settime 21:30 (or 9pm)")
        return
    models.update_user(update.effective_chat.id, plan_reminder_time=f"{t:%H:%M}")
    scheduler.schedule_plan_reminder(context.job_queue, models.get_user(update.effective_chat.id))
    await update.effective_chat.send_message(f"✔ I'll ask you to plan every day at {t:%H:%M}.")


async def set_timezone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_user_or_prompt(update)
    if not user:
        return
    name = context.args[0] if context.args else ""
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        await update.effective_chat.send_message(
            "Usage: /settimezone Africa/Addis_Ababa\n(Use a name like Area/City.)"
        )
        return
    models.update_user(update.effective_chat.id, timezone=name)
    scheduler.schedule_plan_reminder(context.job_queue, models.get_user(update.effective_chat.id))
    await update.effective_chat.send_message(
        f"✔ Timezone set to {name}. Tasks you already planned keep their original times."
    )