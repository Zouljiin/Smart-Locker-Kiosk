"""Web server: kiosk API (touchscreen), staff API (RFID / web admin), pages."""
import logging
import time

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, auth, config, db, flasher, netinfo, nfc, reports, system, updates
from .hardware import make_bus
from .service import LockerError, Service

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

db.init()
bus = make_bus()
svc = Service(bus)
flash = flasher.Flasher(bus)

app = FastAPI(title="Smart Lockers", version=__version__, docs_url=None, redoc_url=None)
STATIC = config.BASE_DIR / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.on_event("startup")
def _startup():
    bus.start()
    svc.start()
    reports.start()
    updates.start()
    if not config.DEV_SIM:      # real Pi: the card reader works in demo mode too
        nfc.reader.start()


@app.exception_handler(LockerError)
def _locker_error(_req, exc: LockerError):
    return JSONResponse({"error": exc.msg, "code": exc.code}, status_code=400)


# --------------------------------------------------------------- guards
LOCAL = {"127.0.0.1", "::1", "localhost"}


def kiosk_only(request: Request):
    """Customer actions only come from the touchscreen on the Pi itself, so
    nobody on the shop network can open lockers or guess PINs remotely."""
    if request.client and request.client.host in LOCAL:
        return
    if config.DEV_SIM:   # development on a PC: allow testing the kiosk from a browser
        return
    raise HTTPException(403, "Kiosk actions are only allowed on the kiosk")


def staff(request: Request):
    tok = request.headers.get("X-Staff-Token") or request.cookies.get("staff")
    name = svc.check_token(tok)
    if not name:
        raise HTTPException(401, "Please sign in")
    return name


# ----------------------------------------------------------------- pages
@app.get("/")
def root():
    return RedirectResponse("/kiosk")


@app.get("/kiosk")
def kiosk_page():
    return FileResponse(STATIC / "kiosk.html", headers={"Cache-Control": "no-cache, must-revalidate"})


@app.get("/admin")
def admin_page():
    return FileResponse(STATIC / "admin.html", headers={"Cache-Control": "no-cache, must-revalidate"})


@app.get("/sim")
def sim_page():
    if not config.SIMULATE:
        raise HTTPException(404)
    return FileResponse(STATIC / "sim.html", headers={"Cache-Control": "no-cache, must-revalidate"})


# ------------------------------------------------------------- kiosk API
class DropoffIn(BaseModel):
    size: str


class SwitchIn(BaseModel):
    size: str


class PinIn(BaseModel):
    pin: str


class CardIn(BaseModel):
    card: str


def _branding():
    s = db.all_settings()
    d = config.DEFAULT_SETTINGS
    logo = s.get("logo_file") or ""
    logo_url = f"/branding/logo?v={logo}" if logo and (config.BRANDING_DIR / logo).exists() else ""
    logo_l = s.get("logo_light_file") or ""
    logo_light_url = (f"/branding/logo?variant=light&v={logo_l}"
                      if logo_l and (config.BRANDING_DIR / logo_l).exists() else "")
    branded = s.get("branding_enabled", "1") == "1"
    return {"business_name": s.get("business_name", ""),
            # what the screens should show right now
            "branded": branded,
            "logo_url": logo_url if branded else "",
            "logo_light_url": logo_light_url if branded else "",
            "primary": (s.get("theme_primary") or d["theme_primary"]) if branded else d["theme_primary"],
            "secondary": (s.get("theme_secondary") or d["theme_secondary"]) if branded else "",
            "show_staff_hint": s.get("show_staff_hint", "1") == "1",
            "greeting": s.get("kiosk_greeting") or d["kiosk_greeting"],
            "subtitle": s.get("kiosk_subtitle", d["kiosk_subtitle"]),
            "rotation": int(s.get("screen_rotation") or 0),
            "show_pointer": s.get("show_pointer", "0") == "1",
            "screensaver_min": int(s.get("screensaver_min") or 0),
            "theme_mode": s.get("theme_mode", "dark"),
            "light_from": s.get("light_from", "07:00"),
            "light_until": s.get("light_until", "19:00"),
            # saved branding, for editing in the web console
            "saved_logo_url": logo_url,
            "saved_logo_light_url": logo_light_url,
            "saved_primary": s.get("theme_primary") or d["theme_primary"],
            "saved_secondary": s.get("theme_secondary") or d["theme_secondary"]}


