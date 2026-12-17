# Locker module protocol (locker module ↔ Pi)

Each locker has one module on USB: a D1 mini (ESP8266) with the firmware in `firmware/locker-d1mini/`
(wiring: drawing LOCKER-02 in `docs/wiring/`). It drives the locker's 12 V latch through a MOSFET module,
reads the latch's door switch, and reads the load cells through an HX711. The Pi talks to it over USB serial.

**Link:** 115200 baud, 8N1. One JSON object per line, ending in `\n`.
Lines that don't start with `{` are ignored, so debug prints and boot messages are harmless.

## Pi → module

| Command | Meaning |
|---|---|
| `{"cmd":"hello"}` | Ask the module to identify itself. Sent repeatedly until it answers. |
| `{"cmd":"status"}` | Send a status line now. |
| `{"cmd":"unlock","ms":600}` | Energize the latch for `ms` milliseconds, then switch it off. **Never hold the coil on.** Clamp `ms` to 100–1500 in firmware. |
| `{"cmd":"tare"}` | Zero the scale (Pi only sends this when the locker is known to be empty and closed). Store the offset in flash (NVS). |
| `{"cmd":"identify"}` | Blink the status LED for about 5 seconds, so staff can find this module. |
| `{"cmd":"calibrate","grams":1000}` | With a known weight in the zeroed locker: set the scale so it reads `grams`. Stored in flash. |
| `{"cmd":"door_invert","toggle":true}` | The door switch reads backwards: flip it (or `"on":true/false` to set it). Stored in flash. |

`calibrate` and `door_invert` were added without changing `proto`: firmware that doesn't know them ignores them.

## Module → Pi

| Event | When |
|---|---|
| `{"evt":"hello","uid":"A1B2C3D4E5F6","fw":"1.0.0","proto":1}` | Reply to `hello`. `uid` = the chip's factory MAC address, uppercase hex (D1 mini: `WiFi.macAddress()`, read before Wi-Fi is switched off). This is how the Pi recognizes a locker, no matter which USB port it's on. `fw` = firmware version (`major.minor.patch`). `proto` = the protocol version this firmware speaks (see below); omitted means 1. |
| `{"evt":"status","door":"closed","weight_g":2154.3}` | Every **1 second**, **immediately when the door changes**, and in reply to `status`. `door` is `"open"` or `"closed"`. `weight_g` is grams above the tared zero (smoothed). |
| `{"evt":"error","msg":"hx711 not responding"}` | Hardware problem. Shown to staff. |

## Protocol versions and breaking changes

`proto` is a single number for this protocol, currently **1**.
- **Compatible changes** (new optional commands or fields that old firmware can ignore): keep `proto` the same.
- **Breaking changes** (old firmware would misbehave with the new kiosk): raise `proto` in the firmware **and**
  raise `MODULE_PROTOCOL_MIN` in `app/config.py`. After the kiosk updates, lockers still on older firmware are
  taken out of service (not offered to customers, and PIN pickups send the customer to staff) until each is
  updated from the admin page.

Before installing a kiosk update, the admin page reads the release's `release.json`. It shows whether the
release carries new locker firmware, which lockers are behind, and whether the change is **breaking**, so
you know before you click Install.

## Firmware requirements

- **Lock pin safety:** the MOSFET gate needs a pull-down (MOSFET modules have one), and the
  lock pin must be driven LOW as the very first thing in `setup()`. Pins float during reset and
  flashing, and the lock must never fire then. Avoid boot-strapping pins for the lock (D1 mini: D3, D4, D8).
- **Flyback diode** across the lock coil (e.g. 1N5819 or 1N4007, stripe toward +12 V).
- **Door switch:** use the latch's detection-switch wires (blue/yellow) on an input with
  `INPUT_PULLUP`, debounced (~30 ms). Report a change right away.
- **Scale:** run the HX711 at 10 samples/s and average a few readings. Report `weight_g` as a number even if it's slightly negative.
- **Boot:** the Pi opens the port, which resets most boards. Be ready to answer `hello` within about 2 seconds of power-up.
- No Wi-Fi needed; leave it off.

## Flashing from the Pi

The app's `firmware/` folder holds one complete image per chip family (written at offset `0x0`) and a manifest:

- `locker-esp8266.bin`: the D1 mini image
- `manifest.json`: `{"version": "1.0.0", "protocol": 1, "notes": "What changed for the lockers", "images": {"esp8266": "locker-esp8266.bin"}}`

The admin page offers **Install locker firmware** for blank boards and **Update** for modules
reporting an older `fw`. Each flash needs a staff click to confirm. The Pi asks the board what chip it is first,
picks the matching image, and refuses a board it has no firmware for.
