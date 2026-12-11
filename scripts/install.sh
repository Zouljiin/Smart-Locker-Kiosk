#!/usr/bin/env bash
# Smart Locker installer for a Raspberry Pi 3 or newer, with any supported screen
# (official Touch Display or Touch Display 2, HDMI, other DSI) or no screen at all.
# Works on Raspberry Pi OS (Lite or Desktop, Bookworm/Trixie) and Ubuntu Server 24.04/26.04.
# Easiest:  curl -fsSL https://raw.githubusercontent.com/Zouljiin/Smart-Locker-Kiosk/main/scripts/get.sh | sudo bash
# Or from the unpacked smartlocker folder:   sudo ./scripts/install.sh   [--unattended]
# Asks a few questions first (skipped with --unattended), then installs on its own.
# Safe to run again to update the app; your database and settings are kept.
set -euo pipefail

APP_DIR=/opt/smartlocker
DATA_DIR=/var/lib/smartlocker
ENV_FILE=/etc/smartlocker.env
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"
KIOSK_URL="http://localhost:8000/kiosk"

if [[ $EUID -ne 0 ]]; then echo "Please run with sudo: sudo ./scripts/install.sh"; exit 1; fi
say(){ printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }

# ------------------------------------------------------------ guided setup
UNATTENDED=0
FORCE=0
for arg in "$@"; do
  [[ "$arg" == "--unattended" ]] && UNATTENDED=1
  [[ "$arg" == "--force" ]] && FORCE=1
done
[[ "${SMARTLOCKER_UPDATE:-0}" == 1 ]] && UNATTENDED=1
[[ -t 0 ]] || UNATTENDED=1

ask(){      # ask VAR "Question" "default"
  local reply; read -r -p "  $2${3:+ [$3]}: " reply; printf -v "$1" '%s' "${reply:-$3}"; }
ask_yn(){   # ask_yn "Question" Y|N  -> exit status 0 for yes
  local reply def="$2" hint; [[ $def == Y ]] && hint="Y/n" || hint="y/N"
  read -r -p "  $1 [$hint]: " reply; reply="${reply:-$def}"; [[ $reply =~ ^[Yy] ]]; }