# Read-only (no lockers can be opened from it), so the web console can show a live preview.
@app.get("/api/kiosk/info")
def kiosk_info():
    return {**_branding(),
            "sizes": config.SIZES,
            "available": svc.availability(),
            "pin_length": db.get_int("pin_length"),
            "simulate": config.SIMULATE, "demo": config.SIMULATE}


@app.post("/api/kiosk/dropoff", dependencies=[Depends(kiosk_only)])
def kiosk_dropoff(body: DropoffIn):
    return svc.start_dropoff(body.size)


@app.post("/api/kiosk/flow/{flow_id}/switch", dependencies=[Depends(kiosk_only)])
def kiosk_switch(flow_id: str, body: SwitchIn):
    return svc.switch_dropoff(flow_id, body.size)


@app.post("/api/kiosk/pickup", dependencies=[Depends(kiosk_only)])
def kiosk_pickup(body: PinIn):
    return svc.start_pickup(body.pin)


@app.get("/api/kiosk/flow/{flow_id}", dependencies=[Depends(kiosk_only)])
def kiosk_flow(flow_id: str):
    f = svc.flow(flow_id)
    if f.actor != "customer":
        raise HTTPException(404)
    return f.public()


@app.get("/api/kiosk/card", dependencies=[Depends(kiosk_only)])
def kiosk_card():
    """A card tapped on the PN532 reader, if any (the kiosk screen checks often)."""
    return {"card": nfc.reader.take()}


@app.post("/api/kiosk/rfid", dependencies=[Depends(kiosk_only)])
def kiosk_rfid(body: CardIn):
    person = svc.staff_by_card(body.card)
    if not person:
        raise HTTPException(403, "Card not recognized")
    db.log("staff_rfid", None, person["name"], person["name"])
    return {"token": svc.issue_token(person["name"], db.get_int("staff_session_s")),
            "name": person["name"]}


# ------------------------------------------------------------- staff auth
class LoginIn(BaseModel):
    name: str
    password: str


@app.post("/api/auth/login")
def login(body: LoginIn, response: Response):
    if not auth.has_password():
        raise HTTPException(400, "No admin password set yet. Run: smartlocker set-password")
    if not auth.check_password(body.password):
        time.sleep(1)
        db.log("login_failed", None, body.name, body.name or "?")
        raise HTTPException(401, "Wrong password")
    name = (body.name or "admin").strip()[:40]
    tok = svc.issue_token(name, 8 * 3600)
    response.set_cookie("staff", tok, httponly=True, samesite="strict", max_age=8 * 3600)
    db.log("login", None, "", name)
    return {"name": name}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    svc.revoke_token(request.headers.get("X-Staff-Token") or request.cookies.get("staff"))
    response.delete_cookie("staff")
    return {"ok": True}


@app.get("/api/staff/me")
def me(name: str = Depends(staff)):
    return {"name": name}


# -------------------------------------------------------------- staff API
class LoadIn(BaseModel):
    name: str = ""
    phone: str = ""
    ticket: str = ""


class StatusIn(BaseModel):
    status: str


class LockerPatch(BaseModel):
    size: str | None = None
    enabled: bool | None = None


@app.get("/api/staff/lockers")
def staff_lockers(_: str = Depends(staff)):
    return {"lockers": svc.lockers(include_private=True), "sizes": config.SIZES}


@app.post("/api/staff/lockers/{locker_id}/load")
def staff_load(locker_id: int, body: LoadIn, name: str = Depends(staff)):
    return svc.staff_load(locker_id, body.name, body.phone, body.ticket, name)


@app.post("/api/staff/lockers/{locker_id}/retrieve")
def staff_retrieve(locker_id: int, name: str = Depends(staff)):
    return svc.staff_retrieve(locker_id, name)


