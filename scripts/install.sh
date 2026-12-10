#!/usr/bin/env bash
# Smart Locker installer for a Raspberry Pi (3B or newer) with the official 7" touchscreen.
# Works on Raspberry Pi OS (Lite or Desktop, Bookworm/Trixie) and Ubuntu Server 24.04/26.04.
# Run from the unpacked smartlocker folder:   sudo ./scripts/install.sh
# Safe to run again to update the app; your database and settings are kept.
set -euo pipefail

APP_DIR=/opt/smartlocker
DATA_DIR=/var/lib/smartlocker
ENV_FILE=/etc/smartlocker.env
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"
KIOSK_URL="http://localhost:8000/kiosk"

if [[ $EUID -ne 0 ]]; then echo "Please run with sudo: sudo ./scripts/install.sh"; exit 1; fi
say(){ printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }

say "Installing system packages"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip rsync curl unzip polkitd || \
  DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip rsync curl unzip policykit-1

say "Creating the 'locker' service user"
id locker &>/dev/null || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin locker
usermod -aG dialout locker          # access to USB serial (locker modules)

say "Copying the app to $APP_DIR"
mkdir -p "$APP_DIR" "$DATA_DIR"
rsync -a --delete --exclude data --exclude '__pycache__' --exclude '.venv' "$SRC_DIR"/ "$APP_DIR"/
chown -R locker:locker "$DATA_DIR"
chmod 750 "$DATA_DIR"

say "Setting up Python environment"
[[ -d "$APP_DIR/.venv" ]] || python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip -q
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt" -q

if [[ ! -f "$ENV_FILE" ]]; then
  say "Writing $ENV_FILE"
  cat > "$ENV_FILE" <<EOF
# Smart Locker settings. Restart after changes:  sudo systemctl restart smartlocker
LOCKER_DATA_DIR=$DATA_DIR
LOCKER_FIRMWARE_DIR=$APP_DIR/firmware
LOCKER_PORT=8000
# Set to 1 to run with 5 virtual lockers (no hardware). Open /sim in a browser to drive them.
LOCKER_SIM=0
# Where updates come from (GitHub owner/repo). Leave as-is unless you run your own fork.
LOCKER_UPDATE_REPO=Zouljiin/Smart-Locker-Kiosk
EOF
fi
grep -q '^LOCKER_UPDATE_REPO=' "$ENV_FILE" || \
  printf '\n# Where updates come from (GitHub owner/repo)\nLOCKER_UPDATE_REPO=Zouljiin/Smart-Locker-Kiosk\n' >> "$ENV_FILE"

say "Installing services"
install -m 644 "$APP_DIR/systemd/smartlocker.service" /etc/systemd/system/
install -m 644 "$APP_DIR/systemd/smartlocker-kiosk.service" /etc/systemd/system/
install -m 755 "$APP_DIR/scripts/smartlocker-cli" /usr/local/bin/smartlocker
install -m 644 "$APP_DIR/systemd/smartlocker-update.service" /etc/systemd/system/
mkdir -p /usr/local/lib/smartlocker
install -m 755 "$APP_DIR/scripts/update.sh" /usr/local/lib/smartlocker/update.sh
systemctl daemon-reload
systemctl enable --now smartlocker.service

. /etc/os-release
if [[ "${ID:-}" == "ubuntu" ]]; then
  say "Installing the kiosk display (Ubuntu Frame + WPE web kiosk)"
  snap install ubuntu-frame
  snap install wpe-webkit-mir-kiosk
  snap set ubuntu-frame daemon=true
  snap connect wpe-webkit-mir-kiosk:wayland || true
  snap set wpe-webkit-mir-kiosk url="$KIOSK_URL"
  snap set wpe-webkit-mir-kiosk daemon=true
  systemctl enable smartlocker-kiosk.service
else
  say "Installing the kiosk display (Cage + Chromium)"
  DEBIAN_FRONTEND=noninteractive apt-get install -y cage
  DEBIAN_FRONTEND=noninteractive apt-get install -y chromium || \
    DEBIAN_FRONTEND=noninteractive apt-get install -y chromium-browser
  CHROMIUM="$(command -v chromium || command -v chromium-browser)"
  id kiosk &>/dev/null || useradd --create-home --shell /usr/sbin/nologin kiosk
  usermod -aG video,render,input kiosk
  sed "s#@CHROMIUM@#$CHROMIUM#; s#@URL@#$KIOSK_URL#" "$APP_DIR/systemd/smartlocker-cage.service" \
    > /etc/systemd/system/smartlocker-cage.service
  systemctl daemon-reload
  # The touchscreen belongs to the kiosk: boot to console instead of a desktop, free tty1.
  systemctl set-default multi-user.target
  systemctl disable getty@tty1.service 2>/dev/null || true
  systemctl enable smartlocker-cage.service
  NEED_REBOOT=1
fi

say "Allowing staff maintenance actions (exit kiosk, reboot, shut down)"
install -m 644 "$APP_DIR/systemd/50-smartlocker.rules" /etc/polkit-1/rules.d/50-smartlocker.rules
systemctl reload polkit 2>/dev/null || systemctl restart polkit 2>/dev/null || true

if [[ "${SMARTLOCKER_UPDATE:-0}" != 1 ]]; then
  say "Checking for the official 7\" touchscreen"
  CONFIG=/boot/firmware/config.txt; [[ -f "$CONFIG" ]] || CONFIG=/boot/config.txt
  if ls /sys/class/drm/ 2>/dev/null | grep -q DSI; then
    echo "DSI display detected."
  elif [[ -f "$CONFIG" ]] && ! grep -q "vc4-kms-dsi-7inch" "$CONFIG"; then
    echo "No DSI display found; enabling the official 7\" display overlay in $CONFIG"
    cp "$CONFIG" "$CONFIG.bak.$(date +%s)"
    printf '\n# Official Raspberry Pi 7" touchscreen (added by smartlocker)\n[all]\ndtoverlay=vc4-kms-dsi-7inch\n' >> "$CONFIG"
    NEED_REBOOT=1
  fi
fi

if [[ "${SMARTLOCKER_UPDATE:-0}" == 1 ]]; then exit 0; fi   # running from the updater

say "Done"
echo "Kiosk:      $KIOSK_URL  (shown on the touchscreen after a reboot)"
echo "Admin page: http://$(hostname -I | awk '{print $1}'):8000/admin  (from any computer on your network)"
echo
if ! grep -q admin_pw_hash "$DATA_DIR/locker.db" 2>/dev/null; then
  echo "NEXT: set the admin password:   sudo smartlocker set-password"
fi
if [[ "${NEED_REBOOT:-0}" == 1 ]]; then echo "Reboot needed for the display:  sudo reboot"; fi
