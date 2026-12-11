"""PN532 NFC module used as the staff card reader, on the Pi's serial port
(HSU mode, preferred) or its I2C bus.

Serial: /dev/serial0 or /dev/ttyAMA0 at 115200 baud (pyserial).
I2C: /dev/i2c-N directly (no extra libraries).
A tap becomes a "pending card" that the kiosk screen picks up through
/api/kiosk/card, the same way a USB keyboard-style reader's input would.
"""
import fcntl
import logging
import os
import threading
import time

log = logging.getLogger("smartlocker.nfc")

I2C_SLAVE = 0x0703
ADDR = 0x24
BUS = int(os.environ.get("LOCKER_I2C_BUS", "1"))
SERIAL_PORTS = [p for p in os.environ.get("LOCKER_NFC_SERIAL", "/dev/serial0,/dev/ttyAMA0").split(",") if p]
WAKE = bytes([0x55, 0x55, 0x00, 0x00, 0x00]) + bytes(11)

CMD_GET_FIRMWARE = 0x02
CMD_SAM_CONFIG = 0x14
CMD_RF_CONFIG = 0x32
CMD_IN_LIST = 0x4A
CMD_IN_RELEASE = 0x52

ACK = bytes([0x00, 0x00, 0xFF, 0x00, 0xFF, 0x00])


class PN532Error(Exception):
    pass


def build_frame(cmd, params=b""):
    data = bytes([0xD4, cmd]) + bytes(params)
    length = len(data)
    lcs = (-length) & 0xFF
    dcs = (-sum(data)) & 0xFF
    return bytes([0x00, 0x00, 0xFF, length, lcs]) + data + bytes([dcs, 0x00])


def parse_frame(raw, cmd):
    """raw: bytes read after the status byte. Returns the response data."""
    i = raw.find(b"\x00\xff")
    if i < 0 or i + 3 > len(raw):
        raise PN532Error("no frame start")
    length, lcs = raw[i + 2], raw[i + 3]
    if (length + lcs) & 0xFF:
        raise PN532Error("bad length checksum")
    body = raw[i + 4:i + 4 + length]
    if len(body) < length or length < 2:
        raise PN532Error("short frame")
    dcs = raw[i + 4 + length]
    if (sum(body) + dcs) & 0xFF:
        raise PN532Error("bad data checksum")
    if body[0] != 0xD5 or body[1] != cmd + 1:
        raise PN532Error("unexpected response")
    return body[2:]


class _Base:
    name = ""

    def setup(self):
        fw = None
        for _ in range(3):
            try:
                self.wake()
                fw = self.command(CMD_GET_FIRMWARE)
                break
            except (OSError, PN532Error):
                time.sleep(0.1)
        if not fw or len(fw) < 3:
            raise PN532Error("module not answering")
        self.command(CMD_SAM_CONFIG, b"\x01\x14\x01")              # normal mode
        self.command(CMD_RF_CONFIG, b"\x05\xff\x01\x01")           # one quick try per poll
        return f"{fw[1]}.{fw[2]}"

    def wake(self):
        pass

    def read_uid(self):
        """Card UID as uppercase hex, or None if no card is on the reader."""
        r = self.command(CMD_IN_LIST, b"\x01\x00", timeout=0.4)
        if not r or r[0] == 0 or len(r) < 6:
            return None
        n = r[5]
        uid = bytes(r[6:6 + n]).hex().upper()
        try:
            self.command(CMD_IN_RELEASE, b"\x00")
        except PN532Error:
            pass
        return uid or None


class PN532Serial(_Base):
    """HSU mode: both mode switches OFF. Reader TX/SDA -> Pi RXD (pin 10),
    reader RX/SCL -> Pi TXD (pin 8)."""

    def __init__(self, port):
        import serial
        self.port = port
        self.name = f"serial ({os.path.realpath(port)})"
        self.ser = serial.Serial(port, 115200, timeout=0.02, write_timeout=0.5)
        self._buf = b""

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass

    def wake(self):
        self.ser.write(WAKE)
        self.ser.flush()
        time.sleep(0.02)

    def _read_frame(self, deadline):
        """Next complete frame (ACK or normal) from the serial stream."""
        while True:
            i = self._buf.find(b"\x00\xff")
            if i >= 0 and len(self._buf) >= i + 4:
                length, lcs = self._buf[i + 2], self._buf[i + 3]
                end = i + 5 if (length == 0 and lcs == 0xFF) else i + 4 + length + 2
                if len(self._buf) >= end:
                    frame, self._buf = self._buf[i:end], self._buf[end:]
                    return frame
            if time.monotonic() >= deadline:
                raise PN532Error("no response")
            self._buf += self.ser.read(64)

    def command(self, cmd, params=b"", timeout=0.5, size=40):
        self.ser.reset_input_buffer()
        self._buf = b""
        self.ser.write(build_frame(cmd, params))
        self.ser.flush()
        ack = self._read_frame(time.monotonic() + 0.1)
        if ack[:4] != b"\x00\xff\x00\xff":
            raise PN532Error("bad acknowledgement")
        return parse_frame(self._read_frame(time.monotonic() + timeout), cmd)