@app.post("/api/staff/lockers/{locker_id}/open")
def staff_open(locker_id: int, name: str = Depends(staff)):
    return svc.staff_open(locker_id, name)


@app.post("/api/staff/lockers/{locker_id}/pin")
def staff_new_pin(locker_id: int, name: str = Depends(staff)):
    return {"pin": svc.new_pin(locker_id, name)}


@app.post("/api/staff/lockers/{locker_id}/status")
def staff_status(locker_id: int, body: StatusIn, name: str = Depends(staff)):
    svc.set_status(locker_id, body.status, name)
    return {"ok": True}


@app.patch("/api/staff/lockers/{locker_id}")
def staff_patch(locker_id: int, body: LockerPatch, name: str = Depends(staff)):
    svc.update_locker(locker_id, body.size, body.enabled, name)
    return {"ok": True}


@app.delete("/api/staff/lockers/{locker_id}")
def staff_delete(locker_id: int, name: str = Depends(staff)):
    svc.unassign_module(locker_id, name)
    return {"ok": True}


def _uid(locker_id):
    with db.tx() as c:
        r = c.execute("SELECT uid FROM lockers WHERE id=?", (locker_id,)).fetchone()
    if not r or not r["uid"]:
        raise HTTPException(404, "No module assigned")
    return r["uid"]


@app.post("/api/staff/lockers/{locker_id}/identify")
def staff_identify(locker_id: int, _: str = Depends(staff)):
    return {"ok": bus.identify(_uid(locker_id))}


class CalibrateIn(BaseModel):
    grams: float


@app.post("/api/staff/lockers/{locker_id}/calibrate")
def staff_calibrate(locker_id: int, body: CalibrateIn, name: str = Depends(staff)):
    if not 50 <= body.grams <= 200000:
        raise HTTPException(400, "Enter the known weight in grams (at least 50 g)")
    db.log("calibrate", locker_id, f"{body.grams:g} g", name)
    return {"ok": bus.calibrate(_uid(locker_id), body.grams)}


@app.post("/api/staff/lockers/{locker_id}/flip_door")
def staff_flip_door(locker_id: int, name: str = Depends(staff)):
    db.log("flip_door", locker_id, "", name)
    return {"ok": bus.flip_door(_uid(locker_id))}


@app.post("/api/staff/lockers/{locker_id}/tare")
def staff_tare(locker_id: int, name: str = Depends(staff)):
    db.log("tare", locker_id, "", name)
    return {"ok": bus.tare(_uid(locker_id))}


@app.get("/api/staff/flow/{flow_id}")
def staff_flow(flow_id: str, _: str = Depends(staff)):
    return svc.flow_public(flow_id, staff=True)


@app.post("/api/staff/flow/{flow_id}/{action}")
def staff_flow_action(flow_id: str, action: str, name: str = Depends(staff)):
    svc.flow_action(flow_id, action, name)
    return svc.flow_public(flow_id, staff=True)


# ---- modules / firmware
class AdoptIn(BaseModel):
    uid: str
    locker_id: int
    size: str


class FlashIn(BaseModel):
    port: str


@app.get("/api/staff/modules")
def staff_modules(_: str = Depends(staff)):
    new, unknown = svc.unassigned_modules()
    mods, _u = bus.snapshot()
    with db.tx() as c:
        by_uid = {r["uid"]: r["id"] for r in c.execute("SELECT id, uid FROM lockers WHERE uid IS NOT NULL")}
    outdated = [{"uid": u, "port": m["port"], "fw": m["fw"], "compatible": m["compatible"],
                 "locker_id": by_uid.get(u)}
                for u, m in mods.items()
                if m["online"] and (flasher.is_outdated(m["fw"]) or not m["compatible"])]
    with db.tx() as c:
        used = [r["id"] for r in c.execute("SELECT id FROM lockers")]
    return {"new": new, "unknown": unknown, "outdated": outdated,
            "firmware": flasher.bundled(), "jobs": flash.status(),
            "next_locker_id": (max(used) + 1) if used else 1}