ask_secret(){ # ask_secret VAR "Question"
  local a b
  while true; do
    read -r -s -p "  $2: " a; echo
    if [[ ${#a} -lt 8 ]]; then echo "    Use at least 8 characters."; continue; fi
    read -r -s -p "  Type it again: " b; echo
    [[ "$a" == "$b" ]] && break; echo "    They didn't match. Let's try again."
  done
  printf -v "$1" '%s' "$a"; }

# ------------------------------------------------------ Pi + screen check
DETECT_JSON=$(python3 "$SRC_DIR/app/screen.py" --json 2>/dev/null || echo '{}')
dget(){ python3 -c 'import json,sys
d=json.loads(sys.argv[1] or "{}"); v=d
for k in sys.argv[2].split("."):
    v = (v or {}).get(k) if isinstance(v, dict) else None
print("" if v is None else (str(v).lower() if isinstance(v, bool) else v))' "$DETECT_JSON" "$1"; }
PI_MODEL=$(dget pi.model); PI_SUPPORT=$(dget pi.support); PI_REASON=$(dget pi.reason)
IS_PI5=$(dget pi.is_pi5); IS_CM=$(dget pi.is_compute_module); HAS_DSI=$(dget pi.has_dsi)
SCREEN_FOUND=$(python3 -c 'import json,sys
d=json.loads(sys.argv[1] or "{}"); s=d.get("screen")
if s: print(s["description"] + (", touch" if s["touch"] else ", no touch detected") + " on " + s["connector"])' "$DETECT_JSON")

if [[ "${SMARTLOCKER_UPDATE:-0}" != 1 ]]; then
  printf '\n  This Pi: %s\n' "${PI_MODEL:-unknown}"
  if [[ "$PI_SUPPORT" == "unsupported" && $FORCE == 0 ]]; then
    printf '\n  \033[1;31mSorry, this Pi isn'"'"'t supported.\033[0m %s\n' "$PI_REASON"
    echo "  (To try anyway, run the installer with --force.)"
    exit 1
  fi
  if [[ "$PI_SUPPORT" == "limited" ]]; then
    printf '\n  \033[1;33mNote:\033[0m %s\n' "$PI_REASON"
    if [[ $UNATTENDED == 0 ]] && ! ask_yn "Continue anyway?" Y; then echo "Cancelled. Nothing was changed."; exit 0; fi
  fi
fi

# Screen choice -> what (if anything) to add to config.txt
SCREEN_KIND="detected"; SCREEN_LABEL="${SCREEN_FOUND:-not detected}"; SCREEN_OVERLAY=""
dsi_port_suffix(){   # Pi 5 and Compute Modules have two DSI connectors
  if [[ "$IS_PI5" == "true" || "$IS_CM" == "true" ]]; then
    echo "    Which connector is the ribbon cable plugged into?" >&2
    echo "      1) CAM/DISP 1 (or DISP1)" >&2
    echo "      2) CAM/DISP 0 (or DISP0)" >&2
    local p; ask p "Connector" "1"
    [[ "$p" == 2 ]] && echo ",dsi0"
  fi
}
choose_screen(){
  echo
  echo "  Which screen are you using?"
  echo "    1) Raspberry Pi Touch Display (the original 7\", 800x480)"
  echo "    2) Raspberry Pi Touch Display 2, 7\""
  echo "    3) Raspberry Pi Touch Display 2, 5\""
  echo "    4) HDMI screen (touch or mouse)"
  echo "    5) Another DSI (ribbon cable) screen: I'll type its overlay line"
  echo "    6) No screen: use the web console only"
  local c
  while true; do
    ask c "Choose 1-6" ""
    case "$c" in
      1) SCREEN_KIND=td1;   SCREEN_LABEL='Raspberry Pi Touch Display (7")'
         SCREEN_OVERLAY="dtoverlay=vc4-kms-dsi-7inch$(dsi_port_suffix)"; break ;;
      2) SCREEN_KIND=td2-7; SCREEN_LABEL='Raspberry Pi Touch Display 2 (7")'
         SCREEN_OVERLAY="dtoverlay=vc4-kms-dsi-ili9881-7inch$(dsi_port_suffix)"; break ;;
      3) SCREEN_KIND=td2-5; SCREEN_LABEL='Raspberry Pi Touch Display 2 (5")'
         SCREEN_OVERLAY="dtoverlay=vc4-kms-dsi-ili9881-5inch$(dsi_port_suffix)"; break ;;
      4) SCREEN_KIND=hdmi;  SCREEN_LABEL="HDMI screen"; break ;;
      5) SCREEN_KIND=dsi-other; SCREEN_LABEL="Other DSI screen"
         echo "    Type the dtoverlay line from your screen's instructions, e.g. dtoverlay=vc4-kms-dsi-waveshare-panel,7_0_inch"
         while true; do
           local o; ask o "Overlay line" ""
           [[ "$o" != dtoverlay=* && -n "$o" ]] && o="dtoverlay=$o"
           if [[ "$o" =~ ^dtoverlay=[A-Za-z0-9_.-]+(,[A-Za-z0-9_.=-]+)*$ ]]; then SCREEN_OVERLAY="$o"; break; fi
           echo "    That doesn't look like an overlay line. Try again."
         done
         break ;;
      6) SCREEN_KIND=none;  SCREEN_LABEL="No screen (web console only)"; break ;;
      *) echo "    Please type a number from 1 to 6." ;;
    esac
  done
}

# Staff card reader -> how the Pi's pins are set up
CARD_READER=$(grep -E '^LOCKER_CARD_READER=' "$ENV_FILE" 2>/dev/null | cut -d= -f2 || true)
reader_label(){ case "$1" in
  i2c) echo "PN532 module on the I2C pins" ;; serial) echo "PN532 module on the serial pins" ;;
  usb) echo "USB card reader" ;; none) echo "none for now" ;; *) echo "not chosen" ;; esac; }
