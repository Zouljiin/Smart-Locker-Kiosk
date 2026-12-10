"""SQLite storage. One file, no server to run or maintain."""
import sqlite3
import threading
import time
from contextlib import contextmanager

from . import config

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS lockers (
    id              INTEGER PRIMARY KEY,         -- locker number shown to people
    uid             TEXT UNIQUE,                 -- module chip ID (from firmware)
    size            TEXT NOT NULL DEFAULT 'laptop',
    status          TEXT NOT NULL DEFAULT 'available',
    customer_name   TEXT,
    customer_phone  TEXT,
    ticket          TEXT,
    ref             TEXT,                        -- drop-off reference shown to customer
    pin_hash        TEXT,
    pin_set_at      REAL,
    enabled         INTEGER NOT NULL DEFAULT 1,
    updated_at      REAL
);
CREATE TABLE IF NOT EXISTS staff (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL,
    card_id  TEXT UNIQUE NOT NULL,
    active   INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         REAL NOT NULL,
    locker_id  INTEGER,
    kind       TEXT NOT NULL,
    detail     TEXT,
    actor      TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
"""


def _connect():
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def tx():
    """Serialized transaction; commits on success, rolls back on error."""
    with _lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    new_demo = config.DB_PATH != config.REAL_DB_PATH and not config.DB_PATH.exists()
    with tx() as c:
        c.executescript(SCHEMA)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(lockers)")}
        if "module_fw" not in cols:
            c.execute("ALTER TABLE lockers ADD COLUMN module_fw TEXT")
        if "module_proto" not in cols:
            c.execute("ALTER TABLE lockers ADD COLUMN module_proto INTEGER")
        if new_demo and config.REAL_DB_PATH.exists():
            # Demo data starts with the real admin password, settings and staff
            # cards, so the same logins work. Lockers and history stay separate.
            c.execute("ATTACH DATABASE ? AS real", (str(config.REAL_DB_PATH),))
            c.execute("INSERT OR IGNORE INTO settings SELECT * FROM real.settings")
            c.execute("INSERT OR IGNORE INTO staff SELECT * FROM real.staff")
            c.commit()
            c.execute("DETACH DATABASE real")
        for k, v in config.DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))


def get_setting(key):
    with tx() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else config.DEFAULT_SETTINGS.get(key)


def get_int(key):
    return int(get_setting(key))


def all_settings():
    with tx() as c:
        return {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM settings")}


def set_setting(key, value):
    with tx() as c:
        c.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def log(kind, locker_id=None, detail="", actor="system"):
    with tx() as c:
        c.execute("INSERT INTO events(ts, locker_id, kind, detail, actor) VALUES (?,?,?,?,?)",
                  (time.time(), locker_id, kind, detail, actor))
