"""Locker business logic: drop-off, pickup, staff load/retrieve.

Stored locker status (lockers.status):
    available    empty, ready for a customer drop-off or staff load
    busy         a door flow is in progress (see `Flow`)
    dropped_off  customer left a device; staff need to retrieve it
    ready        repaired device inside; opens with the customer's PIN
    attention    something didn't add up (e.g. item detected in an
                 "available" locker, or the app restarted mid-flow)
A locker whose module isn't connected is reported as "offline" on top
of its stored status; offline lockers are never offered to customers.
"""
import hashlib
import hmac
import logging
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field

from . import config, db

log = logging.getLogger("service")

OPEN_WAIT_S = 8        # time for the door to pop after an unlock pulse
SETTLE_S = 2.0         # let the scale settle after the door closes
FLOW_KEEP_S = 300      # finished flows are kept this long for the UI to read
REOPEN_WINDOW_S = 60   # pickup: auto-reopen only if the door was shut this soon after opening
KIND_LABEL = {"dropoff": "a drop-off", "pickup": "a pickup", "load": "staff loading",
              "retrieve": "staff retrieval", "open": "a staff opening", "release": "a locker switch"}
DEMO_WEIGHT_G = {"laptop": 2200, "desktop": 9000, "oversized": 15000}


class LockerError(Exception):
    def __init__(self, msg, code="error"):
        super().__init__(msg)
        self.msg, self.code = msg, code


@dataclass
class Flow:
    """One door-open cycle the UI follows by polling."""
    id: str
    kind: str              # dropoff | release | pickup | load | retrieve | open
    locker_id: int
    actor: str
    stage: str = "opening"  # opening | open | settling | empty | not_empty | done | cancelled | failed | timeout
    message: str = ""
    started: float = field(default_factory=time.time)
    unlocked_at: float = 0.0
    door_opened_at: float = 0.0
    door_closed_at: float = 0.0
    retries: int = 0
    result: dict = field(default_factory=dict)
    pending_pin: str = ""   # for staff load: shown once when finished
    finished_at: float = 0.0

    @property
    def active(self):
        return self.stage in ("opening", "open", "settling", "empty", "not_empty")

    def public(self):
        return {"id": self.id, "kind": self.kind, "locker_id": self.locker_id,
                "stage": self.stage, "message": self.message, "result": self.result,
                "active": self.active}


