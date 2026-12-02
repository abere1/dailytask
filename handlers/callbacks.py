"""Done / Later / Skip buttons on reminders."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

import models
import scheduler
from utils.formatting import esc
from utils.time_parse import to_iso

HTML = ParseMode.HTML


async def task_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    parts = query.data.split(":")
    action, task_id = parts[0], int(parts[1])

    task = models.get_task(task_id)
    if not task or task["chat_id"] != query.message.chat_id:
        await query.answer("Task not found (maybe deleted).", show_alert=True)
        return
    title = esc(task["title"])

    if action == "done":
        scheduler.cancel_task_jobs(context.job_queue, task_id)
        models.set_status(task_id, "done")
        await query.answer("Nice work! ✅")
        await query.edit_message_text(f"✅ <b>{title}</b> — done!", parse_mode=HTML)

    elif action == "skip":
        scheduler.cancel_task_jobs(context.job_queue, task_id)
        models.set_status(task_id, "skipped")
        await query.answer("Skipped")
        await query.edit_message_text(f"⏭ <b>{title}</b> — skipped.", parse_mode=HTML)

    elif action == "later":
        await query.answer()
        await query.edit_message_reply_markup(scheduler.later_keyboard(task_id))

    elif action == "back":
        await query.answer()
        await query.edit_message_reply_markup(scheduler.task_keyboard(task_id))

    elif action == "snz":
        minutes = int(parts[2])
        when = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        local = when.astimezone(ZoneInfo(task["timezone"]))
        models.reschedule_task(task_id, to_iso(when), f"{local:%H:%M}")
        scheduler.schedule_task(context.job_queue, task_id, task["chat_id"], when)
        await query.answer(f"I'll remind you at {local:%H:%M}")
        await query.edit_message_text(
            f"⏳ <b>{title}</b> — I'll ask again at {local:%H:%M}.", parse_mode=HTML
        )