@app.post("/api/staff/modules/adopt")
def staff_adopt(body: AdoptIn, name: str = Depends(staff)):
    svc.adopt_module(body.uid, body.locker_id, body.size, name)
    return {"ok": True}


class UidIn(BaseModel):
    uid: str


@app.post("/api/staff/modules/identify")
def staff_identify_uid(body: UidIn, _: str = Depends(staff)):
    return {"ok": bus.identify(body.uid.upper())}


@app.post("/api/staff/modules/flash")
def staff_flash(body: FlashIn, name: str = Depends(staff)):
    try:
        flash.flash(body.port, name)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# ---- staff cards
class StaffIn(BaseModel):
    name: str
    card_id: str


@app.get("/api/staff/console-link")
def staff_console_link(_: str = Depends(staff)):
    """The web console's address on the network, with a QR code for phones."""
    d = netinfo.console_links()
    d["qr_svg"] = netinfo.qr_svg(d["url"])
    return d


@app.get("/api/staff/cardreader")
def staff_cardreader(_: str = Depends(staff)):
    if config.DEV_SIM:
        return {"state": "sim", "detail": "Simulator: no reader hardware", "firmware": None}
    return nfc.reader.status()


@app.get("/api/staff/staff")
def staff_list(_: str = Depends(staff)):
    with db.tx() as c:
        people = [dict(r) for r in c.execute(f"SELECT * FROM {db.S}.staff ORDER BY name")]
    last = svc.last_unknown_card
    return {"staff": people,
            "last_unknown_card": ({"card_id": last[0], "ts": last[1]}
                                  if last and time.time() - last[1] < 600 else None)}


@app.post("/api/staff/staff")
def staff_add(body: StaffIn, name: str = Depends(staff)):
    if not body.name.strip() or not body.card_id.strip():
        raise HTTPException(400, "Name and card are required")
    try:
        with db.tx() as c:
            c.execute(f"INSERT INTO {db.S}.staff(name, card_id) VALUES (?, ?)",
                      (body.name.strip(), body.card_id.strip()))
    except Exception:
        raise HTTPException(400, "That card is already registered")
    svc.last_unknown_card = None
    db.log("staff_added", None, body.name, name)
    return {"ok": True}


@app.delete("/api/staff/staff/{staff_id}")
def staff_remove(staff_id: int, name: str = Depends(staff)):
    with db.tx() as c:
        c.execute(f"DELETE FROM {db.S}.staff WHERE id=?", (staff_id,))
    db.log("staff_removed", None, str(staff_id), name)
    return {"ok": True}


# ---- history and settings
@app.get("/api/staff/events")
def staff_events(limit: int = 200, locker: int | None = None, _: str = Depends(staff)):
    q, args = "SELECT * FROM events", []
    if locker is not None:
        q += " WHERE locker_id=?"
        args.append(locker)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(min(limit, 2000))
    with db.tx() as c:
        return {"events": [dict(r) for r in c.execute(q, args)]}


# ---- drop-off / pickup activity log
@app.get("/api/staff/activity")
def staff_activity(days: int = 30, limit: int = 2000, scope: str = "lockers", _: str = Depends(staff)):
    since = time.time() - min(days, 3650) * 86400
    return {"activity": reports.activity(since, limit=min(limit, 5000),
                                         scope="all" if scope == "all" else "lockers")}


