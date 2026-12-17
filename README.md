# Smart Locker Kiosk

Self-service drop-off and pickup lockers for repair shops (computers, phones, printers and other devices).
Customers drop devices off and pick up finished repairs with a PIN, any time, without staff at the counter.
This is the host software. It runs on a Raspberry Pi (3B or newer) with the official 7" touchscreen,
under Raspberry Pi OS (Ubuntu Server also works).

## Features

**For customers (touchscreen kiosk)**
- **Pickup by PIN:** enter the PIN the shop sent by text or email, and the right locker opens
- **Drop-off by device type:** Laptop / Tablet / Phone, Desktop / All-in-One, or Oversized (gaming PC, printer, etc.)
- **Instructions before the locker opens**, with a confirm button:
  - leave the drop-off form inside, or the shop can't tell whose device it is
  - what to leave: laptop charger only; computer only for desktops; an AIO's power brick but not a standard cord
  - no dongles or accessories, with a short explanation and picture of what a dongle is
- **Switch lockers** if the device doesn't fit
- **Full lockers:** if every locker of a size is taken, the kiosk offers the next size up
- **Works on any screen size:** landscape or portrait, with rotation for screens mounted sideways and touch that follows it
- **Large touch targets**, and the kiosk returns to the start screen when idle
- **Optional screen saver** and mouse pointer
- **Large 12-hour clock with the date** on the start screen
- **Editable greeting** and second line on the start screen

**For staff (RFID card at the kiosk)**
- **Load a repaired device:** the locker opens, and a PIN for the customer is generated when the door closes
- **Retrieve drop-offs, open any locker, and generate new PINs**
- **Log:** drop-offs and pickups from the last 30 days, with problems highlighted
- **Maintenance:** exit kiosk, restart kiosk, reboot, shut down

