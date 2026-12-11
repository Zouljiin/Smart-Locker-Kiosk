# Wiring drawings

| Drawing | What it shows |
|---|---|
| [KIOSK-01](kiosk-card-reader-pn532.svg) | PN532 NFC module on the Raspberry Pi's I²C pins (staff card reader) |
| [KIOSK-02](kiosk-card-reader-usb.svg) | USB keyboard-mode RFID reader (staff card reader) |

## KIOSK-01: PN532 staff card reader

![PN532 staff card reader wiring](kiosk-card-reader-pn532.svg)

| Wire | Raspberry Pi pin | Signal | PN532 pin |
|---|---|---|---|
| Green | 9 | GND | GND |
| Blue | 1 | 3.3 V | VCC |
| Purple | 3 | SDA (GPIO 2) | SDA |
| White | 5 | SCL (GPIO 3) | SCL |

1. Set the module's mode switch to I²C (switch 1 ON, switch 2 OFF) with the Pi powered off.
1. Pins 4 (5 V) and 6 (GND) power the official touchscreen, so the reader's GND goes to pin 9.
2. Power it from 3.3 V (pin 1), not 5 V. The module pulls SDA and SCL up to its own supply, and the Pi's pins only take 3.3 V.
3. The installer turns on I²C. To check by hand: `i2cdetect -y 1` shows `24` in its table when the module is connected.
4. Keep the wires under about 30 cm. For a longer run, use a USB reader (KIOSK-02).
5. It reads 13.56 MHz cards and tags (MIFARE, NTAG). Mount it behind plastic or wood up to about 5 mm; metal blocks it.

> Needs Smart Locker Kiosk 0.4.0 or later. The installer turns on I²C; restart the Pi once afterwards. **Web console → Staff cards** shows whether the reader was found.

## KIOSK-02: USB staff card reader

![USB staff card reader wiring](kiosk-card-reader-usb.svg)

Plug the reader into any free USB-A port. It must be set to keyboard emulation and end each card number with Enter. Choose 125 kHz or 13.56 MHz to match your cards.
