import sqlite3
from contextlib import contextmanager

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_chat_id   INTEGER NOT NULL UNIQUE,
    timezone           TEXT    NOT NULL,
    plan_reminder_time TEXT    NOT NULL,          -- local 'HH:MM'
    created_at         TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title        TEXT    NOT NULL,
    date         TEXT    NOT NULL,                -- local 'YYYY-MM-DD'
    remind_time  TEXT    NOT NULL,                -- local 'HH:MM' (shown to user)
    remind_at    TEXT    NOT NULL,                -- UTC ISO: next reminder moment
    status       TEXT    NOT NULL DEFAULT 'pending',  -- pending | done | skipped
    nudges       INTEGER NOT NULL DEFAULT 0,
    reminded_at  TEXT,                            -- UTC ISO: when last reminder was sent
    created_at   TEXT    NOT NULL,
    completed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_tasks_user_date ON tasks(user_id, date);
CREATE INDEX IF NOT EXISTS idx_tasks_pending   ON tasks(status, remind_at);
"""


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)