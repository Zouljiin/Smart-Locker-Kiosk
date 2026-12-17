"""Flashes locker firmware onto locker modules over USB with esptool.

The firmware folder holds one image per chip family and a manifest:
    manifest.json        {"version": "1.0.0", "protocol": 1, "notes": "...",
                          "images": {"esp8266": "locker-esp8266.bin"}}
    locker-esp8266.bin   D1 mini (ESP8266) image, written at offset 0x0
(Older layout still understood: {"chip": "esp32"} with locker-merged.bin.)

Before writing, the flasher asks the board what chip it is and picks the
matching image; a board with no matching image is refused, never written.
Flashing is never automatic: staff confirm each board in the admin page,
so a phone or other gadget plugged into the hub is never written to.
"""
import json
import logging
import re
import subprocess
import sys
import threading
import time

from . import config, db

log = logging.getLogger("flasher")

BOARD_NAMES = {"esp8266": "D1 mini (ESP8266)", "esp32": "ESP32", "esp32s2": "ESP32-S2",
               "esp32s3": "ESP32-S3", "esp32c3": "ESP32-C3"}


def bundled():
    """Return the firmware bundled with the app, or None."""
    manifest = config.FIRMWARE_DIR / "manifest.json"
    if not manifest.exists():
        return None
    try:
        info = json.loads(manifest.read_text())
    except ValueError:
        return None
    images = {}
    for chip, name in (info.get("images") or {}).items():
        path = config.FIRMWARE_DIR / name
        if path.exists():
            images[chip.lower().replace("-", "")] = str(path)
    legacy = config.FIRMWARE_DIR / "locker-merged.bin"
    if not images and legacy.exists():
        images[str(info.get("chip", "esp32")).lower().replace("-", "")] = str(legacy)
    if not images:
        return None
    return {"version": str(info.get("version", "")), "images": images,
            "chips": sorted(images), "boards": [BOARD_NAMES.get(c, c) for c in sorted(images)],
            "chip": ", ".join(BOARD_NAMES.get(c, c) for c in sorted(images))}


def chip_family(esptool_output):
    """Chip family from esptool's 'Chip is ...' / 'Detecting chip type... ...' lines."""
    text = esptool_output.upper()
    m = (re.search(r"CHIP IS (ESP[0-9A-Z-]+)", text)                     # esptool 4
         or re.search(r"CHIP TYPE:\s*(ESP[0-9A-Z-]+)", text)                # esptool 5
         or re.search(r"CONNECTED TO (ESP[0-9A-Z-]+)", text)
         or re.search(r"DETECTING CHIP TYPE\.*\s*(ESP[0-9A-Z-]+)", text))
    if not m:
        return None
    name = m.group(1).replace("-", "")
    if name.startswith("ESP8266"):
        return "esp8266"
    for fam in ("ESP32S3", "ESP32S2", "ESP32C3", "ESP32C6", "ESP32H2"):
        if name.startswith(fam):
            return fam.lower()
    if name.startswith("ESP32"):
        return "esp32"
    return None


def _vtuple(v):
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except ValueError:
        return (0,)


def is_outdated(fw_version):
    b = bundled()
    return bool(b and fw_version and fw_version != "sim" and _vtuple(fw_version) < _vtuple(b["version"]))


class Flasher:
    def __init__(self, bus):
        self.bus = bus
        self.jobs: dict[str, dict] = {}   # port -> {state, log, started}
        self.lock = threading.Lock()

    def status(self):
        with self.lock:
            return {p: {k: v for k, v in j.items()} for p, j in self.jobs.items()}

    def flash(self, port, actor):
        fw = bundled()
        if not fw:
            raise RuntimeError("No firmware found in the firmware folder")
        with self.lock:
            if self.jobs.get(port, {}).get("state") == "running":
                raise RuntimeError("Already flashing that port")
            self.jobs[port] = {"state": "running", "log": "", "started": time.time(),
                               "version": fw["version"]}
        threading.Thread(target=self._run, args=(port, fw, actor), daemon=True).start()

    def _run(self, port, fw, actor):
        self.bus.release_port(port)
        db.log("flash_start", None, f"{port} -> {fw['version']}", actor)
        py = sys.executable
        try:
            # 1) ask the board what it is, and pick the matching image; never write a mismatch
            chk = subprocess.run([py, "-m", "esptool", "--port", port, "chip_id"],
                                 capture_output=True, text=True, timeout=60)
            out = chk.stdout + chk.stderr
            chip = chip_family(out)
            if chk.returncode != 0 or not chip:
                raise RuntimeError("Couldn't identify the board on " + port + ". Is it a locker module?\n" + out[-800:])
            image = fw["images"].get(chip)
            if not image:
                raise RuntimeError(f"No locker firmware for this board ({BOARD_NAMES.get(chip, chip)}). "
                                   f"This version has firmware for: {', '.join(fw['boards'])}.")
            # 2) write the image (complete image at offset 0x0)
            res = subprocess.run([py, "-m", "esptool", "--chip", chip, "--port", port,
                                  "--baud", "460800", "write_flash", "0x0", image],
                                 capture_output=True, text=True, timeout=300)
            out += res.stdout + res.stderr
            if res.returncode != 0:
                raise RuntimeError(out[-1500:])
            state = "done"
            db.log("flash_done", None, f"{port} -> {fw['version']} ({BOARD_NAMES.get(chip, chip)})", actor)
        except Exception as e:
            out, state = str(e), "failed"
            db.log("flash_failed", None, f"{port}: {str(e)[:200]}", actor)
        with self.lock:
            self.jobs[port].update(state=state, log=out[-3000:])
        time.sleep(1)
        self.bus.resume_port(port)
