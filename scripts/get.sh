#!/usr/bin/env bash
# One-line installer for Smart Locker Kiosk:
#
#   curl -fsSL https://raw.githubusercontent.com/Zouljiin/Smart-Locker-Kiosk/main/scripts/get.sh | sudo bash
#
# Downloads the latest release, verifies its checksum, and starts the guided
# installer, which asks a few questions and then runs on its own.
set -euo pipefail

REPO="${SMARTLOCKER_REPO:-Zouljiin/Smart-Locker-Kiosk}"
BASE="https://github.com/$REPO/releases/latest/download"

if [[ $EUID -ne 0 ]]; then
  echo "Please run with sudo:"
  echo "  curl -fsSL https://raw.githubusercontent.com/$REPO/main/scripts/get.sh | sudo bash"
  exit 1
fi

echo "==> Downloading the latest Smart Locker Kiosk release"
command -v unzip >/dev/null || { apt-get update -qq && apt-get install -y -qq unzip; }
WORK=$(mktemp -d /tmp/smartlocker-get.XXXXXX)
trap 'rm -rf "$WORK"' EXIT
curl -fsSL "$BASE/smartlocker.zip" -o "$WORK/smartlocker.zip" || {
  echo "Couldn't download the release. Check the Pi's internet connection, and that"
  echo "https://github.com/$REPO/releases has a published release."
  exit 1
}
curl -fsSL "$BASE/smartlocker.zip.sha256" -o "$WORK/smartlocker.zip.sha256"

echo "==> Verifying the download"
EXPECTED=$(awk '{print $1}' "$WORK/smartlocker.zip.sha256")
ACTUAL=$(sha256sum "$WORK/smartlocker.zip" | awk '{print $1}')
if [[ -z "$EXPECTED" || "$EXPECTED" != "$ACTUAL" ]]; then
  echo "The download didn't pass its checksum. Nothing was installed. Please try again."
  exit 1
fi
unzip -q "$WORK/smartlocker.zip" -d "$WORK"

# The script itself arrives through a pipe, so give the installer the keyboard.
if [[ -r /dev/tty ]]; then
  bash "$WORK/smartlocker/scripts/install.sh" "$@" < /dev/tty
else
  bash "$WORK/smartlocker/scripts/install.sh" --unattended "$@"
fi