class Service:
    def __init__(self, bus):
        self.bus = bus
        self.flows: dict[str, Flow] = {}
        self.tokens: dict[str, dict] = {}          # staff session tokens
        self.lock = threading.RLock()
        self.pin_failures = 0
        self.pin_lockout_until = 0.0
        self.last_unknown_card = None             # (card_id, ts) for enrolling
        self.door_opened_ts: dict[str, float] = {}  # uid -> last time door went open
        self.secret = self._load_secret()
        bus.listeners.append(self._on_hw_event)

    # ------------------------------------------------------------------ setup
    def _load_secret(self):
        path = config.DATA_DIR / "secret.key"
        if not path.exists():
            path.write_bytes(secrets.token_bytes(32))
            path.chmod(0o600)
        return path.read_bytes()

    def start(self):
        # Anything left "busy" by a crash/power cut needs a human to look.
        with db.tx() as c:
            rows = c.execute("SELECT id FROM lockers WHERE status='busy'").fetchall()
            for r in rows:
                c.execute("UPDATE lockers SET status='attention', note=?, updated_at=? WHERE id=?",
                          ("The system restarted while this locker was in use", time.time(), r["id"]))
        for r in rows:
            db.log("recovered", r["id"], "App restarted during a door flow; check this locker")
        if config.SIMULATE:
            self._seed_sim_lockers()
        threading.Thread(target=self._tick_loop, daemon=True, name="flows").start()

    def _seed_sim_lockers(self):
        sizes = ["laptop", "laptop", "laptop", "desktop", "oversized"]
        with db.tx() as c:
            if c.execute("SELECT COUNT(*) n FROM lockers").fetchone()["n"]:
                return
            for i, s in enumerate(sizes, 1):
                c.execute("INSERT INTO lockers(id, uid, size, status, updated_at) VALUES (?,?,?,?,?)",
                          (i, f"SIM{i:04d}", s, "available", time.time()))

    # ------------------------------------------------------------- read state
    def lockers(self, include_private=False):
        mods, _ = self.bus.snapshot()
        with db.tx() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM lockers ORDER BY id")]
        out = []
        threshold = db.get_int("occupied_threshold_g")
        for r in rows:
            m = mods.get(r["uid"] or "")
            item = {
                "id": r["id"], "size": r["size"], "status": r["status"],
                "enabled": bool(r["enabled"]),
                "online": bool(m and m["online"]),
                "door": m["door"] if m else "unknown",
                "occupied": bool(m and m["weight_g"] > threshold),
                # online but running firmware too old for this kiosk
                "needs_firmware": bool(m and m["online"] and not m["compatible"]),
            }
            if include_private:
                item.update({
                    "uid": r["uid"], "weight_g": m["weight_g"] if m else None,
                    "fw": m["fw"] if m else r["module_fw"],
                    "proto": m["proto"] if m else r["module_proto"],
                    "customer_name": r["customer_name"], "customer_phone": r["customer_phone"],
                    "ticket": r["ticket"], "ref": r["ref"], "has_pin": bool(r["pin_hash"]),
                    "note": r["note"],
                    "pin": self._open_pin(r["pin_enc"], r["id"]) if r["status"] == "ready" else None,
                    "updated_at": r["updated_at"],
                    "flow": next((f.public() for f in self.flows.values()
                                  if f.locker_id == r["id"] and f.active), None),
                })
            out.append(item)
        return out

    def availability(self):
        """Counts of free lockers per size, for the kiosk size picker."""
        counts = {s: 0 for s in config.SIZES}
        for l in self.lockers():
            if self._is_free(l):
                counts[l["size"]] = counts.get(l["size"], 0) + 1
        return counts

    @staticmethod
    def _is_free(l):
        return (l["status"] == "available" and l["online"] and l["enabled"]
                and not l["needs_firmware"] and l["door"] == "closed" and not l["occupied"])

    def _locker_row(self, c, locker_id):
        r = c.execute("SELECT * FROM lockers WHERE id=?", (locker_id,)).fetchone()
        if not r:
            raise LockerError("No such locker", "not_found")
        return r

    # -------------------------------------------------------- customer flows
    def start_dropoff(self, size, exclude=()):
        if size not in config.SIZES:
            raise LockerError("Unknown locker size", "invalid")
        with self.lock:
            free = [l for l in self.lockers()
                    if l["size"] == size and self._is_free(l) and l["id"] not in exclude]
            if not free:
                raise LockerError("No lockers of that size are free", "none_free")
            locker_id = free[0]["id"]
            ref = self._new_ref()
            with db.tx() as c:
                c.execute("UPDATE lockers SET status='busy', customer_name=NULL, customer_phone=NULL, "
                          "ref=?, ticket=NULL, pin_hash=NULL, pin_enc=NULL, updated_at=? WHERE id=?",
                          (ref, time.time(), locker_id))
            flow = self._new_flow("dropoff", locker_id, "customer")
            flow.result = {"ref": ref, "size": size}
            self._unlock(flow)
        db.log("dropoff_start", locker_id, f"{size} ref {ref}", "customer")
        return flow.public()

    def switch_dropoff(self, flow_id, size):
        """Customer's device didn't fit: open another locker. The first one
        is released once its door is shut (and flagged if not empty)."""
        with self.lock:
            old = self.flow(flow_id)
            if old.kind != "dropoff" or old.stage in ("failed", "cancelled"):
                raise LockerError("That locker can't be switched", "invalid")
            new = self.start_dropoff(size, exclude=(old.locker_id,))
            old.kind = "release"
            if old.stage == "done":
                # already closed with something inside: leave it for staff
                self._finish(old, "done", "attention", "Customer switched lockers after closing.")
        db.log("dropoff_switch", old.locker_id, f"to locker {new['locker_id']}", "customer")
        return new

    def start_pickup(self, pin):
        pin = "".join(ch for ch in (pin or "") if ch.isdigit())
        with self.lock:
            now = time.time()
            if now < self.pin_lockout_until:
                wait = int(self.pin_lockout_until - now) + 1
                raise LockerError(f"Too many attempts. Try again in {wait} seconds.", "locked_out")
            match = None
            with db.tx() as c:
                for r in c.execute("SELECT id, pin_hash FROM lockers WHERE status='ready' "
                                   "AND pin_hash IS NOT NULL"):
                    if hmac.compare_digest(r["pin_hash"], self._hash_pin(pin)):
                        match = r["id"]
                        break
            if match is None:
                self.pin_failures += 1
                if self.pin_failures >= db.get_int("pin_max_attempts"):
                    self.pin_failures = 0
                    self.pin_lockout_until = now + db.get_int("pin_lockout_s")
                    db.log("pin_lockout", None, "Keypad locked after repeated wrong PINs", "customer")
                raise LockerError("That PIN didn't match. Please check it and try again.", "bad_pin")
            self.pin_failures = 0
            locker = next(l for l in self.lockers() if l["id"] == match)
            if not locker["online"] or locker["needs_firmware"]:
                raise LockerError("That locker is temporarily unavailable. Please see staff.", "offline")
            with db.tx() as c:
                c.execute("UPDATE lockers SET status='busy', updated_at=? WHERE id=?", (now, match))
            flow = self._new_flow("pickup", match, "customer")
            self._unlock(flow)
        db.log("pickup_start", match, "", "customer")
        return flow.public()

    # ----------------------------------------------------------- staff flows
    def staff_load(self, locker_id, name, phone, ticket, actor):
        """Put a finished repair into an empty locker; returns a flow whose
        result will contain the customer's PIN once the door is shut."""
        with self.lock:
            l = next((x for x in self.lockers() if x["id"] == locker_id), None)
            if not l:
                raise LockerError("No such locker", "not_found")
            if not self._is_free(l):
                raise LockerError("That locker isn't empty and available", "not_free")
            pin = self._new_pin()
            with db.tx() as c:
                c.execute("UPDATE lockers SET status='busy', customer_name=?, customer_phone=?, "
                          "ticket=?, ref=NULL, pin_hash=?, pin_enc=?, pin_set_at=?, updated_at=? WHERE id=?",
                          ((name or "").strip(), "".join(ch for ch in (phone or "") if ch.isdigit()),
                           (ticket or "").strip(), self._hash_pin(pin), self._seal_pin(pin, locker_id),
                           time.time(), time.time(), locker_id))
            flow = self._new_flow("load", locker_id, actor)
            flow.pending_pin = pin
            self._unlock(flow)
        db.log("load_start", locker_id, f"{name} ticket {ticket}", actor)
        return flow.public()

    def staff_retrieve(self, locker_id, actor):
        """Open a locker to take a customer's dropped-off device."""
        return self._staff_open(locker_id, actor, "retrieve")

    def staff_open(self, locker_id, actor):
        """Open any locker (maintenance, checking, fixing a problem)."""
        return self._staff_open(locker_id, actor, "open")

    def _staff_open(self, locker_id, actor, kind):
        with self.lock:
            with db.tx() as c:
                r = self._locker_row(c, locker_id)
            if any(f.locker_id == locker_id and f.active for f in self.flows.values()):
                raise LockerError("That locker is already in use", "busy")
            m = self.bus.get(r["uid"] or "")
            if not (m and m.online):
                raise LockerError("That locker's module is offline", "offline")
            if m.proto < config.MODULE_PROTOCOL_MIN:
                raise LockerError("That locker needs a firmware update first (Modules page)", "firmware")
            flow = self._new_flow(kind, locker_id, actor)
            flow.result = {"prev_status": r["status"]}
            with db.tx() as c:
                c.execute("UPDATE lockers SET status='busy', updated_at=? WHERE id=?",
                          (time.time(), locker_id))
            self._unlock(flow)
        db.log(f"{kind}_start", locker_id, "", actor)
        return flow.public()

    def new_pin(self, locker_id, actor):
        with self.lock, db.tx() as c:
            r = self._locker_row(c, locker_id)
            if r["status"] != "ready":
                raise LockerError("Only lockers ready for pickup have PINs", "invalid")
            pin = self._new_pin()
            c.execute("UPDATE lockers SET pin_hash=?, pin_enc=?, pin_set_at=?, updated_at=? WHERE id=?",
                      (self._hash_pin(pin), self._seal_pin(pin, locker_id), time.time(), time.time(),
                       locker_id))
        db.log("pin_reset", locker_id, "", actor)
        return pin

    def set_status(self, locker_id, status, actor):
        """Manual override, e.g. clearing 'attention' after checking a locker."""
        if status not in ("available", "dropped_off", "ready", "attention"):
            raise LockerError("Invalid status", "invalid")
        with self.lock, db.tx() as c:
            self._locker_row(c, locker_id)
            if status == "available":
                c.execute("UPDATE lockers SET status='available', note=NULL, customer_name=NULL, "
                          "customer_phone=NULL, ticket=NULL, ref=NULL, pin_hash=NULL, pin_enc=NULL, "
                          "updated_at=? WHERE id=?", (time.time(), locker_id))
            else:
                note = f"Marked by {actor}" if status == "attention" else None
                c.execute("UPDATE lockers SET status=?, note=?, updated_at=? WHERE id=?",
                          (status, note, time.time(), locker_id))
        db.log("status_set", locker_id, status, actor)

    # ------------------------------------------------------- flow actions
    def flow(self, flow_id):
        f = self.flows.get(flow_id)
        if not f:
            raise LockerError("That session has expired", "not_found")
        return f

    def flow_public(self, flow_id, staff=False):
        f = self.flow(flow_id)
        out = f.public()
        if staff and f.kind == "load" and f.stage == "done":
            out["result"] = dict(out["result"], pin=f.pending_pin)
        return out

    def flow_action(self, flow_id, action, actor):
        with self.lock:
            f = self.flow(flow_id)
            if action == "reopen" and f.stage in ("empty", "not_empty"):
                f.stage, f.message, f.retries = "opening", "", 0
                f.door_opened_at = f.door_closed_at = 0
                self._unlock(f)
            elif action == "cancel" and f.kind == "load" and f.stage == "empty":
                self._finish(f, "cancelled", "available", "Cancelled; locker released.",
                             clear=True)
            elif action == "finish" and f.stage == "not_empty":
                # Something is still inside; leave the locker in its prior state.
                back = {"retrieve": "dropped_off"}.get(f.kind, "attention")
                self._finish(f, "done", back, "Closed with an item still inside.",
                             note="Door closed with something still inside")
            else:
                raise LockerError("That action isn't available right now", "invalid")
        db.log(f"flow_{action}", f.locker_id, f.kind, actor)
        return f.public()

    # ------------------------------------------------------------ internals
    def _new_flow(self, kind, locker_id, actor):
        f = Flow(id=uuid.uuid4().hex, kind=kind, locker_id=locker_id, actor=actor)
        self.flows[f.id] = f
        return f

    def _uid_for(self, locker_id):
        with db.tx() as c:
            return self._locker_row(c, locker_id)["uid"]

    def _unlock(self, f):
        f.unlocked_at = time.time()
        ok = self.bus.unlock(self._uid_for(f.locker_id), db.get_int("unlock_pulse_ms"))
        if config.SIMULATE and db.get_setting("demo_autoplay") == "1" and f.kind != "open":
            threading.Timer(3.0, self._demo_customer, args=(f.id,)).start()
        if not ok:
            log.warning("unlock command failed for locker %s", f.locker_id)

    def _demo_customer(self, flow_id):
        """Demo mode: act like the person at the locker. Put a device in (drop-off,
        staff load) or take it out (pickup, retrieval), then shut the door."""
        f = self.flows.get(flow_id)
        if not f or f.stage not in ("opening", "open"):
            return
        with db.tx() as c:
            r = self._locker_row(c, f.locker_id)
        uid = r["uid"]
        if f.kind in ("dropoff", "load"):
            self.bus.sim_set(uid, weight_g=DEMO_WEIGHT_G.get(r["size"], 2000))
        elif f.kind in ("pickup", "retrieve", "release"):
            self.bus.sim_set(uid, weight_g=0)
        threading.Timer(2.0, lambda: self.bus.sim_set(uid, door="closed")).start()

    def _tick_loop(self):
        while True:
            try:
                self._tick()
            except Exception:
                log.exception("tick failed")
            time.sleep(0.25)

    def _tick(self):
        if not self.flows:
            return          # nothing in progress: don't touch the database
        now = time.time()
        threshold = db.get_int("occupied_threshold_g")
        with self.lock:
            for f in list(self.flows.values()):
                if not f.active:
                    if now - f.finished_at > FLOW_KEEP_S:
                        self.flows.pop(f.id, None)
                    continue
                m = self.bus.get(self._uid_for(f.locker_id) or "")
                door = m.door if (m and m.online) else "unknown"
                weight = m.weight_g if m else 0.0

                if f.stage == "opening":
                    uid = self._uid_for(f.locker_id) or ""
                    if door == "open" or self.door_opened_ts.get(uid, 0) >= f.unlocked_at:
                        f.stage, f.door_opened_at = "open", now
                    elif now - f.unlocked_at > OPEN_WAIT_S:
                        if f.retries < 1:
                            f.retries += 1
                            self._unlock(f)
                        else:
                            back = self._prior_status(f)
                            self._finish(f, "failed", back,
                                         "The locker didn't open. Please see staff.")
                            db.log("open_failed", f.locker_id, f.kind, f.actor)
                elif f.stage == "open":
                    if door == "closed":
                        f.stage, f.door_closed_at = "settling", now
                    elif now - f.door_opened_at > db.get_int("door_open_timeout_s"):
                        self._finish(f, "timeout", "attention",
                                     "The door was left open. Staff have been alerted.",
                                     note=f"Door left open during {KIND_LABEL.get(f.kind, f.kind)}")
                        db.log("door_left_open", f.locker_id, f.kind, f.actor)
                elif f.stage == "settling":
                    if door == "open":
                        f.stage = "open"
                    elif now - f.door_closed_at >= SETTLE_S:
                        self._evaluate(f, weight > threshold)
                elif f.stage in ("empty", "not_empty"):
                    # waiting for the person to choose; abandon after a while
                    if now - f.door_closed_at > db.get_int("door_open_timeout_s"):
                        if f.stage == "empty" and f.kind == "load":
                            self._finish(f, "cancelled", "available", "Timed out.", clear=True)
                        else:
                            self.flow_action(f.id, "finish", "system")

    def _prior_status(self, f):
        if f.kind in ("dropoff", "load", "release"):
            return "available"
        if f.kind == "pickup":
            return "ready"
        return f.result.get("prev_status", "attention")

    def _describe(self, locker_id):
        """Short text for the activity log: customer, ticket, drop-off ref."""
        with db.tx() as c:
            r = c.execute("SELECT customer_name, ticket, ref, size FROM lockers WHERE id=?",
                          (locker_id,)).fetchone()
        if not r:
            return ""
        parts = [r["customer_name"], ("ticket " + r["ticket"]) if r["ticket"] else None,
                 ("ref " + r["ref"]) if r["ref"] else None, r["size"]]
        return " · ".join(p for p in parts if p)

    def _evaluate(self, f, occupied):
        uid = self._uid_for(f.locker_id)
        desc = self._describe(f.locker_id)
        if f.kind == "dropoff":
            if occupied:
                self._finish(f, "done", "dropped_off", "Device secured.")
                db.log("dropoff_done", f.locker_id, desc, f.actor)
            else:
                # customer has walked away; staff should look
                self._finish(f, "done", "attention", "Drop-off door closed but no device detected.")
                db.log("dropoff_empty", f.locker_id, desc, f.actor)
        elif f.kind == "release":
            if occupied:
                self._finish(f, "done", "attention", "Switched-away locker has something inside.")
                db.log("release_not_empty", f.locker_id, desc, f.actor)
            else:
                self._finish(f, "done", "available", "Released.", clear=True)
                self.bus.tare(uid)
        elif f.kind == "pickup":
            if occupied and not f.result.get("reopened") and \
                    f.door_closed_at - f.door_opened_at <= REOPEN_WINDOW_S:
                # Closed right away with something still inside: the customer is
                # almost certainly still here, so pop the door open again (once).
                f.result["reopened"] = True
                f.stage, f.message = "opening", "Something is still inside. The locker has reopened."
                f.retries = 0
                f.door_opened_at = f.door_closed_at = 0
                self._unlock(f)
                db.log("pickup_reopened", f.locker_id, desc, f.actor)
                return
            if occupied:
                # Not reset until the scale reads empty: stays Pickup and the
                # customer's PIN still opens it, in case they left something.
                self._finish(f, "done", "ready", "Picked up, but something is still inside.",
                             note="Door closed with something still inside after pickup. "
                                  "The customer's PIN still opens it.")
                db.log("pickup_not_empty", f.locker_id, desc, f.actor)
            else:
                self._finish(f, "done", "available", "Picked up.", clear=True)
                self.bus.tare(uid)
                db.log("pickup_done", f.locker_id, desc, f.actor)
        elif f.kind == "load":
            if occupied:
                self._finish(f, "done", "ready", "Loaded. Give the customer their PIN.")
                db.log("load_done", f.locker_id, desc, f.actor)
            else:
                f.stage, f.message = "empty", "No device detected in the locker."
        elif f.kind == "retrieve":
            if not occupied:
                self._finish(f, "done", "available", "Locker is now empty.", clear=True)
                self.bus.tare(uid)
                db.log("retrieve_done", f.locker_id, desc, f.actor)
            else:
                f.stage, f.message = "not_empty", "Something is still inside."
        elif f.kind == "open":
            prev = f.result.get("prev_status", "attention")
            if prev == "available" and occupied:
                prev = "attention"
            if prev == "attention" and not occupied:
                prev = "available"
            self._finish(f, "done", prev, "Door closed.", clear=(prev == "available"),
                         note="Something was detected in a locker marked empty" if prev == "attention" else None)
            if not occupied:
                self.bus.tare(uid)

    def _finish(self, f, stage, status, message, clear=False, note=None):
        f.stage, f.message, f.finished_at = stage, message, time.time()
        # staff-facing note: the reason for Attention, or an explicit note for
        # another status; cleared otherwise
        if note is None:
            note = message if status == "attention" else None
        with db.tx() as c:
            if clear:
                c.execute("UPDATE lockers SET status=?, note=?, customer_name=NULL, customer_phone=NULL, "
                          "ticket=NULL, ref=NULL, pin_hash=NULL, pin_enc=NULL, updated_at=? WHERE id=?",
                          (status, note, time.time(), f.locker_id))
            else:
                c.execute("UPDATE lockers SET status=?, note=?, updated_at=? WHERE id=?",
                          (status, note, time.time(), f.locker_id))

    def _on_hw_event(self, uid, event, data):
        if event == "online" and "fw" in data:
            with db.tx() as c:
                c.execute("UPDATE lockers SET module_fw=?, module_proto=? WHERE uid=?",
                          (str(data.get("fw", "")), int(data.get("proto", 1) or 1), uid))
        if event == "door" and data.get("door") == "open":
            self.door_opened_ts[uid] = time.time()
        if event in ("online", "offline"):
            with db.tx() as c:
                r = c.execute("SELECT id FROM lockers WHERE uid=?", (uid,)).fetchone()
            if r:
                db.log(f"module_{event}", r["id"], uid)

    def _pin_key(self, locker_id, n):
        return hmac.new(self.secret, f"pin-display:{locker_id}".encode(), hashlib.sha256).digest()[:n]

    def _seal_pin(self, pin, locker_id):
        """Encrypt a PIN with this Pi's secret key so staff can see it again.
        (The hash above is still what the kiosk checks PINs against.)"""
        key = self._pin_key(locker_id, len(pin))
        return "".join(str((int(d) + k) % 10) for d, k in zip(pin, key))

    def _open_pin(self, sealed, locker_id):
        if not sealed:
            return None
        key = self._pin_key(locker_id, len(sealed))
        pin = "".join(str((int(d) - k) % 10) for d, k in zip(sealed, key))
        with db.tx() as c:   # only show it if it's still the locker's valid PIN
            r = c.execute("SELECT pin_hash FROM lockers WHERE id=?", (locker_id,)).fetchone()
        return pin if r and r["pin_hash"] and hmac.compare_digest(r["pin_hash"], self._hash_pin(pin)) else None

    def _hash_pin(self, pin):
        return hmac.new(self.secret, pin.encode(), hashlib.sha256).hexdigest()

    def _new_pin(self):
        n = db.get_int("pin_length")
        with db.tx() as c:
            used = {r["pin_hash"] for r in c.execute(
                "SELECT pin_hash FROM lockers WHERE pin_hash IS NOT NULL")}
        while True:
            pin = "".join(secrets.choice("0123456789") for _ in range(n))
            if len(set(pin)) > 1 and self._hash_pin(pin) not in used:
                return pin

    def _new_ref(self):
        with db.tx() as c:
            n = c.execute("SELECT COUNT(*) n FROM events WHERE kind='dropoff_start'").fetchone()["n"]
        return f"D{n + 1:04d}"

    # ------------------------------------------------------------- staff auth
    def staff_by_card(self, card_id):
        card_id = (card_id or "").strip()
        with db.tx() as c:
            r = c.execute(f"SELECT * FROM {db.S}.staff WHERE card_id=? COLLATE NOCASE AND active=1", (card_id,)).fetchone()
        if not r:
            self.last_unknown_card = (card_id, time.time())
            db.log("rfid_unknown", None, card_id, "kiosk")
            return None
        return dict(r)

    def issue_token(self, name, ttl):
        tok = secrets.token_urlsafe(24)
        self.tokens[tok] = {"name": name, "ttl": ttl, "expires": time.time() + ttl}
        return tok

    def check_token(self, tok):
        t = self.tokens.get(tok or "")
        if not t or t["expires"] < time.time():
            self.tokens.pop(tok or "", None)
            return None
        t["expires"] = time.time() + t["ttl"]   # sliding expiry
        return t["name"]

    def revoke_token(self, tok):
        self.tokens.pop(tok or "", None)

    # ------------------------------------------------- modules / adoption
    def adopt_module(self, uid, locker_id, size, actor):
        uid = uid.upper()
        if size not in config.SIZES:
            raise LockerError("Unknown size", "invalid")
        with db.tx() as c:
            if c.execute("SELECT 1 FROM lockers WHERE uid=?", (uid,)).fetchone():
                raise LockerError("That module is already assigned", "invalid")
            existing = c.execute("SELECT * FROM lockers WHERE id=?", (locker_id,)).fetchone()
            if existing and existing["uid"]:
                m = self.bus.get(existing["uid"])
                if m and m.online:
                    raise LockerError(f"Locker {locker_id} already has a connected module", "invalid")
                # replacing a dead module: keep the locker's contents/status
                c.execute("UPDATE lockers SET uid=?, size=?, updated_at=? WHERE id=?",
                          (uid, size, time.time(), locker_id))
            elif existing:
                c.execute("UPDATE lockers SET uid=?, size=?, updated_at=? WHERE id=?",
                          (uid, size, time.time(), locker_id))
            else:
                c.execute("INSERT INTO lockers(id, uid, size, status, updated_at) "
                          "VALUES (?,?,?, 'available', ?)", (locker_id, uid, size, time.time()))
        db.log("module_adopted", locker_id, uid, actor)

    def update_locker(self, locker_id, size=None, enabled=None, actor="admin"):
        with db.tx() as c:
            self._locker_row(c, locker_id)
            if size is not None:
                if size not in config.SIZES:
                    raise LockerError("Unknown size", "invalid")
                c.execute("UPDATE lockers SET size=? WHERE id=?", (size, locker_id))
            if enabled is not None:
                c.execute("UPDATE lockers SET enabled=? WHERE id=?", (1 if enabled else 0, locker_id))
        db.log("locker_updated", locker_id, f"size={size} enabled={enabled}", actor)

    def unassign_module(self, locker_id, actor):
        with db.tx() as c:
            r = self._locker_row(c, locker_id)
            if r["status"] in ("dropped_off", "ready", "busy"):
                raise LockerError("Empty the locker before removing its module", "invalid")
            c.execute("DELETE FROM lockers WHERE id=?", (locker_id,))
        db.log("module_removed", locker_id, r["uid"], actor)

    def unassigned_modules(self):
        mods, unknown = self.bus.snapshot()
        with db.tx() as c:
            assigned = {r["uid"] for r in c.execute("SELECT uid FROM lockers WHERE uid IS NOT NULL")}
        return ([m for u, m in mods.items() if u not in assigned and m["online"]], unknown)
