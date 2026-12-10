# Locker module protocol (ESP32 ↔ Pi)

Each locker has one ESP32 module (e.g. a D1 mini ESP32) on USB. It drives the
locker's 12 V latch through a MOSFET, reads the latch's door switch, and reads
the load cells through an HX711. The Pi talks to it over USB serial.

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

## Module → Pi

| Event | When |
|---|---|
| `{"evt":"hello","uid":"A1B2C3D4E5F6","fw":"1.0.0","proto":1}` | Reply to `hello`. `uid` = the ESP32's factory MAC address (`ESP.getEfuseMac()`), uppercase hex. This is how the Pi recognizes a locker, no matter which USB port it's on. `fw` = firmware version (`major.minor.patch`). `proto` = the protocol version this firmware speaks (see below); omitted means 1. |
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

- **Lock pin safety:** the MOSFET gate needs a pull-down resistor (10 kΩ to GND), and the
  lock pin must be driven LOW as the very first thing in `setup()`. ESP32 pins float during
  reset and flashing, and the lock must never fire then. Avoid strapping pins (GPIO 0, 2, 5, 12, 15) for the lock.
- **Flyback diode** across the lock coil (e.g. 1N5819 or 1N4007, stripe toward +12 V).
- **Door switch:** use the latch's detection-switch wires (blue/yellow) on an input with
  `INPUT_PULLUP`, debounced (~30 ms). Report a change right away.
- **Scale:** run the HX711 at 10 samples/s and average a few readings. Report `weight_g` as a number even if it's slightly negative.
- **Boot:** the Pi opens the port, which resets most boards. Be ready to answer `hello` within about 2 seconds of power-up.
- No Wi-Fi needed; leave it off.

## Flashing from the Pi

Build a merged image (`esptool merge_bin` or PlatformIO's merged firmware) and place in the app's `firmware/` folder:

- `locker-merged.bin` (written at offset `0x0`)
- `manifest.json`, e.g. `{"version": "1.0.0", "chip": "esp32", "protocol": 1, "notes": "What changed for the lockers"}`

The admin page then offers **Install locker firmware** for blank boards and **Update** for modules
reporting an older `fw`. Each flash needs a staff click to confirm, and the Pi checks the chip type before writing.
