"""Talks to the locker modules.

Each locker has its own ESP32 module plugged into a USB hub on the Pi.
Modules speak newline-delimited JSON over USB serial (see PROTOCOL.md).
Modules are identified by the chip ID they report, never by USB port
order, so a locker keeps its number no matter which hub port it's in.

`SimBus` provides the same interface with virtual lockers for testing.
"""
import json
import logging
import threading
import time
from dataclasses import dataclass, field

from . import config

log = logging.getLogger("hardware")

HELLO_TIMEOUT_S = 4.0
STALE_AFTER_S = 5.0     # no status for this long = module treated as offline


@dataclass
class ModuleState:
    uid: str
    port: str = ""
    fw: str = ""
    proto: int = 1               # locker protocol version the firmware speaks
    door: str = "unknown"        # "open" | "closed" | "unknown"
    weight_g: float = 0.0
    last_seen: float = 0.0
    error: str = ""

    @property
    def online(self):
        return time.time() - self.last_seen < STALE_AFTER_S

    def as_dict(self):
        return {"uid": self.uid, "port": self.port, "fw": self.fw, "proto": self.proto,
                "compatible": self.proto >= config.MODULE_PROTOCOL_MIN, "door": self.door,
                "weight_g": round(self.weight_g, 1), "online": self.online, "error": self.error}


@dataclass
class UnknownPort:
    """A USB serial device that looks like an ESP32 but isn't answering
    with locker firmware (blank board, or different firmware)."""
    port: str
    description: str
    serial_number: str = ""
    since: float = field(default_factory=time.time)

    def as_dict(self):
        return {"port": self.port, "description": self.description,
                "serial_number": self.serial_number, "since": self.since}


class _Link(threading.Thread):
    """Owns one serial port: reads events, writes commands."""

    def __init__(self, bus, port):
        super().__init__(daemon=True, name=f"link-{port}")
        self.bus, self.port = bus, port
        self.uid = None
        self.ser = None
        self.stop_flag = threading.Event()
        self.write_lock = threading.Lock()
        self.opened_at = time.time()

    def send(self, obj):
        if not self.ser:
            return False
        try:
            with self.write_lock:
                self.ser.write((json.dumps(obj) + "\n").encode())
            return True
        except Exception as e:  # port vanished mid-write
            log.warning("write failed on %s: %s", self.port, e)
            return False

    def run(self):
        import serial
        try:
            self.ser = serial.Serial(self.port, config.SERIAL_BAUD, timeout=0.5)
        except Exception as e:
            log.warning("cannot open %s: %s", self.port, e)
            self.bus._link_closed(self)
            return
        # Opening the port resets most ESP32 boards; give it a moment to boot.
        time.sleep(1.5)
        self.ser.reset_input_buffer()
        self.send({"cmd": "hello"})
        buf = b""
        last_hello = time.time()
        while not self.stop_flag.is_set():
            try:
                chunk = self.ser.read(256)
            except Exception:
                break  # unplugged
            if not self.uid and time.time() - last_hello > 1.0:
                self.send({"cmd": "hello"})
                last_hello = time.time()
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                self._on_line(line.strip())
            if len(buf) > 4096:
                buf = b""  # garbage (boot log at another baud etc.)
        try:
            self.ser.close()
        except Exception:
            pass
        self.bus._link_closed(self)

    def _on_line(self, line):
        if not line.startswith(b"{"):
            return  # boot messages, debug prints
        try:
            msg = json.loads(line)
        except ValueError:
            return
        evt = msg.get("evt")
        if evt == "hello":
            self.uid = str(msg.get("uid", "")).upper()
            if self.uid:
                self.bus._hello(self, msg)
        elif evt == "status" and self.uid:
            self.bus._status(self.uid, msg)
        elif evt == "error" and self.uid:
            self.bus._error(self.uid, msg.get("msg", ""))


