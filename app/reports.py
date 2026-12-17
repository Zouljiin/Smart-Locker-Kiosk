"""Monthly emailed log + log retention.

- On the 1st of each month the previous calendar month's drop-off/pickup
  log is emailed as a CSV attachment. If the Pi was off on the 1st, it is
  sent as soon as the app next runs that month.
- Log entries older than `log_retention_days` (default 90) are deleted.
Email settings live on the admin page (Settings → Email).
"""
import csv
import io
import logging
import smtplib
import ssl
import threading
import time
from datetime import date, datetime
from email.message import EmailMessage

from . import db

log = logging.getLogger("reports")

ACTIVITY = {
    "dropoff_done": "Drop-off",
    "dropoff_empty": "Drop-off: door closed, nothing detected",
    "dropoff_switch": "Drop-off: customer switched lockers",
    "release_not_empty": "Drop-off: switched-away locker not empty",
    "pickup_done": "Pickup",
    "pickup_not_empty": "Pickup: something left inside",
    "load_done": "Staff loaded repaired device",
    "retrieve_done": "Staff retrieved drop-off",
    "pin_lockout": "Keypad locked (too many wrong PINs)",
    "door_left_open": "Door left open",
    "open_failed": "Locker didn't open",
}
NORMAL = {"dropoff_done", "pickup_done", "load_done", "retrieve_done"}


# Plain-English names for every other event in the history.
OTHER_LABELS = {
    "dropoff_start": "Drop-off started (locker opened)",
    "pickup_start": "Pickup started (PIN accepted)",
    "pickup_reopened": "Pickup: reopened, something left inside",
    "load_start": "Staff started loading a device",
    "retrieve_start": "Staff opened a locker to retrieve",
    "open_start": "Staff opened a locker",
    "flow_reopen": "Locker reopened",
    "flow_cancel": "Loading cancelled",
    "flow_finish": "Door closed with something inside (kept as is)",
    "status_set": "Status changed by staff",
    "pin_reset": "New PIN created",
    "tare": "Scale zeroed",
    "calibrate": "Scale calibrated",
    "flip_door": "Door sensor flipped",
    "recovered": "Locker in use during a restart",
    "staff_rfid": "Staff signed in at the kiosk",
    "rfid_unknown": "Unknown card tapped at the kiosk",
    "login": "Signed in to the web console",
    "login_failed": "Failed web console sign-in",
    "staff_added": "Staff card added",
    "staff_removed": "Staff card removed",
    "settings": "Settings changed",
    "locker_updated": "Locker settings changed",
    "module_online": "Locker module connected",
    "module_offline": "Locker module disconnected",
    "module_adopted": "Locker module added",
    "module_removed": "Locker removed",
    "flash_start": "Firmware install started",
    "flash_done": "Firmware installed",
    "flash_failed": "Firmware install failed",
    "update_install": "Software update started",
    "maintenance": "Maintenance action",
    "demo_mode": "Demo mode switched",
    "logo_uploaded": "Logo uploaded",
    "logo_removed": "Logo removed",
    "report_emailed": "Monthly log emailed",
    "report_failed": "Monthly email failed",
    "email_test": "Test email sent",
}
# Shown highlighted: things a person may need to look at.
PROBLEMS = {"dropoff_empty", "release_not_empty", "pickup_not_empty", "pin_lockout", "door_left_open",
            "open_failed", "recovered", "login_failed", "flash_failed", "report_failed", "rfid_unknown",
            "pickup_reopened", "module_offline"}


def label(kind):
    return ACTIVITY.get(kind) or OTHER_LABELS.get(kind) or kind.replace("_", " ").capitalize()


def activity(since, until=None, limit=100000, scope="lockers"):
    """scope "lockers" = drop-offs, pickups and locker problems; "all" = every event."""
    until = until or time.time() + 1
    with db.tx() as c:
        if scope == "all":
            rows = c.execute("SELECT * FROM events WHERE ts>=? AND ts<? ORDER BY id DESC LIMIT ?",
                             (since, until, limit)).fetchall()
        else:
            marks = ",".join("?" * len(ACTIVITY))
            rows = c.execute(f"SELECT * FROM events WHERE kind IN ({marks}) AND ts>=? AND ts<? "
                             "ORDER BY id DESC LIMIT ?", (*ACTIVITY, since, until, limit)).fetchall()
    return [{"ts": r["ts"], "locker_id": r["locker_id"], "kind": r["kind"],
             "what": label(r["kind"]), "detail": r["detail"] or "", "by": r["actor"],
             "problem": r["kind"] in PROBLEMS}
            for r in rows]


