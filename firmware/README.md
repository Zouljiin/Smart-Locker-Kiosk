Put the locker module firmware here:

- `locker-merged.bin`: merged ESP32 image, written at offset 0x0
- `manifest.json`: `{"version": "1.0.0", "chip": "esp32"}`

See ../PROTOCOL.md. With no firmware here, the app still runs. Only the
"Install/Update firmware" buttons on the admin page are disabled.