choose_reader(){
  echo
  echo "  Which staff card reader are you using?"
  echo "    1) PN532 module on the Pi's I2C pins (mode switch: 1 ON, 2 OFF)"
  echo "    2) PN532 module on the Pi's serial pins (mode switch: both OFF)"
  echo "    3) USB card reader (types the card number like a keyboard)"
  echo "    4) None for now"
  echo "  Wiring drawings: https://github.com/Zouljiin/Smart-Locker-Kiosk/tree/main/docs/wiring"
  local c
  while true; do
    ask c "Choose 1-4" "1"
    case "$c" in
      1) CARD_READER=i2c; break ;;
      2) if [[ "$IS_PI5" != "true" ]]; then
           printf '    \033[1;33mWarning:\033[0m serial turns off Bluetooth on this Pi. The serial pins need the\n'
           echo   "    serial port Bluetooth normally uses. It also turns off the serial login console."
           echo   "    The kiosk doesn't use either. Choosing another reader later turns them back on."
           ask_yn "Use serial and turn off Bluetooth?" N || continue
         fi
         CARD_READER=serial; break ;;
      3) CARD_READER=usb; break ;;
      4) CARD_READER=none; break ;;
      *) echo "    Please type a number from 1 to 4." ;;
    esac
  done
}

EXISTING=0
if [[ -f "$DATA_DIR/locker.db" ]] && grep -q admin_pw_hash "$DATA_DIR/locker.db" 2>/dev/null; then EXISTING=1; fi

SET_NAME=""; SET_HOST=""; SET_PW=""; SET_SIM=""; SET_EMAIL=0
if [[ $UNATTENDED == 0 ]]; then
  printf '\n\033[1mSmart Locker Kiosk setup\033[0m\n'
  if [[ $EXISTING == 1 ]] && ask_yn "It's already installed here. Update it and keep all your settings?" Y; then
    echo "  OK, updating and keeping your settings."
    [[ -z "$CARD_READER" ]] && choose_reader
  else
    echo "  A few questions, then the install runs on its own (about 10 minutes)."
    echo
    ask SET_NAME "Business name for the kiosk screen" "Smart Lockers"
    # Only ask for a network name if the Pi still has a factory default one.
    case "$(hostname | tr 'A-Z' 'a-z')" in
      raspberrypi|ubuntu|localhost|debian|"")
        echo
        echo "  This Pi still has the default network name '$(hostname)'. Choose a new one."
        echo "  (Letters, numbers and hyphens; up to 63 characters; can't start or end with a hyphen.)"
        while true; do
          ask SET_HOST "Network name" "lockers"
          if [[ "$SET_HOST" =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$ ]] && [[ ! "$SET_HOST" =~ ^[0-9]+$ ]]; then
            break
          fi
          echo "    '$SET_HOST' isn't a valid network name. Try again."
        done
        ;;
    esac
    echo
    if [[ -n "$SCREEN_FOUND" ]]; then
      echo "  Screen found: $SCREEN_FOUND"
      if ! ask_yn "Is that right?" Y; then choose_screen; fi
    else
      echo "  No screen was detected. (It may be off or unplugged, or need a driver.)"
      choose_screen
    fi
    choose_reader
    echo
    echo "  Choose a password for the web console."
    ask_secret SET_PW "Web console password"
    echo
    echo "  Are your locker modules connected yet? If not, the system starts in demo mode"
    echo "  with 5 virtual lockers. You can switch modes later in the web console."
    if ask_yn "Locker modules connected?" N; then
      SET_SIM=0
    else
      SET_SIM=1
    fi
    echo
    echo "  The monthly log can be emailed to you. You can also set this up later in the web console."
    if ask_yn "Set up the monthly email now?" N; then
      SET_EMAIL=1
      ask EMAIL_TO "Send to (separate several addresses with commas)" ""
      ask SMTP_HOST "Mail server" "smtp.gmail.com"
      ask SMTP_PORT "Port" "587"
      ask SMTP_USER "Mail username (usually your email address)" ""
      read -r -s -p "  Mail password (for Gmail, an App Password): " SMTP_PASS; echo
    fi
    echo
    echo "  Ready to install:"
    echo "    Business name:  $SET_NAME"
    [[ -n "$SET_HOST" ]] && echo "    Network name:   $SET_HOST"
    echo "    Screen:         $SCREEN_LABEL"
    echo "    Card reader:    $(reader_label "$CARD_READER")"
    echo "    Lockers:        $([[ $SET_SIM == 1 ]] && echo "demo mode (5 virtual lockers)" || echo "real locker modules")"
    echo "    Monthly email:  $([[ $SET_EMAIL == 1 ]] && echo "to $EMAIL_TO" || echo "set up later")"
    ask_yn "Install now?" Y || { echo "Cancelled. Nothing was changed."; exit 0; }
  fi
