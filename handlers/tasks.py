"""Listing, editing and deleting tasks."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    CallbackQueryHandler, CommandHandler, ContextTypes,
    ConversationHandler, MessageHandler, filters,
)

import models
import scheduler
from handlers.common import get_user_or_prompt
from handlers.planning import cancel
from utils.formatting import ICON, date_heading, esc, format_tasks
from utils.time_parse import build_remind_at, extract_time, local_today, parse_date_arg, to_iso

HTML = ParseMode.HTML
EDIT_TIME = 0


# ---------- listing ----------
async def _send_days(update, user, offsets) -> None:
    tz = ZoneInfo(user["timezone"])
    today = local_today(tz)
    parts = []
    for off in offsets:
        d = today + timedelta(days=off)
        rows = models.tasks_for_date(user["id"], d.isoformat())
        parts.append(format_tasks(date_heading(d, today), rows))
    await update.effective_chat.send_message("\n\n".join(parts), parse_mode=HTML)


async def today_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if user := await get_user_or_prompt(update):
        await _send_days(update, user, [0])


async def tomorrow_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if user := await get_user_or_prompt(update):
        await _send_days(update, user, [1])


async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_user_or_prompt(update)
    if not user:
        return
    if not context.args:
        await _send_days(update, user, [0, 1])
        return
    tz = ZoneInfo(user["timezone"])
    d = parse_date_arg(context.args[0], tz)
    if d is None:
        await update.effective_chat.send_message(
            "Use a date like 2026-12-25, or: today, tomorrow, yesterday."
        )
        return
    await _send_days(update, user, [(d - local_today(tz)).days])


# ---------- pickers (/edit, /delete) ----------
async def _picker(update, prefix: str, verb: str) -> None:
    user = await get_user_or_prompt(update)
    if not user:
        return
    today = local_today(ZoneInfo(user["timezone"]))
    buttons = []
    for off in (0, 1):
        d = today + timedelta(days=off)
        for r in models.tasks_for_date(user["id"], d.isoformat()):
            label = f"{ICON[r['status']]} {d:%a} {r['remind_time']} {r['title'][:28]}"
            buttons.append([InlineKeyboardButton(label, callback_data=f"{prefix}:{r['id']}")])
    if not buttons:
        await update.effective_chat.send_message("No tasks for today or tomorrow.")
        return
    await update.effective_chat.send_message(
        f"Which task do you want to {verb}?", reply_markup=InlineKeyboardMarkup(buttons)
    )


async def delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _picker(update, "del", "delete")


async def edit_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _picker(update, "edit", "edit")


async def delete_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    task = models.get_task(int(query.data.split(":")[1]))
    if not task or task["chat_id"] != query.message.chat_id:
        await query.answer("Task not found.", show_alert=True)
        return
    scheduler.cancel_task_jobs(context.job_queue, task["id"])
    models.delete_task(task["id"])
    await query.answer("Deleted")
    await query.edit_message_text(f"🗑 Deleted: <b>{esc(task['title'])}</b>", parse_mode=HTML)


# ---------- edit conversation ----------
async def edit_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    task = models.get_task(int(query.data.split(":")[1]))
    if not task or task["chat_id"] != query.message.chat_id:
        await query.answer("Task not found.", show_alert=True)
        return ConversationHandler.END
    await query.answer()
    context.user_data["edit_task"] = task["id"]
    await update.effective_chat.send_message(
        f"✏️ <b>{esc(task['title'])}</b> (currently {task['remind_time']})\n"
        "Send the new time, e.g. <code>15:30</code> — optionally followed by a new title, "
        "e.g. <code>15:30 Gym session</code>.",
        parse_mode=HTML,
    )
    return EDIT_TIME


async def edit_receive(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    task_id = context.user_data.get("edit_task")
    task = models.get_task(task_id) if task_id else None
    if not task:
        return ConversationHandler.END
    title, t = extract_time(update.message.text)
    if t is None:
        await update.effective_chat.send_message("I couldn't read that time. Try 15:30 or 3pm.")
        return EDIT_TIME

    remind_at = build_remind_at(date.fromisoformat(task["date"]), t, ZoneInfo(task["timezone"]))
    if remind_at <= datetime.now(timezone.utc):
        await update.effective_chat.send_message(f"⚠️ {t:%H:%M} has already passed. Send a later time.")
        return EDIT_TIME

    models.reschedule_task(task["id"], to_iso(remind_at), f"{t:%H:%M}", title or None)
    scheduler.schedule_task(context.job_queue, task["id"], task["chat_id"], remind_at)
    context.user_data.pop("edit_task", None)
    await update.effective_chat.send_message(
        f"✔ Updated: <code>{t:%H:%M}</code> {esc(title or task['title'])}", parse_mode=HTML
    )
    return ConversationHandler.END


def build_edit_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CallbackQueryHandler(edit_start, pattern=r"^edit:\d+$")],
        states={EDIT_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_receive)]},
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )