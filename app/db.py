"""SQLite setup — tasks + steps schema and logging helpers."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "aevora.db"


def _ensure_dir() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_conn():
    _ensure_dir()
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Create tables if they don't exist."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                task_text   TEXT    NOT NULL,
                status      TEXT    NOT NULL DEFAULT 'pending',
                created_at  TEXT    NOT NULL,
                completed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS steps (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id         INTEGER NOT NULL REFERENCES tasks(id),
                step_number     INTEGER NOT NULL,
                action_json     TEXT    NOT NULL,
                reasoning       TEXT,
                screenshot_hash TEXT,
                created_at      TEXT    NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_steps_task_id ON steps(task_id);
            """
        )


def create_task(task_text: str) -> int:
    """Insert a new task row and return its id."""
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (task_text, status, created_at) VALUES (?, 'running', ?)",
            (task_text, now),
        )
        return cur.lastrowid  # type: ignore[return-value]


def update_task_status(task_id: int, status: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ? WHERE id = ?",
            (status, now, task_id),
        )


def log_step(
    task_id: int,
    step_number: int,
    action_json: str,
    reasoning: str,
    screenshot_hash: str,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO steps
               (task_id, step_number, action_json, reasoning, screenshot_hash, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (task_id, step_number, action_json, reasoning, screenshot_hash, now),
        )


def get_task(task_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None


def get_steps(task_id: int) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM steps WHERE task_id = ? ORDER BY step_number", (task_id,)
        ).fetchall()
        return [dict(r) for r in rows]