class SerialBus:
    """Finds locker modules on USB, keeps their state, sends commands."""

    def __init__(self):
        self.modules: dict[str, ModuleState] = {}
        self.unknown: dict[str, UnknownPort] = {}
        self.links: dict[str, _Link] = {}       # port -> link
        self.paused_ports: set[str] = set()     # ports being flashed
        self.lock = threading.RLock()
        self.listeners = []                      # fn(uid, event, data)

    # ---- public API -------------------------------------------------
    def start(self):
        threading.Thread(target=self._scan_loop, daemon=True, name="usb-scan").start()

    def unlock(self, uid, pulse_ms):
        return self._send(uid, {"cmd": "unlock", "ms": int(pulse_ms)})

    def identify(self, uid):
        return self._send(uid, {"cmd": "identify"})

    def tare(self, uid):
        return self._send(uid, {"cmd": "tare"})

    def calibrate(self, uid, grams):
        """With a known weight in the empty, zeroed locker: set the scale so it reads `grams`."""
        return self._send(uid, {"cmd": "calibrate", "grams": float(grams)})

    def flip_door(self, uid):
        """The door switch reads backwards (open when shut): flip it in the module."""
        return self._send(uid, {"cmd": "door_invert", "toggle": True})

    def get(self, uid):
        with self.lock:
            return self.modules.get(uid)

    def snapshot(self):
        with self.lock:
            return ({u: m.as_dict() for u, m in self.modules.items()},
                    [p.as_dict() for p in self.unknown.values()])

    def release_port(self, port):
        """Stop using a port so the flasher can take it."""
        with self.lock:
            self.paused_ports.add(port)
            link = self.links.get(port)
        if link:
            link.stop_flag.set()
            link.join(timeout=3)

    def resume_port(self, port):
        with self.lock:
            self.paused_ports.discard(port)
            self.unknown.pop(port, None)

    # ---- internals --------------------------------------------------
    def _send(self, uid, obj):
        with self.lock:
            m = self.modules.get(uid)
            link = self.links.get(m.port) if m else None
        return bool(link and link.send(obj))

    def _emit(self, uid, event, data=None):
        for fn in list(self.listeners):
            try:
                fn(uid, event, data or {})
            except Exception:
                log.exception("listener failed")

    def _scan_loop(self):
        from serial.tools import list_ports
        while True:
            try:
                ports = {p.device: p for p in list_ports.comports()
                         if (p.vid, p.pid) in config.MODULE_USB_IDS}
                with self.lock:
                    for dev, info in ports.items():
                        if dev not in self.links and dev not in self.paused_ports:
                            link = _Link(self, dev)
                            self.links[dev] = link
                            link.start()
                            log.info("opened %s (%s)", dev, info.description)
                    # unknown boards: open long enough and never said hello
                    for dev, link in self.links.items():
                        if (link.uid is None and time.time() - link.opened_at > HELLO_TIMEOUT_S
                                and dev not in self.unknown and dev in ports):
                            self.unknown[dev] = UnknownPort(dev, ports[dev].description,
                                                            ports[dev].serial_number or "")
                            log.info("no locker firmware answering on %s", dev)
                    for dev in list(self.unknown):
                        if dev not in ports:
                            self.unknown.pop(dev)
            except Exception:
                log.exception("scan failed")
            time.sleep(2)

    def _link_closed(self, link):
        with self.lock:
            self.links.pop(link.port, None)
            if link.uid and link.uid in self.modules:
                self.modules[link.uid].last_seen = 0
        if link.uid:
            log.info("module %s disconnected", link.uid)
            self._emit(link.uid, "offline")

    def _hello(self, link, msg):
        with self.lock:
            self.unknown.pop(link.port, None)
            m = self.modules.setdefault(link.uid, ModuleState(uid=link.uid))
            m.port, m.fw, m.last_seen, m.error = link.port, str(msg.get("fw", "")), time.time(), ""
            try:
                m.proto = int(msg.get("proto", 1))
            except (TypeError, ValueError):
                m.proto = 1
        log.info("module %s fw %s on %s", link.uid, m.fw, link.port)
        self._emit(link.uid, "online", msg)
        link.send({"cmd": "status"})

    def _status(self, uid, msg):
        with self.lock:
            m = self.modules.get(uid)
            if not m:
                return
            prev_door = m.door
            m.door = msg.get("door", m.door)
            try:
                m.weight_g = float(msg.get("weight_g", m.weight_g))
            except (TypeError, ValueError):
                pass
            m.last_seen = time.time()
        if prev_door != m.door:
            self._emit(uid, "door", {"door": m.door})

    def _error(self, uid, text):
        with self.lock:
            if uid in self.modules:
                self.modules[uid].error = text
        log.warning("module %s error: %s", uid, text)


class SimBus(SerialBus):
    """Virtual lockers for testing without hardware.
    Unlocking pops the door open, like the spring-loaded latch does."""

    def __init__(self, count=5):
        super().__init__()
        self.count = count

    def start(self):
        for i in range(1, self.count + 1):
            uid = f"SIM{i:04d}"
            self.modules[uid] = ModuleState(uid=uid, port=f"sim{i}", fw="sim",
                                            proto=config.MODULE_PROTOCOL_MIN,
                                            door="closed", last_seen=time.time())
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def _heartbeat(self):
        while True:
            with self.lock:
                for m in self.modules.values():
                    if m.port != "unplugged":
                        m.last_seen = time.time()
            time.sleep(1)

    def _send(self, uid, obj):
        m = self.get(uid)
        if not m or not m.online:
            return False
        if obj["cmd"] == "unlock":
            self.sim_set(uid, door="open")
        elif obj["cmd"] == "door_invert":
            m = self.get(uid)
            self.sim_set(uid, door="open" if m.door == "closed" else "closed")
        return True

    def sim_set(self, uid, door=None, weight_g=None, plugged=None):
        with self.lock:
            m = self.modules.get(uid)
            if not m:
                return
            prev = m.door
            if door:
                m.door = door
            if weight_g is not None:
                m.weight_g = float(weight_g)
            if plugged is not None:
                m.port = f"sim{uid[-1]}" if plugged else "unplugged"
                m.last_seen = time.time() if plugged else 0
        if door and door != prev:
            self._emit(uid, "door", {"door": door})
        if plugged is False:
            self._emit(uid, "offline")
        elif plugged:
            self._emit(uid, "online")


def make_bus():
    return SimBus() if config.SIMULATE else SerialBus()
