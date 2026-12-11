"""Runtime configuration. Override any value with an environment variable
(set them in /etc/smartlocker.env on the Pi)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env(name, default):
    return os.environ.get(name, default)


DATA_DIR = Path(_env("LOCKER_DATA_DIR", BASE_DIR / "data"))
FIRMWARE_DIR = Path(_env("LOCKER_FIRMWARE_DIR", BASE_DIR / "firmware"))

# Demo mode: 5 virtual lockers instead of real USB modules, with separate data
# (locker-demo.db) so it never mixes with real lockers. Staff turn it on/off on
# the admin page, which creates/removes the DEMO_FLAG file and restarts the app.
# LOCKER_SIM=1 forces it on for development on a PC (and relaxes kiosk-only checks).
DEMO_FLAG = DATA_DIR / "demo-mode"
DEV_SIM = _env("LOCKER_SIM", "0") == "1"
# Staff card reader chosen in the installer: i2c, serial, usb, none (unset: look for a PN532 on both)
CARD_READER = _env("LOCKER_CARD_READER", "auto").strip().lower()
SIMULATE = DEV_SIM or DEMO_FLAG.exists()
DB_PATH = DATA_DIR / ("locker-demo.db" if SIMULATE and not DEV_SIM else "locker.db")
REAL_DB_PATH = DATA_DIR / "locker.db"

HOST = _env("LOCKER_HOST", "0.0.0.0")
PORT = int(_env("LOCKER_PORT", "8000"))

# GitHub "owner/repo" that software updates come from (blank = updates off).
UPDATE_REPO = _env("LOCKER_UPDATE_REPO", "Zouljiin/Smart-Locker-Kiosk")

# Locker sizes, smallest to largest. The kiosk offers the next size up
# when every locker of the requested size is taken.
SIZES = ["laptop", "desktop", "oversized"]
SIZE_LABELS = {"laptop": "Laptop", "desktop": "Desktop", "oversized": "Oversized"}

# USB vendor:product IDs treated as locker modules. Anything else on the
# USB bus (keyboards, RFID readers, flash drives) is ignored.
MODULE_USB_IDS = {
    (0x10C4, 0xEA60),  # Silicon Labs CP210x (D1 mini ESP32 and many others)
    (0x1A86, 0x7523),  # WCH CH340
    (0x1A86, 0x55D4),  # WCH CH9102
    (0x303A, 0x1001),  # Espressif native USB (ESP32-S3/C3)
    (0x303A, 0x0002),  # Espressif ESP32-S2 native USB
}
SERIAL_BAUD = 115200

# Locker firmware compatibility. Every locker module reports the protocol
# version it speaks ("proto" in its hello message; see PROTOCOL.md).
# MODULE_PROTOCOL_MIN is the oldest protocol this kiosk can work with.
# Raise it only for a BREAKING change: lockers below it are taken out of
# service until staff update their firmware.
MODULE_PROTOCOL_MIN = 1

# Defaults for values staff can change on the admin Settings page.
DEFAULT_SETTINGS = {
    "occupied_threshold_g": "80",     # weight above this = something is inside
    "unlock_pulse_ms": "600",         # how long the latch coil is energized
    "pin_length": "6",
    "pin_max_attempts": "5",          # wrong PINs before the keypad locks out
    "pin_lockout_s": "60",
    "door_open_timeout_s": "180",     # drop-off abandoned if door never closes
    "staff_session_s": "120",         # kiosk staff mode idle timeout
    "business_name": "Smart Lockers",  # change on the admin Settings page
    "log_retention_days": "90",       # older log entries are deleted
    "demo_autoplay": "1",             # demo mode: virtual customer loads/empties lockers by itself
    # branding
    "show_staff_hint": "1",           # "Staff: tap your card" line on the kiosk start screen
    "kiosk_greeting": "Hello",        # big line on the kiosk start screen
    "kiosk_subtitle": "What would you like to do today?",
    "theme_primary": "#e53935",       # main buttons and highlights
    "theme_secondary": "#212935",     # second button (Drop-off) and accents
    "logo_file": "",                  # uploaded logo in DATA_DIR/branding (replaces the business name)
    "logo_light_file": "",            # optional logo for the light theme (e.g. dark text)
    "screen_rotation": "0",           # 0 / 90 / 180 / 270: how the screen is mounted
    "show_pointer": "0",              # 1 = show a mouse pointer (setups with a mouse instead of touch)
    "screensaver_min": "0",           # blank the kiosk after this many idle minutes (0 = never)
    "branding_enabled": "1",          # 1 = use logo and colors above; 0 = default look (saved branding kept)
    "theme_mode": "dark",             # dark | light | auto (by time of day)
    "light_from": "07:00",            # auto mode: light theme between these times
    "light_until": "19:00",
    # monthly emailed log (Settings → Email on the admin page)
    "monthly_report_enabled": "0",
    "report_to": "",
    "smtp_host": "",
    "smtp_port": "587",
    "smtp_security": "starttls",      # starttls | ssl | none
    "smtp_user": "",
    "smtp_password": "",
    "smtp_from": "",
}
TEXT_SETTINGS = {"business_name", "report_to", "smtp_host", "smtp_security", "smtp_user",
                 "smtp_password", "smtp_from", "theme_primary", "theme_secondary", "logo_file",
                 "theme_mode", "light_from", "light_until", "logo_light_file",
                 "kiosk_greeting", "kiosk_subtitle"}
COLOR_SETTINGS = {"theme_primary", "theme_secondary"}
BRANDING_DIR = DATA_DIR / "branding"
