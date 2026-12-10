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


_conn = None
_settings = None   # in-memory copy of the settings table


def _connection():
    """One shared connection (opened once) instead of one per query: much
    lighter on a Pi 3B's CPU and SD card."""
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.DB_PATH, timeout=10, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA synchronous=NORMAL")
        _conn.execute("PRAGMA foreign_keys=ON")
    return _conn


@contextmanager
def tx():
    """Serialized transaction; commits on success, rolls back on error."""
    with _lock:
        conn = _connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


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
        if "note" not in cols:   # why a locker needs attention, shown to staff
            c.execute("ALTER TABLE lockers ADD COLUMN note TEXT")
        if "pin_enc" not in cols:   # PIN encrypted with this Pi's secret key, for staff display
            c.execute("ALTER TABLE lockers ADD COLUMN pin_enc TEXT")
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


_settings_version = None


def _fresh_settings():
    """Settings from memory, reloaded if anything (including another program,
    e.g. `smartlocker set-password`) has changed the database since."""
    global _settings, _settings_version
    with tx() as c:
        version = c.execute("PRAGMA data_version").fetchone()[0]
        if _settings is None or version != _settings_version:
            _settings = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM settings")}
            _settings_version = version
    return _settings


def get_setting(key):
    with _lock:
        return _fresh_settings().get(key, config.DEFAULT_SETTINGS.get(key))


def get_int(key):
    return int(get_setting(key))


def all_settings():
    with _lock:
        return dict(_fresh_settings())


def set_setting(key, value):
    with tx() as c:
        c.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
        if _settings is not None:
            _settings[key] = str(value)


def log(kind, locker_id=None, detail="", actor="system"):
    with tx() as c:
        c.execute("INSERT INTO events(ts, locker_id, kind, detail, actor) VALUES (?,?,?,?,?)",
                  (time.time(), locker_id, kind, detail, actor))