fi

say "Installing system packages"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip rsync curl unzip polkitd || \
  DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip rsync curl unzip policykit-1

if [[ -n "$SET_HOST" && "${SET_HOST,,}" == "$(hostname | tr 'A-Z' 'a-z')" ]]; then SET_HOST="$(hostname)"; fi
if [[ -n "$SET_HOST" && "$SET_HOST" != "$(hostname)" ]]; then
  say "Naming this Pi '$SET_HOST' on the network"
  if command -v raspi-config >/dev/null; then
    raspi-config nonint do_hostname "$SET_HOST"
  else
    OLD_HOST=$(hostname)
    hostnamectl set-hostname "$SET_HOST"
    sed -i "s/\b$OLD_HOST\b/$SET_HOST/g" /etc/hosts
    grep -q "127.0.1.1" /etc/hosts || echo "127.0.1.1 $SET_HOST" >> /etc/hosts
  fi
  NEED_REBOOT=1
fi
DEBIAN_FRONTEND=noninteractive apt-get install -y avahi-daemon >/dev/null 2>&1 || true   # NAME.local

say "Creating the 'locker' service user"
id locker &>/dev/null || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin locker
usermod -aG dialout locker          # access to USB serial (locker modules)

# Version 0.5.0 set up serial without asking (turning off Bluetooth and the serial
# console). If that happened and no reader was ever chosen, remember to undo it.
BOOT=/boot/firmware; [[ -d "$BOOT" ]] || BOOT=/boot
SERIAL_MARK="$DATA_DIR/serial-reader-changes"
if [[ -z "$CARD_READER" && -f "$BOOT/config.txt" ]] && \
   sed -n '/# >>> smartlocker card reader/,/# <<< smartlocker card reader/p' "$BOOT/config.txt" | grep -q 'enable_uart=1'; then
  mkdir -p "$DATA_DIR"
  touch "$SERIAL_MARK.bluetooth"
  [[ -f "$BOOT/cmdline.txt" ]] && ! grep -q 'console=serial0' "$BOOT/cmdline.txt" && echo "console=serial0,115200" > "$SERIAL_MARK.console"
fi
# Earlier versions always set up I2C, so that's the choice when none was made.
[[ "$CARD_READER" =~ ^(i2c|serial|usb|none)$ ]] || CARD_READER=i2c
say "Card reader: $(reader_label "$CARD_READER")"
usermod -aG dialout locker
getent group i2c >/dev/null || groupadd --system i2c
usermod -aG i2c locker
mkdir -p "$DATA_DIR"
READER_LINES=""
case "$CARD_READER" in
  i2c) READER_LINES="dtparam=i2c_arm=on" ;;
  serial)
    # Pi 5: the header's serial pins are uart0. Older Pis: the header needs the
    # main UART, which Bluetooth uses, so Bluetooth is turned off.
    if grep -q "Raspberry Pi 5" /proc/device-tree/model 2>/dev/null; then READER_LINES=$'enable_uart=1\ndtparam=uart0=on'
    else READER_LINES=$'enable_uart=1\ndtoverlay=disable-bt'; fi ;;
esac
if [[ -f "$BOOT/config.txt" ]]; then
  BEFORE=$(cat "$BOOT/config.txt")
  python3 - "$BOOT/config.txt" "$READER_LINES" <<'PY'
