# Changelog

## 0.6.1

- The web console link and QR code are shown on the kiosk's staff screen only; they're removed from the web console's Settings page

## 0.6.0

- **Locker firmware for the D1 mini (ESP8266), version 1.0.0:** drives the lock (on D2, a short pulse only, never held on), reads the door switch (D1) and the scale (HX711 on D5/D6), blinks its LED to identify itself, and keeps Wi-Fi off. Wiring: drawing LOCKER-02.
- **Install locker firmware from the Modules page:** the kiosk asks the board what chip it is, picks the matching firmware, and refuses a board it has no firmware for. Staff still confirm every install.
- **Scale calibration:** a locker's More… menu has "Calibrate the scale…": put a known weight in the zeroed locker and enter its weight
- **Door-sensor flip:** if a door shows open when it's shut, flip it from the locker's More… menu; the module remembers it
- **Web console link and QR code:** the kiosk's staff screen shows the console's full address with a QR code (tap to enlarge) to open it on a phone; the admin Settings page shows the same
- Wiring drawing LOCKER-02 now matches the common dual-MOSFET trigger module (VIN±/VOUT±, TRIG/PWM)

## 0.5.1

- **Installer asks which staff card reader you use:** PN532 on I²C, PN532 on serial, USB, or none. It sets up only what that reader needs. Updates keep your choice; run the installer again to change it.
- **Serial warns first:** on a Pi 3 or 4 it explains that serial turns off Bluetooth and the serial login console, and asks before going ahead
- **Switching away from serial turns Bluetooth and the serial console back on**
- Fix: 0.5.0 set up serial and turned off Bluetooth without asking. Updating to 0.5.1 undoes that and uses I²C, unless you choose serial in the installer.
- Staff cards shows the chosen reader, including USB and "none"
- Wiring: I²C is drawing KIOSK-01 again; serial is KIOSK-03

## 0.5.0

- **PN532 on serial (recommended):** the app now finds a PN532 on the Pi's serial pins (both mode switches OFF) as well as on I²C, by itself. Serial works over longer wires and avoids an I²C timing quirk on some Pis.
- **Installer sets up the serial port:** turns it on, turns off the serial login console, and on Pis before the Pi 5 turns off Bluetooth, which otherwise holds the serial port the header pins need. Restart the Pi once after updating.
- Staff cards shows how the reader is connected (serial or I²C)
- Wiring: serial is now drawing KIOSK-01; I²C moved to KIOSK-03

## 0.4.3

- **`sudo smartlocker update`:** updates from the terminal and shows each step as it runs, a "still working" line every 20 seconds, and the result at the end
- Updates show each installer step in the log instead of going quiet during the install
- The update health check uses the configured web port

## 0.4.2

- **Demo mode now shares the admin password, settings, branding and staff cards with the real system.** Only the lockers and their history are separate.
- Fix: if demo mode was chosen during install, the installer saved the password, business name and email settings into the demo data only, so switching to real lockers locked you out. Updating recovers them automatically, along with any staff cards added in demo mode.

## 0.4.1

- Fix: the PN532 card reader was switched off in demo mode. It now works in demo mode too.

## 0.4.0

- **PN532 staff card reader:** wire a PN532 NFC module to the Pi's I²C pins (drawing in `docs/wiring`) and staff can tap cards on it. USB keyboard-style readers still work.
- **Installer turns on I²C** and gives the app access to it. After updating, restart the Pi once so the reader is found.
- **Staff cards tab shows the reader's status:** found (with firmware version), not found (check wiring and the mode switch), or I²C off (restart needed)
- Card numbers are matched without regard to upper or lower case
- Wiring drawings for both kinds of staff card reader

## 0.3.0

Support for more Raspberry Pis and screens.

