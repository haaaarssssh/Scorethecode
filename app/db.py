"""SQLite persistence for every run. One short-lived connection per call keeps it thread-safe
under FastAPI's thread pool, without needing an ORM.
"""
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.environ.get("CODEJUDGE_DB", "codejudge.db")


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init():
    with _connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, status TEXT NOT NULL,
            reward REAL NOT NULL, request_json TEXT NOT NULL, response_json TEXT NOT NULL)""")


def save(execution_id, status, reward, request_json, response_json):
    with _connect() as c:
        c.execute("INSERT INTO runs VALUES (?,?,?,?,?,?)",
                  (execution_id, datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   status, reward, request_json, response_json))


def get(execution_id):
    with _connect() as c:
        row = c.execute("SELECT response_json FROM runs WHERE id = ?", (execution_id,)).fetchone()
    return row["response_json"] if row else None


def history(limit=50):
    with _connect() as c:
        rows = c.execute("SELECT id, created_at, status, reward FROM runs "
                         "ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