import re, sys
path, lines = sys.argv[1], sys.argv[2]
text = open(path).read()
text = re.sub(r"\n?\[all\]\n# I2C for the PN532 staff card reader \(added by smartlocker\)\ndtparam=i2c_arm=on\n", "\n", text)
text = re.sub(r"\n?# >>> smartlocker card reader.*?# <<< smartlocker card reader\n", "\n", text, flags=re.S)
text = text.rstrip("\n") + "\n"
if lines:
    text += ("\n# >>> smartlocker card reader (managed by the locker installer)\n[all]\n"
             + lines + "\n# <<< smartlocker card reader\n")
open(path, "w").write(text)
PY
  if [[ "$BEFORE" != "$(cat "$BOOT/config.txt")" ]]; then
    printf '%s\n' "$BEFORE" > "$BOOT/config.txt.bak.$(date +%s)"; NEED_REBOOT=1
  fi
fi
if [[ "$CARD_READER" == serial ]]; then
  # The serial pins must not run a login console, and Bluetooth must let go of them.
  if [[ -f "$BOOT/cmdline.txt" ]] && grep -qE 'console=(serial0|ttyAMA0|ttyS0),[0-9]+' "$BOOT/cmdline.txt"; then
    grep -oE 'console=(serial0|ttyAMA0|ttyS0),[0-9]+' "$BOOT/cmdline.txt" | head -1 > "$SERIAL_MARK.console"
    cp -a "$BOOT/cmdline.txt" "$BOOT/cmdline.txt.bak.$(date +%s)"
    sed -i -E 's/[[:space:]]*console=(serial0|ttyAMA0|ttyS0),[0-9]+//g; s/^[[:space:]]+//' "$BOOT/cmdline.txt"
    NEED_REBOOT=1
  fi
  if systemctl is-enabled hciuart.service >/dev/null 2>&1; then
    systemctl disable --now hciuart.service >/dev/null 2>&1 || true; touch "$SERIAL_MARK.bluetooth"
  fi
else
  # Not serial (any more): undo what choosing serial turned off.
  if [[ -f "$SERIAL_MARK.console" && -f "$BOOT/cmdline.txt" ]]; then
    CONSOLE=$(cat "$SERIAL_MARK.console")
    grep -q "$CONSOLE" "$BOOT/cmdline.txt" || sed -i "1s/^/$CONSOLE /" "$BOOT/cmdline.txt"
    rm -f "$SERIAL_MARK.console"; NEED_REBOOT=1
  fi
  if [[ -f "$SERIAL_MARK.bluetooth" ]]; then
    systemctl enable hciuart.service >/dev/null 2>&1 || true; rm -f "$SERIAL_MARK.bluetooth"; NEED_REBOOT=1
  fi
fi
if [[ "$CARD_READER" == i2c ]]; then
  echo 'KERNEL=="i2c-[0-9]*", GROUP="i2c", MODE="0660"' > /etc/udev/rules.d/60-smartlocker-i2c.rules
  echo i2c-dev > /etc/modules-load.d/smartlocker-i2c.conf
  command -v dtparam >/dev/null && dtparam i2c_arm=on 2>/dev/null || true
  modprobe i2c-dev 2>/dev/null || true
  udevadm control --reload 2>/dev/null || true; udevadm trigger --subsystem-match=i2c-dev 2>/dev/null || true
fi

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
# Demo mode is switched on/off on the admin page (Settings -> Demo mode).
# LOCKER_SIM=1 forces it on and is meant for development only.
LOCKER_SIM=0
# Where updates come from (GitHub owner/repo). Leave as-is unless you run your own fork.
LOCKER_UPDATE_REPO=Zouljiin/Smart-Locker-Kiosk
EOF
fi
grep -q '^LOCKER_CARD_READER=' "$ENV_FILE" && sed -i "s|^LOCKER_CARD_READER=.*|LOCKER_CARD_READER=$CARD_READER|" "$ENV_FILE" \
  || printf '\n# Staff card reader chosen at install (i2c, serial, usb, none). Run the installer again to change it.\nLOCKER_CARD_READER=%s\n' "$CARD_READER" >> "$ENV_FILE"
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