def to_csv(rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Time", "Locker", "Event", "Details", "By"])
    for a in rows:
        d = datetime.fromtimestamp(a["ts"])
        w.writerow([d.strftime("%Y-%m-%d"), d.strftime("%I:%M %p"), a["locker_id"] or "",
                    a["what"], a["detail"], a["by"]])
    return buf.getvalue()


def _month_bounds(year, month):
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), (month % 12) + 1, 1)
    return start.timestamp(), end.timestamp()


def _prev_month(today=None):
    today = today or date.today()
    return (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)


# ------------------------------------------------------------------ email
def email_configured():
    s = db.all_settings()
    return bool(s.get("smtp_host") and s.get("report_to"))


def send_email(subject, body, attachment=None, filename=None):
    s = db.all_settings()
    if not (s.get("smtp_host") and s.get("report_to")):
        raise RuntimeError("Email isn't set up yet (Settings → Email)")
    to = [a.strip() for a in s["report_to"].replace(";", ",").split(",") if a.strip()]
    sender = s.get("smtp_from") or s.get("smtp_user") or "lockers@localhost"
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, ", ".join(to)
    msg.set_content(body)
    if attachment is not None:
        msg.add_attachment(attachment.encode("utf-8"), maintype="text", subtype="csv",
                           filename=filename)
    host, port = s["smtp_host"], int(s.get("smtp_port") or 587)
    security = s.get("smtp_security", "starttls")
    ctx = ssl.create_default_context()
    if security == "ssl":
        server = smtplib.SMTP_SSL(host, port, timeout=30, context=ctx)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        if security == "starttls":
            server.starttls(context=ctx)
    try:
        if s.get("smtp_user"):
            server.login(s["smtp_user"], s.get("smtp_password", ""))
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            pass


def send_monthly(year, month, actor="system"):
    start, end = _month_bounds(year, month)
    rows = activity(start, end)
    label = datetime(year, month, 1).strftime("%B %Y")
    count = lambda k: sum(1 for r in rows if r["kind"] == k)
    problems = [r for r in rows if r["kind"] not in NORMAL]
    business = db.get_setting("business_name") or "Smart Lockers"
    body = (f"{business} locker log for {label}\n\n"
            f"Drop-offs:              {count('dropoff_done')}\n"
            f"Pickups:                {count('pickup_done')}\n"
            f"Loaded by staff:        {count('load_done')}\n"
            f"Retrieved by staff:     {count('retrieve_done')}\n"
            f"Problems to review:     {len(problems)}\n\n"
            "The full log is attached as a spreadsheet (CSV).\n")
    if problems:
        body += "\nProblems:\n" + "".join(
            f"  {datetime.fromtimestamp(r['ts']):%b %d %I:%M %p}  locker {r['locker_id'] or '-'}  "
            f"{r['what']}  {r['detail']}\n" for r in reversed(problems[:50]))
    send_email(f"Locker log – {label}", body, to_csv(list(reversed(rows))),
               f"locker-log-{year}-{month:02d}.csv")
    db.set_setting("last_report_month", f"{year}-{month:02d}")
    db.log("report_emailed", None, label, actor)


def purge_old():
    days = db.get_int("log_retention_days")
    if days <= 0:
        return 0
    cutoff = time.time() - days * 86400
    with db.tx() as c:
        n = c.execute("DELETE FROM events WHERE ts < ?", (cutoff,)).rowcount
    if n:
        log.info("deleted %d log entries older than %d days", n, days)
    return n


def _loop():
    time.sleep(60)   # let the app settle after boot
    while True:
        try:
            purge_old()
            if db.get_setting("monthly_report_enabled") == "1" and email_configured():
                y, m = _prev_month()
                key = f"{y}-{m:02d}"
                last_try = float(db.get_setting("last_report_attempt") or 0)
                if db.get_setting("last_report_month") != key and time.time() - last_try > 3600:
                    db.set_setting("last_report_attempt", time.time())
                    try:
                        send_monthly(y, m)
                        log.info("emailed log for %s", key)
                    except Exception as e:   # retried hourly
                        log.warning("monthly email failed: %s", e)
                        db.log("report_failed", None, str(e)[:200], "system")
        except Exception:
            log.exception("report loop failed")
        time.sleep(900)


def start():
    # Starting fresh: don't email a month that ended before reporting was set up.
    if not db.get_setting("last_report_month"):
        y, m = _prev_month()
        db.set_setting("last_report_month", f"{y}-{m:02d}")
    threading.Thread(target=_loop, daemon=True, name="reports").start()
