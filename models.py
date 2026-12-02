"""Thin data-access layer. All datetimes are stored as UTC ISO strings."""
from datetime import datetime, timezone

from db import get_conn

USER_FIELDS = {"timezone", "plan_reminder_time"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- users ----------
def get_user(chat_id: int):
    with get_conn() as c:
        return c.execute(
            "SELECT * FROM users WHERE telegram_chat_id = ?", (chat_id,)
        ).fetchone()


def all_users():
    with get_conn() as c:
        return c.execute("SELECT * FROM users").fetchall()


def create_user(chat_id: int, tz: str, plan_time: str) -> int:
    with get_conn() as c:
        cur = c.execute(
            "INSERT INTO users (telegram_chat_id, timezone, plan_reminder_time, created_at)"
            " VALUES (?, ?, ?, ?)",
            (chat_id, tz, plan_time, _now()),
        )
        return cur.lastrowid


def update_user(chat_id: int, **fields) -> None:
    fields = {k: v for k, v in fields.items() if k in USER_FIELDS}
    if not fields:
        return
    sets = ", ".join(f"{k} = ?" for k in fields)
    with get_conn() as c:
        c.execute(
            f"UPDATE users SET {sets} WHERE telegram_chat_id = ?",
            (*fields.values(), chat_id),
        )


# ---------- tasks ----------
_TASK_SELECT = (
    "SELECT t.*, u.telegram_chat_id AS chat_id, u.timezone AS timezone "
    "FROM tasks t JOIN users u ON u.id = t.user_id "
)


def add_task(user_id: int, title: str, date: str, remind_time: str, remind_at: str) -> int:
    with get_conn() as c:
        cur = c.execute(
            "INSERT INTO tasks (user_id, title, date, remind_time, remind_at, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, title, date, remind_time, remind_at, _now()),
        )
        return cur.lastrowid


def get_task(task_id: int):
    with get_conn() as c:
        return c.execute(_TASK_SELECT + "WHERE t.id = ?", (task_id,)).fetchone()


def tasks_for_date(user_id: int, date: str):
    with get_conn() as c:
        return c.execute(
            "SELECT * FROM tasks WHERE user_id = ? AND date = ? ORDER BY remind_time, id",
            (user_id, date),
        ).fetchall()


def set_status(task_id: int, status: str) -> None:
    completed = _now() if status == "done" else None
    with get_conn() as c:
        c.execute(
            "UPDATE tasks SET status = ?, completed_at = ? WHERE id = ?",
            (status, completed, task_id),
        )


def reschedule_task(task_id: int, remind_at: str, remind_time: str, title: str | None = None) -> None:
    """Set a new reminder moment; reopens the task and resets reminder state."""
    with get_conn() as c:
        c.execute(
            "UPDATE tasks SET remind_at = ?, remind_time = ?, status = 'pending',"
            " nudges = 0, reminded_at = NULL, completed_at = NULL,"
            " title = COALESCE(?, title) WHERE id = ?",
            (remind_at, remind_time, title, task_id),
        )


def mark_reminded(task_id: int) -> None:
    with get_conn() as c:
        c.execute("UPDATE tasks SET reminded_at = ? WHERE id = ?", (_now(), task_id))


def bump_nudges(task_id: int) -> None:
    with get_conn() as c:
        c.execute("UPDATE tasks SET nudges = nudges + 1 WHERE id = ?", (task_id,))


def delete_task(task_id: int) -> None:
    with get_conn() as c:
        c.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def pending_for_restore(since_iso: str):
    """Pending tasks whose reminder is still ahead, or was missed while the bot was down."""
    with get_conn() as c:
        return c.execute(
            _TASK_SELECT
            + "WHERE t.status = 'pending' AND t.reminded_at IS NULL AND t.remind_at > ?",
            (since_iso,),
        ).fetchall()