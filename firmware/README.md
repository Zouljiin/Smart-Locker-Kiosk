Put the locker module firmware here:

- `locker-merged.bin`: merged ESP32 image, written at offset 0x0
- `manifest.json`: `{"version": "1.0.0", "chip": "esp32", "protocol": 1, "notes": "What changed"}`
  (`protocol` and `notes` feed the update notice on the admin page; see ../PROTOCOL.md)

See ../PROTOCOL.md. With no firmware here, the app still runs. Only the
"Install/Update firmware" buttons on the admin page are disabled.

Firmware placed here ships with kiosk releases. After the kiosk updates, lockers with older firmware are
listed on the admin page (Modules), and each is updated only when staff click **Update**. Lockers are
never flashed automatically.
