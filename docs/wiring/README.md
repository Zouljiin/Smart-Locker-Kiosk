# Wiring drawings

| Drawing | What it shows |
|---|---|
| [KIOSK-01](kiosk-card-reader-pn532.svg) | PN532 NFC module on the Pi's serial pins (recommended staff card reader) |
| [KIOSK-02](kiosk-card-reader-usb.svg) | USB keyboard-mode RFID reader |
| [KIOSK-03](kiosk-card-reader-pn532-i2c.svg) | PN532 NFC module on the Pi's I²C pins (short wires only) |

The app finds a PN532 on either serial or I²C by itself. **Web console → Staff cards** shows whether it was found and how it's connected.
Needs Smart Locker Kiosk 0.5.0 or later; restart the Pi once after installing or updating.

## KIOSK-01: PN532 on serial (recommended)

![PN532 staff card reader wiring, serial](kiosk-card-reader-pn532.svg)

| Wire | Raspberry Pi pin | Signal | PN532 pin |
|---|---|---|---|
| Green | 9 | GND | GND |
| Blue | 1 | 3.3 V | VCC |
| Purple | 10 | Reader TX → Pi RXD | SDA (acts as TX) |
| White | 8 | Reader RX ← Pi TXD | SCL (acts as RX) |

1. Set **both** mode switches OFF (serial / HSU mode), then unplug and replug the reader.
2. Pins 4 and 6 power the official touchscreen, so GND goes to pin 9.
3. The data wires cross over. If the reader isn't found, swap the purple and white wires at the Pi.
4. The installer turns on the serial port and turns off the serial login console and Bluetooth. On a Pi 3 or 4, the header's serial pins need the Pi's main serial port, which Bluetooth normally uses. The kiosk doesn't use Bluetooth. (Pi 5 has a separate serial port, so Bluetooth stays on there.)
5. Serial works over a few metres of cable.
6. It reads 13.56 MHz cards and tags (MIFARE, NTAG). Mount it behind plastic or wood up to about 5 mm; metal blocks it.

## KIOSK-02: USB staff card reader

![USB staff card reader wiring](kiosk-card-reader-usb.svg)

Plug the reader into any free USB-A port. It must be set to keyboard emulation and end each card number with Enter. Choose 125 kHz or 13.56 MHz to match your cards.

## KIOSK-03: PN532 on I²C

![PN532 staff card reader wiring, I2C](kiosk-card-reader-pn532-i2c.svg)

| Wire | Raspberry Pi pin | Signal | PN532 pin |
|---|---|---|---|
| Green | 9 | GND | GND |
| Blue | 1 | 3.3 V | VCC |
| Purple | 3 | SDA (GPIO 2) | SDA |
| White | 5 | SCL (GPIO 3) | SCL |

Mode switch 1 ON, 2 OFF. Power it from 3.3 V, not 5 V. Keep the wires under about 30 cm. `i2cdetect -y 1` shows `24` when it's connected.