**Web admin (any PC or phone on the shop network)**
- **Live locker status:** available, dropped off, pickup (with the customer's PIN), needs attention (with the reason), offline, needs firmware
- **Locker actions:** load, retrieve, open, new PIN, set status, zero the scale, enable or disable, resize
- **Activity log:** drop-offs and pickups, or all activity, for up to a year, with totals, highlighted problems and a CSV download
- **Monthly email:** last month's log goes out on the 1st as a spreadsheet; the log is kept for 90 days
- **Staff cards:** add one by tapping it on the kiosk; the reader's status is shown
- **Web console link and QR code** on the kiosk's staff screen and the admin Settings page: scan it to open the console on a phone
- **Locker modules:** auto-detect, one-click setup, blink an LED to identify, flash or update firmware (the board's chip is checked first)
- **Scale calibration and door-sensor flip** from the web console, saved in each locker module
- **Branding:** upload your logo (plus an optional light-theme version) and choose primary and secondary colors to theme the kiosk and web console, with a live preview; switch between Branded and Default at any time
- **Light and dark themes**, or Automatic switching by time of day, for both the kiosk and the web console
- **Settings:** business name, PIN length and lockout, weight threshold, timeouts, email, and whether the kiosk shows the staff-card hint

**Lockers and hardware**
- **Runs on any Raspberry Pi 3 or newer**, and the installer detects the Pi model and screen
- **One D1 mini (ESP8266) per locker** on a USB hub; adding a locker means plugging it in
- **Lockers recognized by chip ID**, so it doesn't matter which USB port they're in
- **Item detection by weight** (load cells): sees anything from a phone to a 50+ lb PC
- **Door switch monitoring**, which flags doors left open, empty drop-offs, and items left behind
- **No reset until empty:** a locker is never freed until its scale reads empty; if something is left after pickup, it stays assigned and the customer's PIN still opens it
- **Forgot something?** If a customer shuts the door right after pickup with something still inside, the door pops open again (once) and the screen tells them
- **Fail-secure locks:** devices stay locked through a power cut, and lockers in use are flagged on restart

**Security**
- **Customer actions work only at the touchscreen:** nobody on the network can open a locker or guess PINs
- **PIN protection:** PINs are stored hashed and encrypted, visible only to signed-in staff in the web console; the keypad locks after repeated wrong PINs
- **Staff access:** password for the admin page, RFID for staff mode
- **Limited permissions:** the app runs as its own unprivileged user and can do only what it needs on the system

**Updates**
- **Kiosk updates from GitHub Releases:** a daily check plus a **Check for updates** button; installs only when you click
- **Safe installs:** downloads are verified before installing, data is kept, and the previous version is restored automatically if the new one fails
- **Locker firmware is never updated automatically.** The update notice says which lockers need new firmware and warns about **breaking changes** that take lockers out of service until they're updated.

**For testing and development**
- **Demo mode:** switch the whole system to 5 virtual lockers and back from the admin page; same password, settings and staff cards in both modes; only the lockers and their history are separate
- **Locker simulator** page to open and close doors and load items in demo mode, plus optional **auto-play**: a virtual customer completes each drop-off and pickup by itself

## How it fits together

- **Touchscreen kiosk** (`/kiosk`): customers and staff use it at the lockers.
- **Web admin** (`/admin`): staff use it from any device on the shop network.
- **Locker modules:** one D1 mini (ESP8266) per locker drives the lock and reads the door switch and scale. They connect over USB. Firmware: `firmware/`; protocol: `PROTOCOL.md`.

**License:** GPL-3.0 (see `LICENSE`). You're free to use, change and share it. If you distribute a
modified version, you must share its source under the same license.

**Status:** early release. The D1 mini locker firmware (1.0.0) is new and not yet tested on finished lockers.
The app can also be tried with the built-in simulator.

## What you need

- **A Raspberry Pi 3 or newer** and a good power supply. See [Compatibility](#compatibility) for the full list.
- **A screen.** Any of these:
  - the official Raspberry Pi Touch Display (7")
  - the Touch Display 2 (5" or 7")
  - an HDMI touchscreen or monitor
  - another DSI (ribbon cable) screen
  - no screen at all, using only the web console

  The kiosk scales to any resolution, landscape or portrait.
- **A PN532 NFC module** (13.56 MHz) on the Pi's I²C or serial pins for staff cards, or a USB keyboard-style RFID reader. Wiring drawings: [docs/wiring](docs/wiring/README.md).
- **Per locker:** a D1 mini (ESP8266), a 12 V electric cabinet latch with a door switch, 4 half-bridge
  load cells with an HX711, a MOSFET trigger module and a diode. Wiring: drawings LOCKER-01 and LOCKER-02 in [docs/wiring](docs/wiring/README.md).
- **A powered USB hub** and a 12 V supply for the locks.

## Compatibility

**Raspberry Pi models**

| Pi | Support | Notes |
|---|---|---|
| Pi 3B, 3B+ | ✅ Supported | Tested on a Pi 3B with the original 7" Touch Display |
| Pi 4, Pi 5 | ✅ Supported | |
| Pi 400, Pi 500 | ✅ Supported | No DSI connector: use an HDMI screen |
| Compute Module 4 / 5 | ✅ Supported | The installer asks which DSI connector the screen uses |
| Pi 3A+, Zero 2 W | ⚠️ Limited | 512 MB of memory: it works, but the kiosk can be slow. The installer warns first. |
| Pi 1, Pi 2, Zero, Zero W | ❌ Not supported | Too old for a modern web browser. The installer stops with a message. |

**Screens**

| Screen | Support | Notes |
|---|---|---|
| Raspberry Pi Touch Display (7", 800×480) | ✅ Tested | Usually detected automatically |
| Raspberry Pi Touch Display 2 (5" or 7", 720×1280) | ✅ Supported | Portrait panel; the kiosk switches to its portrait layout. Use **Settings → Screen → Rotation** if you mount it sideways. |
| HDMI touchscreens and monitors | ✅ Supported | Detected by name and resolution; USB touch works with no drivers |
| Other DSI screens | ✅ Supported | Type the `dtoverlay=` line from the screen's instructions when the installer asks |
| SPI "hat" screens (small GPIO screens with their own driver) | ❌ Not supported | They don't use the Pi's normal display system |
| No screen | ✅ Supported | Web console only; no kiosk is installed |

**Operating systems:** Raspberry Pi OS (Bookworm or Trixie, Lite or Desktop, 32- or 64-bit), plus Ubuntu Server 24.04 / 26.04.

Only the Pi 3B with the original 7" Touch Display has been confirmed on real hardware so far. The rest is expected
to work from how it's built and from testing with simulated screens. If you've tried another setup, please
[report it](https://github.com/Zouljiin/Smart-Locker-Kiosk/issues/new?template=compatibility-report.yml), whether
it worked or not, so this table can be kept accurate.

## 1. Install Raspberry Pi OS

1. In **Raspberry Pi Imager**, choose:
   - Device: your Pi (e.g. *Raspberry Pi 3*)
   - OS: **Raspberry Pi OS Lite (64-bit)**. Lite is best on a Pi 3B, which only has 1 GB of RAM;
     the full desktop version also works, but the installer switches it to kiosk-only.
   - Storage: your SD card
2. In the customization step, set:
   - hostname `lockers`
   - a username and password
   - Wi-Fi, if you're not using Ethernet
   - under Services, **enable SSH** with password login
3. Write the card, put it in the Pi (touchscreen attached), and power it on. Give it a few minutes on first boot.
4. From your computer (PowerShell on Windows, Terminal on Mac):
   ```
   ssh <your-user>@lockers.local
   sudo apt update && sudo apt full-upgrade -y && sudo reboot
   ```
   If `lockers.local` isn't found, use the Pi's IP address from your router's device list.

<details><summary>Using Ubuntu Server instead</summary>

Write *Ubuntu Server 26.04 LTS (64-bit)* with Imager (customization is grayed out for Ubuntu; that's expected).
With Ethernet connected, boot it, find its IP in your router's device list, and run `ssh ubuntu@<ip>`.
The password is `ubuntu`, and you're asked to change it on first login. Then continue with step 2 below.
</details>

## 2. Install the locker software

On the Pi (over SSH), run this one command:
```
curl -fsSL https://raw.githubusercontent.com/Zouljiin/Smart-Locker-Kiosk/main/scripts/get.sh | sudo bash
```
It downloads the latest release, verifies it, and asks a few questions:
- **Business name**
- **Network name**, only if the Pi still has a default name like `raspberrypi`
- **Screen:** it shows what it detected, for example *"Raspberry Pi Touch Display (7", 800×480), touch on DSI-1"*,
  and asks you to confirm. If you answer no, or nothing was detected, you choose from a list:
  - Touch Display
  - Touch Display 2 (5" or 7")
  - HDMI
  - another DSI screen (you type its overlay line)
  - no screen

  It only changes the Pi's display settings when you pick from that list.
- **Staff card reader:**
  - PN532 module on the I²C pins
  - PN532 module on the serial pins: **on a Pi 3 or 4 this turns off Bluetooth** and the serial login console. It warns you and asks before doing it.
  - USB card reader
  - none for now

  See the [wiring drawings](docs/wiring/README.md). Running the installer again lets you change it, and choosing anything other than serial turns Bluetooth back on.
- **Admin password**
- **Lockers connected yet?** If not, it starts in demo mode
- **Monthly email** (optional)

Before any questions, it checks the Pi model. It stops on Pis that are too old, and warns on 512 MB models.
Then it installs on its own (about 10 minutes) and offers to reboot. After the reboot, the touchscreen shows the kiosk.

Running the same command again updates an existing install and keeps your settings.
For unattended installs, add `-s -- --unattended` after `bash` to skip the questions.

## 3. Try it before the lockers are built (demo mode)

On the admin page, go to **Settings → Demo mode → Switch to demo mode**. The whole system, kiosk included,
switches to 5 virtual lockers (3 laptop, 1 desktop, 1 oversized):
- The kiosk shows a **DEMO MODE** tag.
- With **auto-play** on (the default), a virtual customer puts the device in, or takes it out, and closes the door
  a few seconds after a locker opens, so each drop-off and pickup finishes by itself.
- With auto-play off, open `http://lockers.local:8000/sim` on another computer to open and close doors and put
  items in or take them out yourself. If a door is left open for 3 minutes, the locker goes to Attention, the same
  as with real lockers.

Demo mode is the same system with pretend lockers. Your admin password, settings, branding and staff cards are
shared: change them in either mode and they apply to both. Only the lockers and their history are separate, so your
real lockers, logs and history aren't touched. The app restarts when you switch, so you'll sign in again with the
same password.

The installer also offers demo mode if your lockers aren't connected yet.

## 4. Staff RFID cards

Use either reader:

- **PN532 NFC module** on the Pi's I²C pins or serial pins: four jumper wires. See the [wiring drawings](docs/wiring/README.md).
  Choose it in the installer, then restart the Pi once. **Web console → Staff cards** shows whether the reader was found.
  Serial works over longer wires, but on a Pi 3 or 4 it turns off Bluetooth.
- **USB RFID reader** that acts as a keyboard ("HID keyboard emulation"): just plug it in.

Then add cards in one of two ways:

- **Easiest:** tap the new card on the kiosk. It says "Card not recognized". Then on the admin page, open **Staff cards → Use this card → Add**.
- **From the command line:** `sudo smartlocker add-staff "Alex" 0012345678`

## 5. Adding lockers

Plug a programmed module into the hub. It appears under **Admin → Modules → New modules**.
Click **Blink LED** to confirm which locker it is, choose the locker number and size, and
click **Add locker**.

A blank D1 mini shows up under *Boards without locker firmware*. Click **Install locker firmware**; the kiosk
checks that it's a D1 mini (ESP8266) before writing anything. Then, from the locker's **More…** menu, zero the
scale, calibrate it with something of known weight, and flip the door sensor if the door shows the wrong state.
See [firmware/README.md](firmware/README.md).

## How the lockers behave

| Status | Meaning |
|---|---|
| Available | Empty. Offered to customers for drop-off. |
| Dropped off | A customer's device is inside. Staff: *Open & retrieve*. |
| Pickup | A repaired device is inside and the customer's PIN opens it. |
| In use | A door is open right now. |
| Attention | Something didn't add up; the card says why. For example: a drop-off door closed with nothing detected, something was left behind at pickup, a door was left open, or the power went out mid-use. Check the locker, then use *Set status*. |
| Offline | Its module isn't connected. Never offered to customers. |

**Security notes**
- Customer actions, like opening a locker for drop-off or entering a PIN, only work from the touchscreen itself. Nobody on the network can open a locker or guess PINs remotely.
- Five wrong PINs lock the keypad for 60 seconds. You can change this in Settings.
- PINs are stored hashed, which is what the kiosk checks against, plus an encrypted copy that only this Pi can
  read, so the current PIN shows on the locker's card in the web console. If a customer loses theirs, look it
  up there or generate a new one.
- The admin page uses plain HTTP, so keep it on your shop network. Don't expose port 8000 to the internet.

## Staff maintenance and logs

In staff mode (tap an RFID card on the kiosk):
- **Log:** drop-offs and pickups from the last 30 days, with problems highlighted.
- **Maintenance:**
  - **Exit kiosk:** shows the Pi's text login on the screen, for use with a keyboard. The kiosk comes back on the next reboot.
  - **Restart kiosk**
  - **Reboot Pi**
  - **Shut down Pi:** unplug and replug the power to turn it back on. Lockers stay locked while it's off.

Each one asks for confirmation. They only work from the touchscreen, not from the network.
They're allowed by a narrow permission rule (`/etc/polkit-1/rules.d/50-smartlocker.rules`) that lets the app do
those four things and nothing else.

On the admin page, the **Activity** tab shows drop-offs and pickups (or all activity) for today up to a year, with
totals and a **Download spreadsheet (CSV)** button.

## Monthly emailed log and retention

- **Retention:** the system keeps 90 days of log history and deletes older entries automatically.
  You can change this under **Settings → Keep the log for this many days**.
- **Monthly email:** set it up under **Admin → Settings → Email: monthly log**.
  - Turn it **On** and enter the address(es) to send to.
  - Enter your mail server details. For Gmail: `smtp.gmail.com`, port 587, STARTTLS, and an **App Password**.
  - Save, then click **Send test email**.

  On the 1st of each month, last month's log is emailed as a CSV spreadsheet, with totals and any problems
  listed in the email. If the Pi is off on the 1st, it sends once it's back on. **Send last month's log now**
  sends it on demand.

## Updates

The Pi checks GitHub once a day for a new release. When there is one, the admin page shows a banner,
and **Settings → Software updates** has a **Check for updates** button.

Click **Install** to update. The update:
- downloads the release and verifies its checksum before changing anything
- keeps your lockers, logs and settings
- restarts the app; lockers are unavailable for a minute or two, and customer devices stay locked
- restores the previous version automatically if the new one doesn't start

Updates only install when you click Install, never on their own. They update the **kiosk software
only**. If a kiosk update carries newer locker firmware, the admin page tells you which lockers are
behind, and each one updates only when you click **Update** on the Modules page.

**Before you install, the update notice tells you about locker firmware:**
- **Locker firmware included:** which lockers will need updating. They keep working on their current firmware
  until you update them.
- **Breaking change** (shown in red): which lockers will be **out of service** after the kiosk update until
  their firmware is updated. Out-of-service lockers aren't offered to customers, PIN pickups are sent to staff,
  and staff mode and the admin page mark them "Needs firmware update". From the command line:
`sudo smartlocker update` (shows each step as it runs).

## Useful commands

```
sudo smartlocker logs        # live log
sudo smartlocker restart     # restart app and kiosk
sudo smartlocker status
```

## Kiosk display notes

- **Settings → Screen** in the web console shows:
  - the Pi model
  - the screen and touch input the Pi detects
  - the screen chosen at install

  It also has these settings:
  - **Rotation** (0°, 90°, 180°, 270°) for a screen mounted sideways or upside down. Taps follow the rotation automatically.
  - **Screen saver:** blank the start screen after an idle time; a touch wakes it.
  - **Show a mouse pointer**, for setups with a mouse instead of touch.
- **Any resolution:** the kiosk is designed at 800×480 and scales to fill any screen. Portrait screens get their
  own layout, with stacked buttons and the keypad below.
- **Raspberry Pi OS:** the touchscreen runs **Cage**, a minimal full-screen window manager, with **Chromium**
  in kiosk mode, started by the `smartlocker-cage` service. The Pi boots straight to the kiosk with no desktop.
  To get a desktop back:
  `sudo systemctl disable smartlocker-cage && sudo systemctl set-default graphical.target && sudo reboot`
- **Ubuntu:** the touchscreen runs **Ubuntu Frame** with the **WPE WebKit kiosk** snap.
- **Changing screens:** run the install command again and answer **no** to "Is that right?" to pick a different
  screen. The display settings the installer added are in a marked block at the end of `/boot/firmware/config.txt`.

## Releasing a new version (maintainers)

1. Update `__version__` in `app/__init__.py` (e.g. `0.2.0`) and add a `## 0.2.0` section to `CHANGELOG.md`.
   - **New locker firmware:** build it (see `firmware/README.md`), copy it to `firmware/locker-esp8266.bin`, and
     update `firmware/manifest.json` (`version`, `protocol`, and a short `notes` line).
   - **Breaking locker change:** also raise `protocol` in the manifest and `MODULE_PROTOCOL_MIN` in `app/config.py`
     (see `PROTOCOL.md`). The update notice will then warn about it before anyone installs.
2. Commit and push to `main`.

That's it. GitHub Actions sees the new version, then creates the `v0.2.0` tag and release, with the changelog
section as release notes. It attaches `smartlocker.zip`, its `.sha256`, and `release.json`. Pushes that don't
change the version don't publish anything. Every locker sees the new release within a day, or immediately with
**Check for updates**.

To run your own fork, set `LOCKER_UPDATE_REPO=<you>/<repo>` in `/etc/smartlocker.env` so lockers take
updates from your releases.

## Contributing

Issues and pull requests are welcome. To try the app on any computer without a Pi or hardware:
```
pip install -r requirements.txt
LOCKER_SIM=1 LOCKER_DATA_DIR=./data python -m uvicorn app.main:app --port 8000
```
Then open `http://localhost:8000/kiosk`, plus `/sim` to drive the virtual lockers and `/admin` for the
admin page. Set an admin password first with `LOCKER_DATA_DIR=./data python -m app.cli set-password`.