- **Installer checks the Pi model:** stops on Pis too old for a modern browser (Pi 1, Pi 2, Zero, Zero W) and warns on 512 MB models (Pi 3A+, Zero 2 W)
- **Installer detects the screen and asks you to confirm.** If you answer no, or nothing is found, you pick from:
  - Touch Display (7")
  - Touch Display 2 (5" or 7")
  - HDMI
  - another DSI screen (you type its overlay line)
  - no screen

  Pi 5 and Compute Modules also get a connector question. Display settings are only changed for a manual choice, in a marked block of `config.txt`.
  - Fix: earlier versions turned on the original 7" display driver whenever no DSI screen was found, which was wrong for HDMI screens and the Touch Display 2
- **"No screen" option:** web console only, with no kiosk installed
- **Kiosk scales to any resolution,** landscape or portrait, with a portrait layout (stacked buttons, keypad below)
- **Settings → Screen:**
  - shows the detected Pi, screen and touch input
  - rotation (0/90/180/270) with touch that follows it
  - an optional screen saver
  - an optional mouse pointer
- **README:** compatibility tables, and a GitHub form for compatibility reports

## 0.2.3

- Web console: "Drop-offs & pickups" and "History" are combined into one **Activity** tab, with a switch between Drop-offs & pickups and All activity, a period selector (today to a year), totals, highlighted problems, and a CSV download that follows the current view. Every event now has a readable name.
- Branding has its own tab

## 0.2.2

- Fix: mouse pointer still visible on some setups. The kiosk now never shows a pointer, and the screen software's default cursor theme is replaced with an invisible one
- Start screen: logo 50% larger; date shown under the clock
- Editable start-screen text (Settings → Branding): the greeting and the second line each wrap onto up to 2 lines; a two-line greeting is shown a size smaller; leave the second line empty to hide it

## 0.2.1

- Light and dark themes for the kiosk and web console, with an Automatic mode that switches by time of day (light hours are set in Settings → Branding)
- Branded / Default switch: Default shows the standard look and business name; your saved logo and colors are kept for when you switch back
- Optional second logo for the light theme (for logos with light-colored text)
- Fix: the dongle explanation was hard to read in some themes

## 0.2.0

- Branding (web console → Settings → Branding):
  - upload a logo (PNG, JPG or WebP) to show in the kiosk's top-left instead of the business name
  - primary and secondary colors theme the kiosk and the web console; button text switches light/dark automatically for readability
  - live kiosk preview
- Kiosk start screen: large bold 12-hour clock, nicer font (Inter), and a setting to hide the "Staff: tap your card" line

## 0.1.9

- "Did you forget something?": if a customer shuts the door within 60 seconds of a pickup with something still inside, the locker pops open again (once) and the kiosk shows the locker number with a reminder to take all their items. Closed later than that, it stays locked as Pickup with the same PIN, so nothing is left standing open.

## 0.1.8

- A locker isn't reset until its scale reads empty: if a customer closes the door with something still inside after pickup, it stays Pickup with the same PIN (so they can come back for it) and the card shows a note
- Pickup cards say "PIN: none set" (or "not viewable" for PINs from before v0.1.5) with a pointer to New PIN, instead of showing nothing
- Browsers always load the latest web console and kiosk pages after an update (no stale cached copy)

## 0.1.7

- Locker details are in a fixed order on every card: Door · Weight and Updated always come first, in the same place; status-specific lines (Why, Drop-off ref, Customer, Ticket, PIN) follow below. Same order in kiosk staff mode.

## 0.1.6

- Locker cards in the web console have a fixed first row (Open door · Set status · More…) that never moves; buttons that can't be used are greyed out. The status-specific action (Load device, Open & retrieve, New PIN, Update firmware) sits on its own row below, and buttons line up across all cards.

## 0.1.5

- The customer's PIN shows on the locker's Pickup card in the web console (stored encrypted with the Pi's own key; the kiosk still checks PINs against a hash). PINs created before this version show "not viewable"; use New PIN to replace them.

## 0.1.4

- "Ready" is now called "Pickup" everywhere it's shown
- Lockers in Attention show why (for example "Door left open during a drop-off"), in the web console and in kiosk staff mode
- Demo mode auto-play: a virtual customer puts the device in or takes it out and closes the door, so demo drop-offs and pickups finish by themselves (on by default; switch off under Settings → Demo mode)

## 0.1.3

- Kiosk: no mouse pointer on the touchscreen (invisible cursor theme, and taps never reveal it)
- Faster on a Pi 3B: one shared database connection, settings kept in memory, no background database work when no locker is in use
- Kiosk browser tuned for low-memory Pis (GPU drawing, fewer background processes); updates apply it without a reboot
- Taps respond immediately (no double-tap delay)

## 0.1.2

- Installer only asks for a network name if the Pi still has a factory default name (like `raspberrypi`), and checks it against hostname rules
- Shorter, clearer setup questions
- Install finishes by listing the web console addresses (network name and IP address, with port)

## 0.1.1

- One-command guided install: `curl -fsSL https://raw.githubusercontent.com/Zouljiin/Smart-Locker-Kiosk/main/scripts/get.sh | sudo bash`
- Install finishes by listing the web console addresses (network name and IP address, with port)
- Demo mode switch on the admin page (5 virtual lockers, separate demo data) and a DEMO MODE tag on the kiosk
- Update notice shows locker firmware changes and warns about breaking changes before installing
- Locker firmware ships with kiosk releases but is only applied when staff choose to

## 0.1.0

First release.

- Touchscreen kiosk: PIN pickup; drop-off by device type with instructions, locker switching, and next-size-up when full
- Staff mode by RFID card: load repaired devices (generates PIN), retrieve drop-offs, open lockers, new PINs, activity log, maintenance (exit/restart kiosk, reboot, shut down)
- Web admin: lockers, drop-off & pickup log with CSV download, module setup and firmware flashing, staff cards, settings
- Monthly emailed log; 90-day log retention
- Software updates from GitHub Releases with checksum verification and automatic rollback; updates the kiosk only
- Update notice says whether a release carries locker firmware and whether it's a breaking change; lockers on incompatible firmware are taken out of service until staff update them
- Raspberry Pi OS (Cage + Chromium) and Ubuntu Server (Ubuntu Frame) support
- Demo mode switchable from the admin page (5 virtual lockers, separate demo data) plus a locker simulator page
- One-command guided install: `curl -fsSL .../scripts/get.sh | sudo bash`
