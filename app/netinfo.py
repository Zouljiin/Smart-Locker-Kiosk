"""The web console's address on the local network, and a QR code of it for phones."""
import io
import socket
import subprocess

from . import config


def _primary_ip():
    """The address this Pi uses on the network (no packets are sent)."""
    for target in ("192.0.2.1", "10.255.255.255"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((target, 1))
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            pass
    return None


def _all_ips():
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [a for a in out.split() if "." in a and not a.startswith(("127.", "169.254."))]


def console_links():
    host = socket.gethostname().split(".")[0]
    port = config.PORT
    primary = _primary_ip()
    ips = _all_ips()
    if primary and primary in ips:
        ips.remove(primary)
    if primary:
        ips.insert(0, primary)
    suffix = "" if port == 80 else f":{port}"
    urls = [f"http://{ip}{suffix}/admin" for ip in ips]
    name_url = f"http://{host}.local{suffix}/admin"
    return {"hostname": host, "port": port, "ips": ips,
            "url": urls[0] if urls else name_url,    # the one in the QR code: works on any phone
            "urls": urls, "name_url": name_url}


def qr_svg(text, scale=6):
    try:
        import segno
    except ImportError:
        return None
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=scale, border=4, dark="#000", light="#fff",
                                     xmldecl=False, svgns=True, omitsize=True)
    return buf.getvalue().decode()