@app.get("/api/staff/activity.csv")
def staff_activity_csv(days: int = 90, scope: str = "lockers", _: str = Depends(staff)):
    since = time.time() - min(days, 3650) * 86400
    scope = "all" if scope == "all" else "lockers"
    rows = list(reversed(reports.activity(since, scope=scope)))
    fname = f"locker-{'activity' if scope == 'all' else 'log'}-{time.strftime('%Y-%m-%d')}.csv"
    return PlainTextResponse(reports.to_csv(rows), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{fname}"'})


@app.post("/api/staff/email/test")
def staff_email_test(name: str = Depends(staff)):
    try:
        reports.send_email("Locker system test email",
                           "This is a test from your locker system. Email is working.")
    except Exception as e:
        raise HTTPException(400, f"Email failed: {e}")
    db.log("email_test", None, "", name)
    return {"ok": True}


@app.post("/api/staff/email/last-month")
def staff_email_last_month(name: str = Depends(staff)):
    y, mth = reports._prev_month()
    try:
        reports.send_monthly(y, mth, actor=name)
    except Exception as e:
        raise HTTPException(400, f"Email failed: {e}")
    return {"ok": True}


# ---- software updates
class AutoCheckIn(BaseModel):
    enabled: bool


@app.get("/api/staff/updates")
def staff_updates(_: str = Depends(staff)):
    return updates.info(svc.lockers(include_private=True))


@app.post("/api/staff/updates/check")
def staff_updates_check(name: str = Depends(staff)):
    return updates.check(svc.lockers(include_private=True))


@app.post("/api/staff/updates/auto")
def staff_updates_auto(body: AutoCheckIn, name: str = Depends(staff)):
    db.set_setting("update_auto_check", "1" if body.enabled else "0")
    return updates.info(svc.lockers(include_private=True))


@app.post("/api/staff/updates/install")
def staff_updates_install(name: str = Depends(staff)):
    busy = any(f.active for f in svc.flows.values())
    try:
        updates.install(busy, svc.lockers(include_private=True))
    except Exception as e:
        raise HTTPException(400, str(e))
    db.log("update_install", None, updates.info()["latest"], name)
    return {"ok": True}


# ---- branding
LOGO_TYPES = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg"}
LOGO_MAX_BYTES = 2 * 1024 * 1024


def _logo_ext(data):
    for magic, ext in LOGO_TYPES.items():
        if data.startswith(magic):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


class LogoIn(BaseModel):
    data: str          # base64 image


def _logo_key(variant):
    return "logo_light_file" if variant == "light" else "logo_file"


@app.get("/branding/logo")
def branding_logo(variant: str = ""):
    name = db.get_setting(_logo_key(variant)) or ""
    path = config.BRANDING_DIR / name
    if not name or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=31536000, immutable",
                                       "X-Content-Type-Options": "nosniff"})


@app.post("/api/staff/branding/logo")
def staff_logo_upload(body: LogoIn, variant: str = "", name: str = Depends(staff)):
    import base64
    try:
        data = base64.b64decode(body.data.split(",", 1)[-1], validate=True)
    except Exception:
        raise HTTPException(400, "That file couldn't be read")
    if len(data) > LOGO_MAX_BYTES:
        raise HTTPException(400, "Logo files must be 2 MB or smaller")
    ext = _logo_ext(data)
    if not ext:
        raise HTTPException(400, "Please upload a PNG, JPG or WebP image")
    key = _logo_key(variant)
    config.BRANDING_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"{'logo-light' if variant == 'light' else 'logo'}-{int(time.time())}.{ext}"
    (config.BRANDING_DIR / fname).write_bytes(data)
    old = db.get_setting(key) or ""
    db.set_setting(key, fname)
    if old and old != fname:
        (config.BRANDING_DIR / old).unlink(missing_ok=True)
    db.log("logo_uploaded", None, fname, name)
    return _branding()


@app.delete("/api/staff/branding/logo")
def staff_logo_delete(variant: str = "", name: str = Depends(staff)):
    key = _logo_key(variant)
    old = db.get_setting(key) or ""
    db.set_setting(key, "")
    if old:
        (config.BRANDING_DIR / old).unlink(missing_ok=True)
    db.log("logo_removed", None, variant or "main", name)
    return _branding()


# ---- maintenance (kiosk staff mode only)
@app.post("/api/staff/system/{action}", dependencies=[Depends(kiosk_only)])
def staff_system(action: str, name: str = Depends(staff)):
    if action not in system.ACTIONS:
        raise HTTPException(400, "Unknown action")
    db.log("maintenance", None, action, name)
    try:
        ran = system.run(action)
    except Exception as e:
        raise HTTPException(500, f"Couldn't do that: {e}")
    return {"ok": True, "simulated": not ran}


