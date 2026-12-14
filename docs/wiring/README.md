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

HX711 VCC to 3.3 V, GND to GND, and DT and SCK to the locker board (LOCKER-02).

1. Wire colours vary by seller. The centre wire (usually red) reads about 1 kΩ to each of the other two; those two read about 2 kΩ to each other.
2. Cells 1 and 3 are opposite corners, and so are 2 and 4. Solder and insulate each joint.
3. Power the HX711 from 3.3 V so its signals are safe for the board.
4. If the weight goes down when you add load, swap A+ and A−.
5. Each cell sits on its outer frame with the middle free to flex; the floor presses only on the middle.
6. Keep the HX711 close to the cells and away from the lock's 12 V wires.

## LOCKER-02: locker module with a D1 mini

![Locker module wiring, D1 mini](locker-d1mini.svg)

| D1 mini pin | Connects to |
|---|---|
| D0 | Lock's door switch, plus a 10 kΩ resistor up to 3V3 (the other switch wire goes to ground) |
| D5 | HX711 DT |
| D6 | HX711 SCK |
| D7 | MOSFET gate through 220 Ω; 10 kΩ from the gate to ground |
| 3V3 | HX711 VCC and the door switch's 10 kΩ |
| G | Ground, shared with the 12 V supply's − |
| USB | Powered USB hub to the Pi (power and data) |
| D1, D2 | Free, for an optional card reader later |

Lock: + to +12 V, − to the MOSFET's drain; MOSFET source to ground. A diode (1N5819 or 1N4007) goes across the lock with its striped end on +12 V.

**Parts per locker:** D1 mini and a USB data cable; HX711 and 4 load cells (LOCKER-01); a logic-level N-MOSFET (IRLZ44N, or a module made for 3.3 V boards); a 1N5819 diode; one 220 Ω and two 10 kΩ resistors.

1. The MOSFET must turn fully on from 3.3 V. Common types like the IRF520 don't, and the lock will be weak or won't open.
2. The 10 kΩ on the gate keeps the lock shut while the D1 mini starts up.
3. D3, D4 and D8 can stop the D1 mini from starting, so nothing uses them.
4. Never connect 12 V to the D1 mini.
5. The locker firmware isn't written yet; if a pin changes, this drawing will be updated to match.
