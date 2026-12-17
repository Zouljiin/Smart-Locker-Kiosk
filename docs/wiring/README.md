# Wiring drawings

| Drawing | What it shows |
|---|---|
| [KIOSK-01](kiosk-card-reader-pn532.svg) | PN532 NFC module on the Pi's I²C pins |
| [KIOSK-02](kiosk-card-reader-usb.svg) | USB keyboard-mode RFID reader |
| [KIOSK-03](kiosk-card-reader-pn532-serial.svg) | PN532 NFC module on the Pi's serial pins (**turns off Bluetooth on a Pi 3 or 4**) |
| [LOCKER-01](locker-scale.svg) | Locker scale: four load cells to the HX711 board |
| [LOCKER-02](locker-d1mini.svg) | Locker module with a D1 mini: scale, door switch and 12 V lock |

The installer asks which reader you use and sets up only what it needs (Smart Locker Kiosk 0.5.1 or later). Restart the Pi once afterwards.
To change readers later, run the installer again. **Web console → Staff cards** shows whether the reader was found.

### Which PN532 connection?

| | I²C (KIOSK-01) | Serial (KIOSK-03) |
|---|---|---|
| Mode switch | 1 ON, 2 OFF | both OFF |
| Pi pins | 1, 3, 5, 9 | 1, 8, 10, 9 |
| Wire length | about 30 cm at most | a few metres |
| Bluetooth | stays on | **turned off** on a Pi 3 or 4 (stays on on a Pi 5) |
| Serial login console | not affected | turned off |

Why serial turns off Bluetooth: on a Pi 3 or 4 the header's serial pins only get a reliable serial port if Bluetooth gives up the one it normally uses. The kiosk doesn't use Bluetooth. Choosing any other reader in the installer turns Bluetooth and the console back on.

## KIOSK-01: PN532 on I²C

![PN532 staff card reader wiring, I2C](kiosk-card-reader-pn532.svg)

| Wire | Raspberry Pi pin | Signal | PN532 pin |
|---|---|---|---|
| Green | 9 | GND | GND |
| Blue | 1 | 3.3 V | VCC |
| Purple | 3 | SDA (GPIO 2) | SDA |
| White | 5 | SCL (GPIO 3) | SCL |

1. Set the mode switch to I²C: switch 1 ON, switch 2 OFF. Then unplug and replug the reader so it reads the new setting.
2. Pins 4 (5 V) and 6 (GND) power the official touchscreen, so the reader's GND goes to pin 9.
3. Power it from 3.3 V (pin 1), not 5 V. The module pulls SDA and SCL up to its own supply, and the Pi's pins only take 3.3 V.
4. In the installer choose **PN532 module on the I2C pins**. To check by hand: `i2cdetect -y 1` shows `24` when the module is connected.
5. Keep the wires under about 30 cm. For a longer run use serial (KIOSK-03) or a USB reader (KIOSK-02).
6. It reads 13.56 MHz cards and tags (MIFARE, NTAG). Mount it behind plastic or wood up to about 5 mm; metal blocks it.

## KIOSK-02: USB staff card reader

![USB staff card reader wiring](kiosk-card-reader-usb.svg)

Plug the reader into any free USB-A port. It must be set to keyboard emulation and end each card number with Enter. Choose 125 kHz or 13.56 MHz to match your cards. In the installer choose **USB card reader**.

## KIOSK-03: PN532 on serial

![PN532 staff card reader wiring, serial](kiosk-card-reader-pn532-serial.svg)

| Wire | Raspberry Pi pin | Signal | PN532 pin |
|---|---|---|---|
| Green | 9 | GND | GND |
| Blue | 1 | 3.3 V | VCC |
| Purple | 10 | Reader TX → Pi RXD | SDA (acts as TX) |
| White | 8 | Reader RX ← Pi TXD | SCL (acts as RX) |

1. Set **both** mode switches OFF (serial / HSU mode), then unplug and replug the reader.
2. The data wires cross over. If the reader isn't found, swap the purple and white wires at the Pi.
3. In the installer choose **PN532 module on the serial pins**. On a Pi 3 or 4 it warns that this turns off Bluetooth and the serial login console, and asks before going ahead.
4. Serial works over a few metres of cable.

## LOCKER-01: locker scale (load cells to HX711)

![Locker scale wiring](locker-scale.svg)

One set per locker: four 50 kg half-bridge load cells, one under each corner of the floor, joined into one full bridge.

| Wire | Goes to |
|---|---|
| Cell 1 red | HX711 E+ |
| Cell 3 red | HX711 E− |
| Cell 2 red | HX711 A− |
| Cell 4 red | HX711 A+ |
| Cell 1 white | Cell 2 white |
| Cell 3 white | Cell 4 white |
| Cell 2 black | Cell 3 black |
| Cell 4 black | Cell 1 black |

The HX711's four board pins are together on one end, in the order GND, DT, SCK, VCC: GND to the ground junction, DT to D5, SCK to D6, VCC to 3V3 (LOCKER-02).

1. Wire colours vary by seller. The centre wire (usually red) reads about 1 kΩ to each of the other two; those two read about 2 kΩ to each other.
2. Cells 1 and 3 are opposite corners, and so are 2 and 4. Solder and insulate each joint.
3. Power the HX711 from 3.3 V so its signals are safe for the board.
4. If the weight goes down when you add load, swap A+ and A−.
5. Each cell sits on its outer frame with the middle free to flex; the floor presses only on the middle.
6. Keep the HX711 close to the cells and away from the lock's 12 V wires.

## LOCKER-02: locker module with a D1 mini

![Locker module wiring, D1 mini](locker-d1mini.svg)

| D1 mini pin | Goes to |
|---|---|
| D5 | HX711 DT |
| D6 | HX711 SCK |
| 3V3 | HX711 VCC |
| D1 | Lock's door switch (the other switch wire goes to the ground junction) |
| D2 | MOSFET module TRIG/PWM (used as a plain on/off signal) |
| G | Ground junction, together with the HX711 GND, the MOSFET module GND and the door switch |
| USB | Powered USB hub to the Pi (power and data) |

Lock to the MOSFET module's VOUT+ and VOUT−; 12 V supply to its VIN+ and VIN−.

**Parts per locker:** D1 mini and a USB data cable; HX711 and 4 load cells (LOCKER-01); a dual-MOSFET trigger switch
module (the common blue board with two logic-level MOSFETs such as 075N03L); a 1N5819 or 1N5817 diode; a lever nut or
terminal block for the ground junction. The 12 V supply needs at least 2 A for each lock that can open at the same time.

1. On this module the TRIG GND is joined to VIN− on the board, so the 12 V and D1 mini grounds end up shared. That's normal and fine.
2. Fit the diode across VOUT+ and VOUT−, band on VOUT+. It can be soldered to the back of the screw terminal. It protects the module when the lock switches off.
3. D1 has a built-in pull-up, so the door switch needs no resistor. If the door shows the wrong state, use **Door shows the wrong state? Flip it** in the locker's More… menu.
4. D3, D4 and D8 can stop the D1 mini from starting, so nothing uses them.
5. Matches locker firmware 1.0.0 ([firmware](../../firmware/README.md)).
