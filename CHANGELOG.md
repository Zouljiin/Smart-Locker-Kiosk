# Changelog

## 0.1.0

First release.

- Touchscreen kiosk: PIN pickup; drop-off by device type with instructions, locker switching, and next-size-up when full
- Staff mode by RFID card: load repaired devices (generates PIN), retrieve drop-offs, open lockers, new PINs, activity log, maintenance (exit/restart kiosk, reboot, shut down)
- Web admin: lockers, drop-off & pickup log with CSV download, module setup and firmware flashing, staff cards, settings
- Monthly emailed log; 90-day log retention
- Software updates from GitHub Releases with checksum verification and automatic rollback
- Raspberry Pi OS (Cage + Chromium) and Ubuntu Server (Ubuntu Frame) support
- Simulator mode for testing without hardware
