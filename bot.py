import logging
import warnings

from telegram import Update
from telegram.ext import (
    Application, ApplicationBuilder, ApplicationHandlerStop,
    CallbackQueryHandler, CommandHandler, ContextTypes, TypeHandler,
)
from telegram.warnings import PTBUserWarning

import db
import scheduler
from config import ALLOWED_USER_IDS, BOT_TOKEN
from handlers import callbacks, planning, start, tasks

warnings.filterwarnings("ignore", category=PTBUserWarning)
logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("planner_bot")


async def gatekeeper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Optional allow-list so only you can use your bot."""
    user = update.effective_user
    if ALLOWED_USER_IDS and (user is None or user.id not in ALLOWED_USER_IDS):
        raise ApplicationHandlerStop


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Unhandled error", exc_info=context.error)


async def post_init(app: Application) -> None:
    await app.bot.set_my_commands(start.BOT_COMMANDS)
    scheduler.restore_all(app.job_queue)


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN is missing. Copy .env.example to .env and fill it in.")
    db.init_db()

    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .connect_timeout(30)
        .get_updates_connect_timeout(30)
        .post_init(post_init)
        .build()
    )

    app.add_handler(TypeHandler(Update, gatekeeper), group=-1)

    # conversations first so they get priority on text messages
    app.add_handler(planning.build_plan_handler())
    app.add_handler(tasks.build_edit_handler())

    app.add_handler(CommandHandler("start", start.start))
    app.add_handler(CommandHandler("help", start.help_cmd))
    app.add_handler(CommandHandler("menu", start.menu_cmd))
    app.add_handler(CommandHandler("settings", start.settings))
    app.add_handler(CommandHandler("settime", start.set_time))
    app.add_handler(CommandHandler("settimezone", start.set_timezone))
    app.add_handler(CommandHandler("today", tasks.today_cmd))
    app.add_handler(CommandHandler("tomorrow", tasks.tomorrow_cmd))
    app.add_handler(CommandHandler("list", tasks.list_cmd))
    app.add_handler(CommandHandler("edit", tasks.edit_cmd))
    app.add_handler(CommandHandler("delete", tasks.delete_cmd))
    app.add_handler(CommandHandler("cancel", planning.cancel))

    app.add_handler(CallbackQueryHandler(callbacks.task_action, pattern=r"^(done|later|skip|snz|back):"))
    app.add_handler(CallbackQueryHandler(tasks.delete_callback, pattern=r"^del:\d+$"))
    app.add_handler(CallbackQueryHandler(start.menu_callback, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(start.set_time_callback, pattern=r"^st:"))

    app.add_error_handler(on_error)

    log.info("Bot started")
    app.run_polling(bootstrap_retries=5, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()