"""SQLite mein har run ka record save karta hai. Har function apna connection khud kholta aur
band karta hai, isliye alag-alag threads mein bhi safe hai (koi connection share nahi hota).
"""
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.environ.get("SCORETHECODE_DB", "scorethecode.db")


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # rows ko dictionary ki tarah padh sakte hain
    # Table na ho to bana do. Har baar chalana sasta hai, aur startup code ki zaroorat nahi padti.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS runs ("
        "id TEXT PRIMARY KEY, created_at TEXT NOT NULL, status TEXT NOT NULL, "
        "reward REAL NOT NULL, request_json TEXT NOT NULL, response_json TEXT NOT NULL)"
    )
    return conn


def save(execution_id, status, reward, request_json, response_json):
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = connect()
    conn.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?)",
                 (execution_id, created_at, status, reward, request_json, response_json))
    conn.commit()
    conn.close()


def get(execution_id):
    conn = connect()
    row = conn.execute("SELECT response_json FROM runs WHERE id = ?", (execution_id,)).fetchone()
    conn.close()
    if row is None:
        return None
    return row["response_json"]


def history(limit=50):
    conn = connect()
    rows = conn.execute(
        "SELECT id, created_at, status, reward FROM runs ORDER BY created_at DESC, rowid DESC LIMIT ?",
        (limit,)).fetchall()
    conn.close()
    result = []
    for row in rows:
        result.append(dict(row))
    return result
