import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", "data")).resolve()
MEDIA_DIR = DATA_DIR / "media"
POSTER_DIR = DATA_DIR / "posters"
DB_PATH = DATA_DIR / "streambox.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT UNIQUE NOT NULL COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS media (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('movie', 'music')),
    genre TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL,
    poster TEXT,
    size INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    for folder in (MEDIA_DIR, POSTER_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    # Remove partial uploads left behind by a restart.
    for part in MEDIA_DIR.glob("*.part"):
        part.unlink()
    with connect() as conn:
        conn.executescript(SCHEMA)