app_cli(){ ( set -a; source "$ENV_FILE"; set +a; cd "$APP_DIR"; sudo -E -u locker "$APP_DIR/.venv/bin/python" -m app.cli "$@" ); }
if [[ "$SET_SIM" == 1 ]]; then sudo -u locker touch "$DATA_DIR/demo-mode"; fi
if [[ -n "$SET_PW" || -n "$SET_NAME" || $SET_EMAIL == 1 ]]; then
  say "Saving your settings"
  [[ -n "$SET_NAME" ]] && app_cli set-setting business_name "$SET_NAME" >/dev/null
  [[ -n "$SET_PW" ]] && SMARTLOCKER_NEW_PASSWORD="$SET_PW" app_cli set-password
  if [[ $SET_EMAIL == 1 ]]; then
    app_cli set-setting report_to "$EMAIL_TO" >/dev/null
    app_cli set-setting smtp_host "$SMTP_HOST" >/dev/null
    app_cli set-setting smtp_port "$SMTP_PORT" >/dev/null
    app_cli set-setting smtp_security "$([[ $SMTP_PORT == 465 ]] && echo ssl || echo starttls)" >/dev/null
    app_cli set-setting smtp_user "$SMTP_USER" >/dev/null
    app_cli set-setting smtp_password "$SMTP_PASS" >/dev/null
    app_cli set-setting monthly_report_enabled 1 >/dev/null
  fi
  unset SET_PW SMTP_PASS
fi
systemctl enable smartlocker.service
systemctl restart smartlocker.service

. /etc/os-release
if [[ "$SCREEN_KIND" == "none" ]]; then
  say "No screen: skipping the kiosk display (the web console works as usual)"
  systemctl disable --now smartlocker-cage.service 2>/dev/null || true
  systemctl disable smartlocker-kiosk.service 2>/dev/null || true
elif [[ "${ID:-}" == "ubuntu" ]]; then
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
  DEBIAN_FRONTEND=noninteractive apt-get install -y fonts-inter >/dev/null 2>&1 || true   # kiosk font
  DEBIAN_FRONTEND=noninteractive apt-get install -y chromium || \
    DEBIAN_FRONTEND=noninteractive apt-get install -y chromium-browser
  CHROMIUM="$(command -v chromium || command -v chromium-browser)"
  python3 "$APP_DIR/scripts/make-blank-cursor.py" /usr/share/smartlocker/cursors/default >/dev/null
  python3 "$APP_DIR/scripts/make-blank-cursor.py" /usr/share/icons/smartlocker-blank >/dev/null
  id kiosk &>/dev/null || useradd --create-home --shell /usr/sbin/nologin kiosk
  usermod -aG video,render,input kiosk
  sed "s#@CHROMIUM@#$CHROMIUM#; s#@URL@#$KIOSK_URL#" "$APP_DIR/systemd/smartlocker-cage.service" \
    > /etc/systemd/system/smartlocker-cage.service
  systemctl daemon-reload
  # The touchscreen belongs to the kiosk: boot to console instead of a desktop, free tty1.
  systemctl set-default multi-user.target
  systemctl disable getty@tty1.service 2>/dev/null || true
  systemctl enable smartlocker-cage.service
  if systemctl is-active --quiet smartlocker-cage.service; then
    systemctl restart smartlocker-cage.service    # apply new kiosk settings now
  else
    NEED_REBOOT=1
  fi
fi

say "Allowing staff maintenance actions (exit kiosk, reboot, shut down)"
install -m 644 "$APP_DIR/systemd/50-smartlocker.rules" /etc/polkit-1/rules.d/50-smartlocker.rules
systemctl reload polkit 2>/dev/null || systemctl restart polkit 2>/dev/null || true

if [[ "${SMARTLOCKER_UPDATE:-0}" != 1 ]]; then
  CONFIG=/boot/firmware/config.txt; [[ -f "$CONFIG" ]] || CONFIG=/boot/config.txt
  # A confirmed, detected screen is already working: leave its settings exactly as they are.
  if [[ -f "$CONFIG" && "$SCREEN_KIND" != "detected" ]]; then
    # Replace anything an earlier run of this installer added with the new choice (if any).
    BEFORE=$(cat "$CONFIG")
    python3 - "$CONFIG" "$SCREEN_OVERLAY" <<'PY'
