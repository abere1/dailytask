import os

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
DB_PATH = os.getenv("DB_PATH", "planner.db")
DEFAULT_TIMEZONE = os.getenv("DEFAULT_TIMEZONE", "Africa/Addis_Ababa")
DEFAULT_PLAN_TIME = os.getenv("DEFAULT_PLAN_TIME", "21:00")
NUDGE_MINUTES = int(os.getenv("NUDGE_MINUTES", "10"))
ALLOWED_USER_IDS = {
    int(x) for x in os.getenv("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x
}