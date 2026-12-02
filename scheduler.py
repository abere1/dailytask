"""Reminder jobs. The database is the source of truth; jobs are rebuilt on startup."""
import logging
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes, JobQueue

import models
from config import NUDGE_MINUTES
from utils.formatting import esc
from utils.time_parse import from_iso, local_today

log = logging.getLogger(__name__)
HTML = ParseMode.HTML


# ---------- keyboards ----------
def task_keyboard(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Done", callback_data=f"done:{task_id}"),
        InlineKeyboardButton("⏳ Later", callback_data=f"later:{task_id}"),
        InlineKeyboardButton("⏭ Skip", callback_data=f"skip:{task_id}"),
    ]])


def later_keyboard(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("15 min", callback_data=f"snz:{task_id}:15"),
            InlineKeyboardButton("30 min", callback_data=f"snz:{task_id}:30"),
            InlineKeyboardButton("1 hour", callback_data=f"snz:{task_id}:60"),
            InlineKeyboardButton("2 hours", callback_data=f"snz:{task_id}:120"),
        ],
        [InlineKeyboardButton("✏️ Pick a time", callback_data=f"edit:{task_id}")],
        [InlineKeyboardButton("« Back", callback_data=f"back:{task_id}")],
    ])


# ---------- task reminders ----------
def cancel_task_jobs(job_queue: JobQueue, task_id: int) -> None:
    for name in (f"reminder_{task_id}", f"nudge_{task_id}"):
        for job in job_queue.get_jobs_by_name(name):
            job.schedule_removal()


def schedule_task(job_queue: JobQueue, task_id: int, chat_id: int, when_utc: datetime) -> None:
    cancel_task_jobs(job_queue, task_id)
    delay = max((when_utc - datetime.now(timezone.utc)).total_seconds(), 1)
    job_queue.run_once(
        send_reminder, when=delay,
        data={"task_id": task_id, "chat_id": chat_id}, name=f"reminder_{task_id}",
    )


async def send_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    task = models.get_task(context.job.data["task_id"])
    if not task or task["status"] != "pending":
        return
    await context.bot.send_message(
        chat_id=task["chat_id"],
        text=f"⏰ <b>{esc(task['title'])}</b>\nIt's {task['remind_time']} — did you do it?",
        parse_mode=HTML,
        reply_markup=task_keyboard(task["id"]),
    )
    models.mark_reminded(task["id"])
    if NUDGE_MINUTES > 0 and task["nudges"] < 1:
        context.job_queue.run_once(
            send_nudge, when=NUDGE_MINUTES * 60,
            data={"task_id": task["id"]}, name=f"nudge_{task['id']}",
        )


async def send_nudge(context: ContextTypes.DEFAULT_TYPE) -> None:
    task = models.get_task(context.job.data["task_id"])
    if not task or task["status"] != "pending":
        return
    models.bump_nudges(task["id"])
    await context.bot.send_message(
        chat_id=task["chat_id"],
        text=f"👀 Still pending: <b>{esc(task['title'])}</b>",
        parse_mode=HTML,
        reply_markup=task_keyboard(task["id"]),
    )


# ---------- evening planning reminder ----------
def schedule_plan_reminder(job_queue: JobQueue, user) -> None:
    chat_id = user["telegram_chat_id"]
    name = f"plan_{chat_id}"
    for job in job_queue.get_jobs_by_name(name):
        job.schedule_removal()
    h, m = map(int, user["plan_reminder_time"].split(":"))
    job_queue.run_daily(
        plan_reminder,
        time=dtime(h, m, tzinfo=ZoneInfo(user["timezone"])),
        data={"chat_id": chat_id},
        name=name,
    )


async def plan_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = context.job.data["chat_id"]
    user = models.get_user(chat_id)
    if not user:
        return
    tomorrow = local_today(ZoneInfo(user["timezone"])) + timedelta(days=1)
    existing = models.tasks_for_date(user["id"], tomorrow.isoformat())
    if existing:
        text = (f"🌙 You already have {len(existing)} task(s) for tomorrow. "
                "Want to add more?")
    else:
        text = "🌙 Time to plan tomorrow! What do you want to get done?"
    await context.bot.send_message(
        chat_id=chat_id, text=text,
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("📝 Plan tomorrow", callback_data="plan_start")]]
        ),
    )


# ---------- startup ----------
def restore_all(job_queue: JobQueue) -> None:
    for user in models.all_users():
        schedule_plan_reminder(job_queue, user)
    since = (datetime.now(timezone.utc) - timedelta(hours=12)).isoformat()
    rows = models.pending_for_restore(since)
    for row in rows:
        schedule_task(job_queue, row["id"], row["chat_id"], from_iso(row["remind_at"]))
    log.info("Restored %d reminder(s) and %d user(s)", len(rows), len(models.all_users()))