import re, sys
path, overlay = sys.argv[1], sys.argv[2]
text = open(path).read()
text = re.sub(r'\n?# Official Raspberry Pi 7" touchscreen \(added by smartlocker\)\n\[all\]\ndtoverlay=vc4-kms-dsi-7inch\n', "\n", text)
text = re.sub(r"\n?# >>> smartlocker display.*?# <<< smartlocker display\n", "\n", text, flags=re.S)
text = text.rstrip("\n") + "\n"
if overlay:
    text += ("\n# >>> smartlocker display (managed by the locker installer)\n[all]\n"
             + overlay + "\n# <<< smartlocker display\n")
open(path, "w").write(text)
PY
    if [[ "$BEFORE" != "$(cat "$CONFIG")" ]]; then
      printf '%s\n' "$BEFORE" > "$CONFIG.bak.$(date +%s)"
      say "Screen: $SCREEN_LABEL${SCREEN_OVERLAY:+ ($SCREEN_OVERLAY added to $CONFIG)}"
      NEED_REBOOT=1
    fi
  fi
  grep -q '^LOCKER_SCREEN=' "$ENV_FILE" && sed -i "s|^LOCKER_SCREEN=.*|LOCKER_SCREEN=$SCREEN_KIND|" "$ENV_FILE" \
    || printf '\n# Screen chosen at install (detected, td1, td2-7, td2-5, hdmi, dsi-other, none)\nLOCKER_SCREEN=%s\n' "$SCREEN_KIND" >> "$ENV_FILE"
fi

if [[ "${SMARTLOCKER_UPDATE:-0}" == 1 ]]; then exit 0; fi   # running from the updater

say "Done"
PORT_NOW=$(grep -E '^LOCKER_PORT=' "$ENV_FILE" | cut -d= -f2); PORT_NOW=${PORT_NOW:-8000}
HOSTNAME_NOW="${SET_HOST:-$(hostname)}"
IPS=$(hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9]+\.' || true)
printf '\n\033[1mSmart Locker Kiosk is installed.\033[0m\n\n'
echo "  Web console (open in a browser on any computer or phone on this network):"
printf '    \033[1mhttp://%s.local:%s/admin\033[0m\n' "$HOSTNAME_NOW" "$PORT_NOW"
for ip in $IPS; do printf '    \033[1mhttp://%s:%s/admin\033[0m\n' "$ip" "$PORT_NOW"; done
if [[ -n "$SET_HOST" && "${NEED_REBOOT:-0}" == 1 && "$SET_HOST" != "$(cat /proc/sys/kernel/hostname 2>/dev/null)" ]]; then
  echo "    (the $HOSTNAME_NOW.local address starts working after the reboot; the IP address works now)"
fi
[[ -n "$IPS" ]] || echo "    (no network address found yet; check the Pi's network connection)"
echo
echo "  Touchscreen: shows the locker kiosk after a reboot."
if ! app_cli has-password >/dev/null 2>&1; then
  echo
  echo "  Next: set the web console password:   sudo smartlocker set-password"
fi
if [[ -f "$DATA_DIR/demo-mode" ]]; then
  echo
  echo "  Demo mode is on. Drive the 5 virtual lockers at:"
  printf '    http://%s.local:%s/sim\n' "$HOSTNAME_NOW" "$PORT_NOW"
  for ip in $IPS; do printf '    http://%s:%s/sim\n' "$ip" "$PORT_NOW"; done
  echo "  When your real lockers are connected, switch it off in the web console (Settings -> Demo mode)."
fi
echo
echo "  Staff cards: tap a new card on the kiosk, then add it in the web console (Staff cards)."
if [[ "${NEED_REBOOT:-0}" == 1 ]]; then
  echo
  if [[ $UNATTENDED == 0 ]] && ask_yn "Reboot now to start the kiosk?" Y; then
    echo "Rebooting…"; sleep 2; reboot
  else
    echo "Reboot when you're ready:  sudo reboot"
  fi
fi
