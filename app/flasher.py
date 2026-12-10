"""Flashes locker firmware onto ESP32 modules over USB with esptool.

Put the firmware in firmware/ as:
    locker-merged.bin   a merged image written at offset 0x0
    manifest.json       {"version": "1.0.0", "chip": "esp32"}

Flashing is never automatic: staff confirm each board in the admin page,
so a phone or other gadget plugged into the hub is never written to.
"""
import json
import logging
import subprocess
import sys
import threading
import time

from . import config, db

log = logging.getLogger("flasher")


def bundled():
    """Return the firmware bundled with the app, or None."""
    manifest = config.FIRMWARE_DIR / "manifest.json"
    image = config.FIRMWARE_DIR / "locker-merged.bin"
    if not (manifest.exists() and image.exists()):
        return None
    try:
        info = json.loads(manifest.read_text())
    except ValueError:
        return None
    return {"version": str(info.get("version", "")), "chip": info.get("chip", "esp32"),
            "image": str(image)}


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
            # 1) make sure it's actually the expected chip before writing anything
            chk = subprocess.run([py, "-m", "esptool", "--port", port, "chip_id"],
                                 capture_output=True, text=True, timeout=60)
            out = chk.stdout + chk.stderr
            if chk.returncode != 0 or fw["chip"].upper().replace("-", "") not in \
                    out.upper().replace("-", ""):
                raise RuntimeError("Device is not the expected chip (" + fw["chip"] + ")\n" + out[-800:])
            # 2) write the merged image
            res = subprocess.run([py, "-m", "esptool", "--chip", fw["chip"], "--port", port,
                                  "--baud", "460800", "write_flash", "0x0", fw["image"]],
                                 capture_output=True, text=True, timeout=300)
            out += res.stdout + res.stderr
            if res.returncode != 0:
                raise RuntimeError(out[-1500:])
            state = "done"
            db.log("flash_done", None, f"{port} -> {fw['version']}", actor)
        except Exception as e:
            out, state = str(e), "failed"
            db.log("flash_failed", None, f"{port}: {str(e)[:200]}", actor)
        with self.lock:
            self.jobs[port].update(state=state, log=out[-3000:])
        time.sleep(1)
        self.bus.resume_port(port)
