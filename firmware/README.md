# Locker module firmware

| File | What it is |
|---|---|
| `locker-d1mini/locker-d1mini.ino` | Source for the D1 mini (ESP8266) locker module |
| `locker-esp8266.bin` | The compiled image the kiosk flashes onto D1 minis |
| `manifest.json` | Firmware version, protocol version, release notes, and which image goes with which chip |

Wiring: drawing **LOCKER-02** in [`../docs/wiring`](../docs/wiring/README.md). Protocol: [`../PROTOCOL.md`](../PROTOCOL.md).

## Installing it on a locker

Plug the D1 mini into the kiosk's USB hub and open **Web console → Modules**. It shows up under
"Boards without locker firmware"; click **Install locker firmware** and confirm. The kiosk checks that the board
is a D1 mini (ESP8266) before writing anything. When it's done, the module appears under "New modules waiting to be set up": give
it a locker number and size.

Then, from the locker's **More…** menu:
1. **Zero the scale** with the locker empty and closed.
2. **Calibrate the scale…**: put something of known weight inside and enter its weight in grams.
3. If the door shows open when it's shut, **Flip it**.

Firmware that ships with a kiosk update is never installed automatically. Lockers with older firmware are listed
on the Modules page and are updated only when staff click **Update**.

## Building it yourself

Arduino IDE: install the **ESP8266** boards package (3.1.x), open `locker-d1mini/locker-d1mini.ino`, choose
**LOLIN(WEMOS) D1 R2 & mini**, and use **Sketch → Export compiled binary**. No extra libraries are needed.

Or with PlatformIO, from this folder: `pio run -d locker-d1mini` (see `locker-d1mini/platformio.ini`).

Copy the resulting `.bin` here as `locker-esp8266.bin`, raise `version` in `manifest.json`
(and `FW_VERSION` in the sketch), and describe the change in `notes`.
