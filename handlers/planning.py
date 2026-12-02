"""Planning flow: send tasks (one per line, optional time), bot asks for missing times."""
import re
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
from utils.formatting import date_heading, esc, format_tasks
from utils.time_parse import build_remind_at, extract_time, local_today, to_iso

HTML = ParseMode.HTML
TITLES, TIME = range(2)

FINISH_KB = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Finish", callback_data="plan_finish")]])
QUICK_TIMES = ["07:00", "09:00", "12:00", "15:00", "18:00", "20:00"]


def _time_kb() -> InlineKeyboardMarkup:
    btns = [InlineKeyboardButton(t, callback_data=f"qt:{t}") for t in QUICK_TIMES]
    return InlineKeyboardMarkup([btns[:3], btns[3:]])


async def plan_entry(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
    user = await get_user_or_prompt(update)
    if not user:
        return ConversationHandler.END

    today = local_today(ZoneInfo(user["timezone"]))
    use_today = bool(context.args) and context.args[0].lower() == "today"
    target = today if use_today else today + timedelta(days=1)
    context.user_data["plan"] = {"date": target.isoformat(), "queue": [], "added": 0}

    await update.effective_chat.send_message(
        f"📝 Planning <b>{esc(date_heading(target, today))}</b>.\n\n"
        "Send your tasks, one per line. Add a time like <code>Gym 06:30</code> or "
        "<code>Study @ 2pm</code> — or leave it off and I'll ask.\n\n"
        "Tap Finish (or send /done) when you're done.",
        parse_mode=HTML, reply_markup=FINISH_KB,
    )
    return TITLES


async def _try_add(update, context, user, plan, title, t) -> bool:
    chat = update.effective_chat
    tz = ZoneInfo(user["timezone"])
    remind_at = build_remind_at(date.fromisoformat(plan["date"]), t, tz)
    if remind_at <= datetime.now(timezone.utc):
        await chat.send_message(f"⚠️ {t:%H:%M} has already passed for that day.")
        return False
    task_id = models.add_task(user["id"], title, plan["date"], f"{t:%H:%M}", to_iso(remind_at))
    scheduler.schedule_task(context.job_queue, task_id, user["telegram_chat_id"], remind_at)
    plan["added"] += 1
    await chat.send_message(f"✔ <code>{t:%H:%M}</code> {esc(title)}", parse_mode=HTML)
    return True


async def _next(update, context, plan) -> int:
    chat = update.effective_chat
    if plan["queue"]:
        await chat.send_message(
            f"What time for <b>{esc(plan['queue'][0])}</b>?\n"
            "Type e.g. <code>14:30</code> or <code>2pm</code>, or tap one:",
            parse_mode=HTML, reply_markup=_time_kb(),
        )
        return TIME
    await chat.send_message(
        f"{plan['added']} task(s) added. Send another or tap Finish.", reply_markup=FINISH_KB
    )
    return TITLES


async def on_titles(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    plan = context.user_data.get("plan")
    user = models.get_user(update.effective_chat.id)
    if not plan or not user:
        return ConversationHandler.END

    for raw in update.message.text.splitlines():
        line = re.sub(r"^(?:[-•*]|\d+[.)])\s+", "", raw.strip())
        if not line:
            continue
        title, t = extract_time(line)
        if not title:
            await update.effective_chat.send_message(f"A time needs a task name: “{line}”")
            continue
        if t is None:
            plan["queue"].append(title)
        elif not await _try_add(update, context, user, plan, title, t):
            plan["queue"].append(title)
    return await _next(update, context, plan)


async def _handle_time(update, context, t) -> int:
    plan = context.user_data.get("plan")
    user = models.get_user(update.effective_chat.id)
    if not plan or not user or not plan["queue"]:
        return ConversationHandler.END
    if await _try_add(update, context, user, plan, plan["queue"][0], t):
        plan["queue"].pop(0)
    return await _next(update, context, plan)


async def on_time(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    _, t = extract_time(update.message.text)
    if t is None:
        await update.effective_chat.send_message("I couldn't read that time. Try 14:30 or 2pm.")
        return TIME
    return await _handle_time(update, context, t)


async def on_quick_time(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    _, t = extract_time(update.callback_query.data.split(":", 1)[1])
    return await _handle_time(update, context, t)


async def finish(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
    plan = context.user_data.pop("plan", None)
    user = models.get_user(update.effective_chat.id)
    if not plan or not user:
        await update.effective_chat.send_message("Nothing to finish. Use /plan to start.")
        return ConversationHandler.END

    d = date.fromisoformat(plan["date"])
    today = local_today(ZoneInfo(user["timezone"]))
    rows = models.tasks_for_date(user["id"], plan["date"])
    text = format_tasks(date_heading(d, today), rows)
    if plan["queue"]:
        text += "\n\n⚠️ Not saved (no time given): " + ", ".join(esc(x) for x in plan["queue"])
    if rows:
        text += "\n\nI'll remind you at each time. 💪"
    await update.effective_chat.send_message(text, parse_mode=HTML)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("plan", None)
    context.user_data.pop("edit_task", None)
    await update.effective_chat.send_message("Stopped. Tasks you already added are saved.")
    return ConversationHandler.END


def build_plan_handler() -> ConversationHandler:
    text_only = filters.TEXT & ~filters.COMMAND
    return ConversationHandler(
        entry_points=[
            CommandHandler("plan", plan_entry),
            CallbackQueryHandler(plan_entry, pattern=r"^plan_start$"),
        ],
        states={
            TITLES: [MessageHandler(text_only, on_titles)],
            TIME: [
                MessageHandler(text_only, on_time),
                CallbackQueryHandler(on_quick_time, pattern=r"^qt:"),
            ],
        },
        fallbacks=[
            CommandHandler("done", finish),
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(finish, pattern=r"^plan_finish$"),
        ],
        allow_reentry=True,
    )