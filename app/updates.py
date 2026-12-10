"""Software updates from GitHub Releases.

- Checks the repo's latest release once a day (and when staff click
  "Check for updates" on the admin page).
- Installing is always a staff decision: the app starts the root-owned
  `smartlocker-update` service, which downloads the release from GitHub,
  verifies its SHA-256 checksum, installs it, and rolls back automatically
  if the new version doesn't come up. The app can't choose what gets
  downloaded; the updater only ever installs the latest release of the
  configured repo.
- Before installing, staff see whether the release carries locker
  firmware changes and whether any are breaking (lockers taken out of
  service until updated), from the release's release.json.
- Updates replace the kiosk software only. Locker modules are never
  flashed by an update; staff update each one from the Modules page.
"""
import json
import logging
import subprocess
import threading
import time
import urllib.request

from . import __version__, config, db

log = logging.getLogger("updates")

CHECK_EVERY_S = 24 * 3600
STATUS_FILE = config.DATA_DIR / "update-status.json"


def _vt(v):
    v = str(v).lstrip("vV").split("-")[0]
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return (0,)


def _meta():
    try:
        return json.loads(db.get_setting("update_meta") or "{}")
    except ValueError:
        return {}


def firmware_impact(lockers):
    """What the available update means for the locker modules.
    `lockers` = Service.lockers(include_private=True)."""
    meta = _meta()
    fw = meta.get("firmware") or None
    min_proto = int(meta.get("min_module_protocol") or 1)
    from . import flasher
    bundled = (flasher.bundled() or {}).get("version", "")
    behind, breaking = [], []
    for l in lockers or []:
        if not l.get("uid"):
            continue
        cur = l.get("fw") or ""
        if fw and cur and cur != "sim" and _vt(cur) < _vt(fw.get("version", "0")):
            behind.append(l["id"])
        proto = l.get("proto")
        if proto is not None and int(proto) < min_proto:
            breaking.append(l["id"])
            if l["id"] not in behind:
                behind.append(l["id"])
    return {
        "included": bool(fw) and fw.get("version") != bundled,
        "version": (fw or {}).get("version", ""),
        "notes": (fw or {}).get("notes", ""),
        "min_protocol": min_proto,
        "lockers_behind": behind,
        "breaking": bool(breaking),
        "breaking_lockers": breaking,
    }


def info(lockers=None):
    s = db.all_settings()
    latest = s.get("update_latest", "")
    status = {}
    try:
        status = json.loads(STATUS_FILE.read_text())
    except (OSError, ValueError):
        pass
    return {
        "current": __version__,
        "repo": config.UPDATE_REPO,
        "latest": latest,
        "available": bool(latest) and _vt(latest) > _vt(__version__),
        "notes": s.get("update_notes", ""),
        "url": s.get("update_url", ""),
        "checked_at": float(s.get("update_checked_at") or 0),
        "error": s.get("update_error", ""),
        "install": status,           # {"state": "running|done|failed|rolled_back", ...}
        "auto_check": s.get("update_auto_check", "1") == "1",
        "firmware": firmware_impact(lockers) if (latest and _vt(latest) > _vt(__version__)) else None,
    }


def check(lockers=None):
    """Ask GitHub for the latest release. Returns info()."""
    if not config.UPDATE_REPO:
        db.set_setting("update_error", "No update source configured")
        return info(lockers)
    url = f"https://api.github.com/repos/{config.UPDATE_REPO}/releases/latest"
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"smartlocker/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            rel = json.loads(r.read())
        db.set_setting("update_latest", rel.get("tag_name", "").lstrip("vV"))
        # release.json (built by the release workflow) says what firmware the
        # release carries and the oldest locker protocol it works with
        meta = {}
        asset = next((a for a in rel.get("assets", []) if a.get("name") == "release.json"), None)
        if asset:
            areq = urllib.request.Request(asset["browser_download_url"],
                                          headers={"User-Agent": f"smartlocker/{__version__}"})
            with urllib.request.urlopen(areq, timeout=20) as r:
                meta = json.loads(r.read())
        db.set_setting("update_meta", json.dumps(meta))
        db.set_setting("update_notes", (rel.get("body") or "")[:4000])
        db.set_setting("update_url", rel.get("html_url", ""))
        db.set_setting("update_error", "")
    except urllib.error.HTTPError as e:
        msg = "No releases published yet" if e.code == 404 else f"GitHub said {e.code}"
        db.set_setting("update_error", msg)
    except Exception as e:
        db.set_setting("update_error", f"Couldn't reach GitHub ({e.__class__.__name__})")
    db.set_setting("update_checked_at", time.time())
    return info(lockers)


def install(busy, lockers=None):
    """Start the updater service. `busy` = a locker door is in use."""
    i = info(lockers)
    if not i["available"]:
        raise RuntimeError("You're already on the latest version")
    if busy:
        raise RuntimeError("A locker is in use right now. Try again in a minute.")
    if i["install"].get("state") == "running":
        raise RuntimeError("An update is already being installed")
    if config.DEV_SIM:
        raise RuntimeError("Updates can't be installed in development mode (LOCKER_SIM=1)")
    STATUS_FILE.write_text(json.dumps({"state": "starting", "to": i["latest"], "ts": time.time()}))
    subprocess.run(["systemctl", "start", "--no-block", "smartlocker-update.service"],
                   check=True, timeout=20)


def _loop():
    time.sleep(120)
    while True:
        try:
            if db.get_setting("update_auto_check") != "0":
                last = float(db.get_setting("update_checked_at") or 0)
                if time.time() - last > CHECK_EVERY_S:
                    i = check()
                    if i["available"]:
                        log.info("update available: %s -> %s", i["current"], i["latest"])
        except Exception:
            log.exception("update check failed")
        time.sleep(1800)


def start():
    threading.Thread(target=_loop, daemon=True, name="updates").start()
