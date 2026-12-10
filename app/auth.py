"""Admin password for the web admin page (staff at the kiosk use RFID)."""
import hashlib
import hmac
import secrets

from . import db


def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def set_password(password):
    salt = secrets.token_bytes(16)
    db.set_setting("admin_pw_hash", salt.hex() + "$" + _hash(password, salt))


def has_password():
    return bool(db.get_setting("admin_pw_hash"))


def check_password(password):
    stored = db.get_setting("admin_pw_hash")
    if not stored or "$" not in stored:
        return False
    salt_hex, digest = stored.split("$", 1)
    return hmac.compare_digest(_hash(password, bytes.fromhex(salt_hex)), digest)