class PN532(_Base):
    """I2C mode: switch 1 ON, switch 2 OFF."""

    def __init__(self, bus=BUS):
        self.path = f"/dev/i2c-{bus}"
        self.name = "I²C"
        self.fd = os.open(self.path, os.O_RDWR)
        fcntl.ioctl(self.fd, I2C_SLAVE, ADDR)

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass

    def _wait_ready(self, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if os.read(self.fd, 1)[0] & 0x01:
                    return True
            except OSError:
                pass
            time.sleep(0.005)
        return False

    def command(self, cmd, params=b"", timeout=0.5, size=40):
        frame = build_frame(cmd, params)
        try:
            os.write(self.fd, frame)
        except OSError:
            time.sleep(0.05)              # first write after power-up only wakes it
            os.write(self.fd, frame)
        if not self._wait_ready(0.1):
            raise PN532Error("no acknowledgement")
        if os.read(self.fd, 7)[1:] != ACK:
            raise PN532Error("bad acknowledgement")
        if not self._wait_ready(timeout):
            raise PN532Error("no response")
        return parse_frame(os.read(self.fd, size + 1)[1:], cmd)


class CardReader:
    """Background thread: finds the PN532, then polls for cards."""

    def __init__(self):
        self.state = "starting"
        self.detail = ""
        self.firmware = None
        self.connection = None
        self._pending = None          # (uid, ts)
        self._lock = threading.Lock()

    def status(self):
        return {"state": self.state, "detail": self.detail, "firmware": self.firmware,
                "connection": self.connection}

    def push(self, uid):
        with self._lock:
            self._pending = (uid, time.time())

    def take(self):
        with self._lock:
            p, self._pending = self._pending, None
        if p and time.time() - p[1] < 5:
            return p[0]
        return None

    def start(self):
        from . import config
        if config.CARD_READER == "usb":
            self._set("usb", "USB card reader: it types card numbers into the kiosk, so there's no status to show.")
            return
        if config.CARD_READER == "none":
            self._set("none", "No card reader was chosen. Run the installer again to set one up.")
            return
        threading.Thread(target=self._loop, daemon=True, name="nfc").start()

    def _set(self, state, detail=""):
        if (state, detail) != (self.state, self.detail):
            log.info("card reader: %s %s", state, detail)
        self.state, self.detail = state, detail

    def _candidates(self):
        """Ways the reader could be connected (the installer's choice; both if unset)."""
        from . import config
        mode = config.CARD_READER
        seen = set()
        for port in (SERIAL_PORTS if mode in ("serial", "auto") else []):
            real = os.path.realpath(port)
            if os.path.exists(port) and real not in seen:
                seen.add(real)
                yield lambda port=port: PN532Serial(port)
        if mode in ("i2c", "auto") and os.path.exists(f"/dev/i2c-{BUS}"):
            yield PN532

    def _loop(self):
        from . import config
        while True:
            options = list(self._candidates())
            if not options:
                self._set("no_bus", {"serial": "The serial port is off.", "i2c": "I²C is off."}.get(
                    config.CARD_READER, "The serial port and I²C are both off.") + " Restart the Pi after updating.")
                self.firmware = self.connection = None
                time.sleep(10)
                continue
            denied = False
            for make in options:
                dev = None
                try:
                    dev = make()
                    self.firmware = dev.setup()
                    self.connection = dev.name
                    self._set("ok")
                    self._poll(dev)
                except PermissionError:
                    denied = True
                except (OSError, PN532Error) as e:
                    log.debug("pn532: %s", e)
                finally:
                    if dev:
                        dev.close()
            self.firmware = self.connection = None
            if denied:
                self._set("error", "No permission for the serial port or I²C. Restart the Pi after updating.")
            else:
                self._set("not_found", {
                    "serial": "No PN532 answered on serial. Check that both mode switches are OFF and the reader's "
                              "SDA goes to Pi pin 10 and SCL to pin 8 (try swapping those two).",
                    "i2c": "No PN532 answered on I²C. Check the wiring and that the mode switch is on I²C (1 ON, 2 OFF).",
                }.get(config.CARD_READER, "No PN532 answered on serial or I²C. Check the wiring and the mode switch."))
            time.sleep(5)

    def _poll(self, dev):
        last_uid, last_seen, errors = None, 0.0, 0
        while True:
            try:
                uid = dev.read_uid()
                errors = 0
            except PN532Error:
                errors += 1
                if errors >= 5:
                    raise
                time.sleep(0.2)
                continue
            now = time.monotonic()
            if uid:
                # A card left on the reader counts once; lift it off for a second to tap again.
                if uid != last_uid or now - last_seen > 1.0:
                    log.info("card tapped")
                    self.push(uid)
                last_uid, last_seen = uid, now
            time.sleep(0.15)


reader = CardReader()
