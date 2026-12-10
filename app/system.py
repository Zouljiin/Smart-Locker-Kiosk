"""Maintenance actions for staff at the kiosk: exit/restart the kiosk
screen, reboot, shut down.

The app runs as the unprivileged 'locker' user. The installer adds a
polkit rule (/etc/polkit-1/rules.d/50-smartlocker.rules) that lets that
user perform exactly these actions and nothing else.
"""
import logging
import subprocess
from pathlib import Path

from . import config

log = logging.getLogger("system")

ACTIONS = {
    "exit_kiosk": "Close the kiosk screen until the next reboot",
    "restart_kiosk": "Restart the kiosk screen",
    "reboot": "Restart the Pi",
    "shutdown": "Shut down the Pi",
}


def _kiosk_unit():
    if Path("/etc/systemd/system/smartlocker-cage.service").exists():
        return "smartlocker-cage.service"
    return "snap.wpe-webkit-mir-kiosk.daemon.service"   # Ubuntu Frame setup


def _commands(action):
    unit = _kiosk_unit()
    if action == "exit_kiosk":
        if unit == "smartlocker-cage.service":
            # starting the text console on tty1 stops the kiosk (they conflict),
            # so a keyboard user gets a login prompt on the screen
            return [["systemctl", "start", "getty@tty1.service"]]
        return [["systemctl", "stop", unit]]
    if action == "restart_kiosk":
        return [["systemctl", "restart", unit]]
    if action == "reboot":
        return [["systemctl", "reboot"]]
    if action == "shutdown":
        return [["systemctl", "poweroff"]]
    raise ValueError(action)


def run(action):
    """Start the action ~1.5 s from now so the touchscreen can show a
    message first. Returns immediately."""
    if action not in ACTIONS:
        raise ValueError("Unknown action")
    if config.SIMULATE:
        log.info("simulator: would run %s", action)
        return False
    script = "sleep 1.5; " + "; ".join(" ".join(c) for c in _commands(action))
    subprocess.Popen(["/bin/sh", "-c", script], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True
