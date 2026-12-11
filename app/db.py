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

# Settings (admin password, branding, email...) and staff cards always live in
# the real database, so demo mode is the same system with the same logins.
# Only lockers and their history are kept apart. In demo mode the real
# database is attached to the demo one as "shared".
DEMO = config.DB_PATH != config.REAL_DB_PATH
S = "shared" if DEMO else "main"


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
        if DEMO:
            _conn.execute("ATTACH DATABASE ? AS shared", (str(config.REAL_DB_PATH),))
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


def _prepare_shared():
    """Create the real database's tables and default settings, and fold in
    settings and staff cards that older versions kept only in the demo
    database (for example, the password the installer saved while demo mode
    was on)."""
    real = sqlite3.connect(config.REAL_DB_PATH, timeout=10)
    try:
        real.execute("PRAGMA journal_mode=WAL")
        real.executescript(SCHEMA)
        demo_path = config.DATA_DIR / "locker-demo.db"
        if demo_path.exists():
            real.execute("ATTACH DATABASE ? AS demo", (str(demo_path),))
            tables = {r[0] for r in real.execute("SELECT name FROM demo.sqlite_master WHERE type='table'")}
            if "settings" in tables:
                current = dict(real.execute("SELECT key, value FROM main.settings"))
                for key, value in real.execute("SELECT key, value FROM demo.settings").fetchall():
                    cur = current.get(key)
                    if cur is None or (cur == config.DEFAULT_SETTINGS.get(key) and value != cur):
                        real.execute("INSERT INTO main.settings(key, value) VALUES (?, ?) "
                                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
                real.execute("DELETE FROM demo.settings")
            if "staff" in tables:
                real.execute("INSERT OR IGNORE INTO main.staff(name, card_id, active) "
                             "SELECT name, card_id, active FROM demo.staff")
                real.execute("DELETE FROM demo.staff")
            real.commit()
            real.execute("DETACH DATABASE demo")
        for k, v in config.DEFAULT_SETTINGS.items():
            real.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
        real.commit()
    finally:
        real.close()


def init():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    _prepare_shared()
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


_settings_version = None


def _fresh_settings():
    """Settings from memory, reloaded if anything (including another program,
    e.g. `smartlocker set-password`) has changed the database since."""
    global _settings, _settings_version
    with tx() as c:
        version = c.execute(f"PRAGMA {S}.data_version").fetchone()[0]
        if _settings is None or version != _settings_version:
            _settings = {r["key"]: r["value"] for r in c.execute(f"SELECT key, value FROM {S}.settings")}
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
        c.execute(f"INSERT INTO {S}.settings(key, value) VALUES (?, ?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
        if _settings is not None:
            _settings[key] = str(value)


def log(kind, locker_id=None, detail="", actor="system"):
    with tx() as c:
        c.execute("INSERT INTO events(ts, locker_id, kind, detail, actor) VALUES (?,?,?,?,?)",
                  (time.time(), locker_id, kind, detail, actor))