@app.get("/api/staff/screen")
def staff_screen(_: str = Depends(staff)):
    """What the Pi detects right now (model, screen, touch), for the Settings page."""
    import os
    from . import screen
    d = screen.detect()
    d["summary"] = screen.summary_line(d)
    d["installed_as"] = os.environ.get("LOCKER_SCREEN", "")
    return d


@app.get("/api/staff/settings")
def staff_settings(_: str = Depends(staff)):
    s = {k: v for k, v in db.all_settings().items() if k in config.DEFAULT_SETTINGS}
    s["smtp_password"] = "********" if s.get("smtp_password") else ""
    s["last_report_month"] = db.get_setting("last_report_month") or ""
    return s


@app.post("/api/staff/settings")
def staff_settings_save(body: dict, name: str = Depends(staff)):
    for k, v in body.items():
        if k not in config.DEFAULT_SETTINGS:
            continue
        if k == "smtp_password" and v == "********":
            continue   # unchanged
        if k in ("logo_file", "logo_light_file"):
            continue   # only changed through the logo upload
        if k in config.COLOR_SETTINGS:
            import re
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)):
                raise HTTPException(400, f"{k} must be a color like #e53935")
        if k == "kiosk_greeting" and not (1 <= len(str(v).strip()) <= 60):
            raise HTTPException(400, "The greeting must be 1 to 60 characters")
        if k == "kiosk_subtitle" and len(str(v)) > 120:
            raise HTTPException(400, "The second line can be up to 120 characters")
        if k == "screen_rotation" and str(v) not in ("0", "90", "180", "270"):
            raise HTTPException(400, "Rotation must be 0, 90, 180 or 270")
        if k == "theme_mode" and v not in ("dark", "light", "auto"):
            raise HTTPException(400, "theme_mode must be dark, light or auto")
        if k in ("light_from", "light_until"):
            import re
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v)):
                raise HTTPException(400, f"{k} must be a time like 07:00")
        if k not in config.TEXT_SETTINGS:
            try:
                if int(v) < 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise HTTPException(400, f"{k} must be a whole number")
        db.set_setting(k, v)
    db.log("settings", None, ",".join(body.keys()), name)
    return {"ok": True}


# --------------------------------------------------------------- demo mode
class DemoIn(BaseModel):
    enabled: bool


@app.get("/api/staff/demo")
def staff_demo(_: str = Depends(staff)):
    return {"enabled": config.SIMULATE, "forced": config.DEV_SIM}


@app.post("/api/staff/demo")
def staff_demo_set(body: DemoIn, name: str = Depends(staff)):
    import os
    import threading
    if config.DEV_SIM:
        raise HTTPException(400, "Demo mode is forced on by LOCKER_SIM=1 in the settings file")
    if any(f.active for f in svc.flows.values()):
        raise HTTPException(400, "A locker is in use right now. Try again in a minute.")
    db.log("demo_mode", None, "on" if body.enabled else "off", name)
    if body.enabled:
        config.DEMO_FLAG.touch()
    else:
        config.DEMO_FLAG.unlink(missing_ok=True)
    # Restart into the other mode (systemd brings the app straight back up).
    threading.Timer(1.0, lambda: os._exit(0)).start()
    return {"ok": True, "restarting": True}


# --------------------------------------------------------------- simulator
class SimIn(BaseModel):
    door: str | None = None
    weight_g: float | None = None
    plugged: bool | None = None


@app.get("/api/sim")
def sim_state():
    if not config.SIMULATE:
        raise HTTPException(404)
    mods, _ = bus.snapshot()
    return {"modules": mods, "lockers": svc.lockers(include_private=True)}


@app.post("/api/sim/card")
def sim_card(body: CardIn):
    """Simulator: pretend a card was tapped on the PN532."""
    if not config.SIMULATE:
        raise HTTPException(404)
    nfc.reader.push(body.card.strip().upper())
    return {"ok": True}


@app.post("/api/sim/{uid}")
def sim_set(uid: str, body: SimIn):
    if not config.SIMULATE:
        raise HTTPException(404)
    bus.sim_set(uid, door=body.door, weight_g=body.weight_g, plugged=body.plugged)
    return {"ok": True}
