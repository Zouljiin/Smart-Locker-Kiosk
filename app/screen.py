"""Detects the Raspberry Pi model and the connected screen(s) and touch input.

Uses only the Python standard library, so the installer can run it before the
app is set up:   python3 app/screen.py [--json]
LOCKER_DETECT_ROOT=/some/dir points it at a fake /proc and /sys for testing.
"""
import glob
import json
import os
import platform
import re
import sys

ROOT = os.environ.get("LOCKER_DETECT_ROOT", "")


def _read(path, binary=False):
    try:
        with open(ROOT + path, "rb" if binary else "r") as f:
            return f.read()
    except OSError:
        return b"" if binary else ""


# ------------------------------------------------------------------ the Pi
def pi_info():
    model = _read("/proc/device-tree/model").replace("\x00", "").strip()
    arch = os.environ.get("LOCKER_DETECT_ARCH") or platform.machine()
    mem_kb = 0
    m = re.search(r"MemTotal:\s+(\d+)", _read("/proc/meminfo"))
    if m:
        mem_kb = int(m.group(1))
    mem_mb = round(mem_kb / 1024)

    support, reason = "ok", ""
    low = model.lower()
    if arch.startswith("armv6") or re.search(r"pi zero w|pi zero rev|pi model [ab]\b|pi model [ab] plus|pi 2 model", low) \
            and "zero 2" not in low:
        support = "unsupported"
        reason = ("This Pi's processor is too old for a modern web browser, which the kiosk needs. "
                  "Use a Raspberry Pi 3 or newer.")
    elif mem_mb and mem_mb < 900:
        support = "limited"
        reason = (f"This Pi has {mem_mb} MB of memory. The kiosk will run, but may be slow. "
                  "A Pi with 1 GB or more is recommended.")
    is_pi5 = "pi 5" in low or "pi 500" in low or "compute module 5" in low
    is_cm = "compute module" in low
    no_dsi = "pi 400" in low or "pi 500" in low
    return {"model": model or "Unknown (not a Raspberry Pi?)", "arch": arch, "memory_mb": mem_mb,
            "support": support, "reason": reason, "is_pi5": is_pi5, "is_compute_module": is_cm,
            "has_dsi": not no_dsi and bool(model)}


# -------------------------------------------------------------- screens
def _edid_name(edid):
    """Monitor name from EDID descriptor blocks (tag 0xFC)."""
    if len(edid) < 128:
        return ""
    for off in (54, 72, 90, 108):
        d = edid[off:off + 18]
        if d[0:3] == b"\x00\x00\x00" and d[3] == 0xFC:
            return d[5:18].split(b"\x0a")[0].decode("ascii", "ignore").strip()
    return ""


def _edid_maker(edid):
    if len(edid) < 10:
        return ""
    v = (edid[8] << 8) | edid[9]
    code = "".join(chr(((v >> s) & 0x1F) + 64) for s in (10, 5, 0))
    return code if code.isalpha() else ""


def outputs():
    found = []
    for path in sorted(glob.glob(ROOT + "/sys/class/drm/card*-*")):
        conn = os.path.basename(path).split("-", 1)[1]       # DSI-1, HDMI-A-1, ...
        if conn.startswith("Writeback"):
            continue
        rel = path[len(ROOT):]
        status = _read(rel + "/status").strip()
        modes = [l.strip() for l in _read(rel + "/modes").splitlines() if l.strip()]
        edid = _read(rel + "/edid", binary=True)
        found.append({"connector": conn, "connected": status == "connected",
                      "mode": modes[0] if modes else "", "name": _edid_name(edid),
                      "maker": _edid_maker(edid)})
    return found


# ---------------------------------------------------------------- touch
def touch_devices():
    word = 64 if "64" in (os.environ.get("LOCKER_DETECT_ARCH") or platform.machine()) else 32
    devices = []
    for block in _read("/proc/bus/input/devices").split("\n\n"):
        name = re.search(r'^N: Name="(.*)"', block, re.M)
        absb = re.search(r"^B: ABS=([0-9a-f ]+)", block, re.M)
        if not (name and absb):
            continue
        # The bitmap is printed in kernel-sized words; accept 32- and 64-bit layouts.
        words = absb.group(1).split()
        def bitmap(size):
            b = 0
            for i, w in enumerate(reversed(words)):
                b |= int(w, 16) << (i * size)
            return b
        bits = bitmap(word)
        multitouch = bool(bits & (1 << 0x35)) or bool(bitmap(32) & (1 << 0x35))   # ABS_MT_POSITION_X
        n = name.group(1)
        if multitouch or ("touch" in n.lower() and bits & 1):
            devices.append(n)
    return devices


# --------------------------------------------------------------- summary
def _describe(o):
    res = o["mode"].split("i")[0] if o["mode"] else ""
    nice_res = res.replace("x", "×")
    if o["connector"].startswith("DSI"):
        if res == "800x480":
            return f'Raspberry Pi Touch Display (7", {nice_res})'
        if res in ("720x1280", "1280x720"):
            return f"Raspberry Pi Touch Display 2 ({nice_res})"
        return f"DSI screen ({nice_res})" if res else "DSI screen"
    if o["connector"].startswith("HDMI"):
        label = o["name"] or (f"{o['maker']} screen" if o["maker"] else "HDMI screen")
        return f"{label} ({nice_res})" if res else label
    return f"{o['connector']} ({nice_res})" if res else o["connector"]


def detect():
    pi = pi_info()
    outs = outputs()
    connected = [o for o in outs if o["connected"]]
    touch = touch_devices()
    # Prefer DSI (built-in panel) over HDMI when both are present.
    primary = sorted(connected, key=lambda o: 0 if o["connector"].startswith("DSI") else 1)
    screen = None
    if primary:
        o = primary[0]
        res = o["mode"].split("i")[0]
        w, h = (int(x) for x in res.split("x")) if re.fullmatch(r"\d+x\d+", res or "") else (0, 0)
        screen = {"connector": o["connector"], "description": _describe(o), "resolution": res,
                  "orientation": "portrait" if h > w else "landscape", "touch": bool(touch)}
    return {"pi": pi, "screen": screen, "touch_devices": touch, "outputs": outs,
            "other_screens": [_describe(o) for o in primary[1:]]}


def summary_line(d):
    s = d["screen"]
    if not s:
        return "No screen detected"
    t = "touch" if s["touch"] else "no touch detected"
    return f'{s["description"]}, {t}, on {s["connector"]}'


if __name__ == "__main__":
    d = detect()
    if "--json" in sys.argv:
        print(json.dumps(d))
    else:
        p = d["pi"]
        print(f'Pi:     {p["model"]} ({p["arch"]}, {p["memory_mb"]} MB)')
        print(f"Screen: {summary_line(d)}")
