#!/usr/bin/env bash
# Waits for the locker app to answer, then (re)starts the kiosk browser so it
# never sits on a "can't connect" page after a power cut or reboot.
for _ in $(seq 1 120); do
  curl -fs http://localhost:8000/api/kiosk/info >/dev/null && break
  sleep 1
done
snap restart wpe-webkit-mir-kiosk
