# Telegram Planning Bot

Plan tomorrow in the evening → get a reminder at each task's time → tap Done / Later / Skip.

## Setup
1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
2. `cp .env.example .env` and fill in `BOT_TOKEN`
   (optionally `ALLOWED_USER_IDS` so only you can use it).
3. Install and run (Python 3.10+):
   ```bash
   python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   python bot.py
   ```
4. Open your bot in Telegram and send `/start`.

## Using it
- Use the buttons shown by `/start` or `/menu` for common actions; slash commands still work too.
- Every evening (default 21:00) the bot asks you to plan tomorrow.
- `/plan`: send tasks one per line. `Gym 06:30`, `Study @ 2pm`, or just `Read` (the bot asks the time).
- At each task's time: ✅ Done · ⏳ Later (15m / 30m / 1h / 2h / pick a time) · ⏭ Skip.
  If you ignore it, you get one nudge after `NUDGE_MINUTES`.
- `/today`, `/tomorrow`, `/list [date]` to view tasks. `/edit`, `/delete` to change them.
- `/settime 21:30` and `/settimezone Africa/Addis_Ababa` for settings.

## How it works
- SQLite (`planner.db`) is the source of truth. On startup every pending reminder is rebuilt,
  and reminders missed while the bot was down (last 12h) fire right away.
- Times are stored in UTC and shown in your timezone.

## Deploying
Run `python bot.py` on a VPS (use systemd or Docker) or Railway/Fly.io.
Keep `planner.db` on a persistent volume or your tasks are lost on redeploy
(set `DB_PATH` to the volume path).

## Layout
```
bot.py            entry point, handler registration
config.py         env settings
db.py / models.py database + queries
scheduler.py      reminder, nudge and evening-planning jobs
handlers/         start, planning, tasks (list/edit/delete), callbacks (buttons)
utils/            time parsing, message formatting
```