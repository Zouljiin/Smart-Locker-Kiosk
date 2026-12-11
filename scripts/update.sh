#!/usr/bin/env bash
# Installs the latest Smart Locker release from GitHub. Run as root by the
# smartlocker-update service (started from the admin page), or by hand:
#   sudo smartlocker update        (shows progress)
# Steps: download -> verify SHA-256 -> back up current version -> install ->
# health check -> roll back automatically if the new version doesn't start.
set -uo pipefail

ENV_FILE=/etc/smartlocker.env
APP_DIR=/opt/smartlocker
PREV_DIR=/opt/smartlocker.prev
DATA_DIR=/var/lib/smartlocker
STATUS="$DATA_DIR/update-status.json"
WORK=$(mktemp -d /tmp/smartlocker-update.XXXXXX)
trap 'rm -rf "$WORK"' EXIT

set -a; source "$ENV_FILE"; set +a
REPO="${LOCKER_UPDATE_REPO:-}"
FROM=$(cd "$APP_DIR" && .venv/bin/python -c 'import app; print(app.__version__)' 2>/dev/null || echo "?")

status(){  # state, message
  printf '{"state":"%s","message":"%s","from":"%s","to":"%s","ts":%s}\n' \
    "$1" "$2" "$FROM" "${TO:-}" "$(date +%s)" > "$STATUS"
  chown locker:locker "$STATUS" 2>/dev/null || true
  echo "[update] $1: $2"
}
fail(){ status failed "$1"; exit 1; }

[[ -n "$REPO" ]] || fail "No update source set (LOCKER_UPDATE_REPO)"
status running "Checking GitHub"

API="https://api.github.com/repos/$REPO/releases/latest"
curl -fsSL -H "Accept: application/vnd.github+json" "$API" -o "$WORK/release.json" \
  || fail "Couldn't reach GitHub"
TO=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["tag_name"].lstrip("vV"))' "$WORK/release.json") \
  || fail "Couldn't read the release info"

BASE="https://github.com/$REPO/releases/download/v$TO"
status running "Downloading version $TO"
curl -fsSL "$BASE/smartlocker.zip" -o "$WORK/smartlocker.zip" || fail "Download failed"
curl -fsSL "$BASE/smartlocker.zip.sha256" -o "$WORK/smartlocker.zip.sha256" || fail "Checksum file missing from release"

status running "Verifying download"
EXPECTED=$(awk '{print $1}' "$WORK/smartlocker.zip.sha256")
ACTUAL=$(sha256sum "$WORK/smartlocker.zip" | awk '{print $1}')
[[ -n "$EXPECTED" && "$EXPECTED" == "$ACTUAL" ]] || fail "Checksum didn't match; update not installed"

command -v unzip >/dev/null || apt-get install -y unzip >/dev/null
unzip -q "$WORK/smartlocker.zip" -d "$WORK/new" || fail "Couldn't unpack the update"
[[ -x "$WORK/new/smartlocker/scripts/install.sh" ]] || fail "Update package is incomplete"

status running "Backing up the current version"
rm -rf "$PREV_DIR"
cp -a "$APP_DIR" "$PREV_DIR"
cp -a "$DATA_DIR/locker.db" "$DATA_DIR/locker.db.pre-update" 2>/dev/null || true

status running "Installing version $TO"
# Show each installer step ("==> ...") as it starts; keep the full output for errors.
SMARTLOCKER_UPDATE=1 "$WORK/new/smartlocker/scripts/install.sh" 2>&1 | tee "$WORK/install.log" \
  | sed -u -n 's/\x1b\[[0-9;]*m//g; s/^==> \(.*\)/[update]   \1/p'
if [[ ${PIPESTATUS[0]} -ne 0 ]]; then
  ROLLBACK_REASON="installer failed"
else
  systemctl restart smartlocker
  status running "Starting version $TO"
  OK=0
  for _ in $(seq 1 90); do
    sleep 1
    curl -fs "http://localhost:${LOCKER_PORT:-8000}/api/kiosk/info" >/dev/null && { OK=1; break; }
  done
  [[ $OK == 1 ]] || ROLLBACK_REASON="new version didn't start"
fi

if [[ -n "${ROLLBACK_REASON:-}" ]]; then
  echo "--- installer output ---"; tail -40 "$WORK/install.log"
  status running "Problem ($ROLLBACK_REASON); restoring version $FROM"
  rm -rf "$APP_DIR"; cp -a "$PREV_DIR" "$APP_DIR"
  [[ -f "$DATA_DIR/locker.db.pre-update" ]] && cp -a "$DATA_DIR/locker.db.pre-update" "$DATA_DIR/locker.db"
  chown -R locker:locker "$DATA_DIR"
  systemctl restart smartlocker
  systemctl restart smartlocker-cage 2>/dev/null || systemctl restart snap.wpe-webkit-mir-kiosk.daemon 2>/dev/null || true
  status rolled_back "Update to $TO failed ($ROLLBACK_REASON). Still on version $FROM."
  exit 1
fi

systemctl restart smartlocker-cage 2>/dev/null || systemctl restart snap.wpe-webkit-mir-kiosk.daemon 2>/dev/null || true
status done "Updated to version $TO"
