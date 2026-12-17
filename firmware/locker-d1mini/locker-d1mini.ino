/*
  Smart Locker Kiosk: locker module firmware for the D1 mini (ESP8266)
  https://github.com/Zouljiin/Smart-Locker-Kiosk   (GPL-3.0)

  Wiring (drawing LOCKER-02):
    D2 (GPIO4)  -> MOSFET module TRIG/PWM   (lock; plain on/off pulse)
    D1 (GPIO5)  <- lock's door switch, other switch wire to ground (built-in pull-up)
    D5 (GPIO14) <- HX711 DT
    D6 (GPIO12) -> HX711 SCK
    3V3         -> HX711 VCC
    G           -> ground junction
  Talks to the Pi over USB serial, 115200 baud, one JSON object per line (see PROTOCOL.md).
  Wi-Fi stays off.
*/
#include <Arduino.h>
#include <EEPROM.h>
#include <ESP8266WiFi.h>

#define FW_VERSION "1.0.0"
#define PROTO 1

static const uint8_t PIN_LOCK   = D2;
static const uint8_t PIN_DOOR   = D1;
static const uint8_t PIN_HX_DT  = D5;
static const uint8_t PIN_HX_SCK = D6;
static const uint8_t PIN_LED    = LED_BUILTIN;   // GPIO2, lit when LOW

static const uint16_t UNLOCK_MIN_MS = 100, UNLOCK_MAX_MS = 1500;
static const uint32_t UNLOCK_COOLDOWN_MS = 1000;  // rest between pulses so the coil never overheats
static const uint32_t DOOR_DEBOUNCE_MS = 30;
static const uint32_t STATUS_EVERY_MS = 1000;
static const uint32_t HX_TIMEOUT_MS = 1500;
static const int SMOOTH_N = 5;

// ---- settings kept in flash
struct Settings {
  uint32_t magic;
  int32_t offset;       // raw HX711 reading when empty (tare)
  float scale;          // raw counts per gram (calibration)
  uint8_t doorInvert;   // 1 if the switch is open when the door is shut
};
static const uint32_t MAGIC = 0x4C4B5231;  // "LKR1"
Settings cfg;

void saveSettings() { EEPROM.put(0, cfg); EEPROM.commit(); }
void loadSettings() {
  EEPROM.begin(64);
  EEPROM.get(0, cfg);
  if (cfg.magic != MAGIC || !(cfg.scale > 0.001f || cfg.scale < -0.001f)) {
    // 4 x 50 kg half-bridge cells on 3.3 V give roughly 10 counts per gram; calibrate for accuracy
    cfg = {MAGIC, 0, 10.0f, 0};
    saveSettings();
  }
}

// ---- state
String uid;
bool lockOn = false;
uint32_t lockOffAt = 0, lockLastEnd = 0;
bool doorClosed = false, doorRaw = false;
uint32_t doorChangedAt = 0;
uint32_t lastStatus = 0;
long samples[SMOOTH_N];
int sampleCount = 0, sampleIdx = 0;
uint32_t lastSampleAt = 0, lastHxError = 0;
bool hxOk = false;
uint32_t identifyUntil = 0;
String inbuf;

// ---- lock
void lockOff() { digitalWrite(PIN_LOCK, LOW); lockOn = false; lockLastEnd = millis(); }
void unlock(long ms) {
  if (ms < UNLOCK_MIN_MS) ms = UNLOCK_MIN_MS;
  if (ms > UNLOCK_MAX_MS) ms = UNLOCK_MAX_MS;
  if (lockOn || (lockLastEnd && millis() - lockLastEnd < UNLOCK_COOLDOWN_MS)) return;
  digitalWrite(PIN_LOCK, HIGH);
  lockOn = true;
  lockOffAt = millis() + (uint32_t)ms;
}

// ---- HX711 (channel A, gain 128): read when DOUT goes low
bool hxRead(long &value) {
  if (digitalRead(PIN_HX_DT) == HIGH) return false;
  unsigned long v = 0;
  noInterrupts();
  for (int i = 0; i < 24; i++) {
    digitalWrite(PIN_HX_SCK, HIGH); delayMicroseconds(1);
    v = (v << 1) | digitalRead(PIN_HX_DT);
    digitalWrite(PIN_HX_SCK, LOW); delayMicroseconds(1);
  }
  digitalWrite(PIN_HX_SCK, HIGH); delayMicroseconds(1);   // 25th pulse: next reading channel A, gain 128
  digitalWrite(PIN_HX_SCK, LOW);
  interrupts();
  if (v & 0x800000) v |= 0xFF000000;   // sign-extend 24-bit
  value = (long)v;
  return true;
}
bool haveRaw() { return sampleCount > 0; }
long rawAvg() {
  long long sum = 0;
  for (int i = 0; i < sampleCount; i++) sum += samples[i];
  return (long)(sum / sampleCount);
}
float grams() { return (rawAvg() - cfg.offset) / cfg.scale; }

// ---- output
void sendStatus() {
  String s = String("{\"evt\":\"status\",\"door\":\"") + (doorClosed ? "closed" : "open") + "\"";
  if (hxOk && haveRaw()) s += ",\"weight_g\":" + String(grams(), 1);
  s += "}";
  Serial.println(s);
  lastStatus = millis();
}
void sendHello() {
  Serial.println(String("{\"evt\":\"hello\",\"uid\":\"") + uid + "\",\"fw\":\"" FW_VERSION "\",\"proto\":" + PROTO +
                 ",\"board\":\"d1mini-esp8266\"}");
}
void sendError(const char *msg) { Serial.println(String("{\"evt\":\"error\",\"msg\":\"") + msg + "\"}"); }

// ---- tiny JSON field readers (commands are small and flat)
String strField(const String &line, const char *key) {
  String k = String("\"") + key + "\"";
  int i = line.indexOf(k); if (i < 0) return "";
  i = line.indexOf(':', i + k.length()); if (i < 0) return "";
  i = line.indexOf('"', i); if (i < 0) return "";
  int j = line.indexOf('"', i + 1); if (j < 0) return "";
  return line.substring(i + 1, j);
}
bool numField(const String &line, const char *key, double &out) {
  String k = String("\"") + key + "\"";
  int i = line.indexOf(k); if (i < 0) return false;
  i = line.indexOf(':', i + k.length()); if (i < 0) return false;
  i++;
  while (i < (int)line.length() && line[i] == ' ') i++;
  if (line.startsWith("true", i)) { out = 1; return true; }
  if (line.startsWith("false", i)) { out = 0; return true; }
  int j = i;
  while (j < (int)line.length() && (isdigit(line[j]) || line[j] == '-' || line[j] == '.')) j++;
  if (j == i) return false;
  out = line.substring(i, j).toFloat();
  return true;
}

void handle(const String &line) {
  if (!line.startsWith("{")) return;
  String cmd = strField(line, "cmd");
  double n;
  if (cmd == "hello") sendHello();
  else if (cmd == "status") sendStatus();
  else if (cmd == "unlock") { unlock(numField(line, "ms", n) ? (long)n : 600); }
  else if (cmd == "tare") {
    if (hxOk && haveRaw()) { cfg.offset = rawAvg(); saveSettings(); sendStatus(); }
    else sendError("hx711 not responding");
  }
  else if (cmd == "calibrate") {            // place a known weight, then {"cmd":"calibrate","grams":1000}
    if (!numField(line, "grams", n) || n < 50) { sendError("calibrate needs grams of at least 50"); return; }
    if (!(hxOk && haveRaw())) { sendError("hx711 not responding"); return; }
    float s = (rawAvg() - cfg.offset) / (float)n;
    if (s > -0.5f && s < 0.5f) { sendError("scale barely changed; check the load cell wiring"); return; }
    cfg.scale = s; saveSettings(); sendStatus();
  }
  else if (cmd == "door_invert") {           // {"cmd":"door_invert","on":true} or {"cmd":"door_invert","toggle":true}
    if (numField(line, "toggle", n) && n != 0) { cfg.doorInvert = !cfg.doorInvert; saveSettings(); doorChangedAt = 0; }
    else if (numField(line, "on", n)) { cfg.doorInvert = n != 0; saveSettings(); doorChangedAt = 0; }
    sendStatus();
  }
  else if (cmd == "identify") identifyUntil = millis() + 5000;
}

void setup() {
  // The lock must never fire: drive its pin low before anything else.
  pinMode(PIN_LOCK, OUTPUT);
  digitalWrite(PIN_LOCK, LOW);
  pinMode(PIN_LED, OUTPUT); digitalWrite(PIN_LED, HIGH);
  pinMode(PIN_DOOR, INPUT_PULLUP);
  pinMode(PIN_HX_DT, INPUT);
  pinMode(PIN_HX_SCK, OUTPUT); digitalWrite(PIN_HX_SCK, LOW);
  Serial.begin(115200);
  loadSettings();
  // The locker's ID is the chip's factory MAC address (read before Wi-Fi is switched off).
  uint8_t mac[6] = {0};
  WiFi.macAddress(mac);
  char buf[16];
  if (mac[0] | mac[1] | mac[2] | mac[3] | mac[4] | mac[5])
    snprintf(buf, sizeof buf, "%02X%02X%02X%02X%02X%02X", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  else
    snprintf(buf, sizeof buf, "ESP%06X", ESP.getChipId());
  uid = buf;
  WiFi.persistent(false);
  WiFi.mode(WIFI_OFF);
  WiFi.forceSleepBegin();
  bool raw = digitalRead(PIN_DOOR) == LOW;
  doorRaw = raw;
  doorClosed = cfg.doorInvert ? !raw : raw;
  lastSampleAt = millis();
  Serial.println();
  sendHello();
}

void loop() {
  uint32_t now = millis();

  // lock pulse end (checked first, every pass)
  if (lockOn && (int32_t)(now - lockOffAt) >= 0) lockOff();

  // serial commands
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { inbuf.trim(); handle(inbuf); inbuf = ""; }
    else if (c != '\r' && inbuf.length() < 200) inbuf += c;
  }

  // door switch, debounced; report changes right away
  bool raw = digitalRead(PIN_DOOR) == LOW;   // LOW = switch closed
  if (raw != doorRaw) { doorRaw = raw; doorChangedAt = now; }
  bool closed = cfg.doorInvert ? !doorRaw : doorRaw;
  if (closed != doorClosed && now - doorChangedAt >= DOOR_DEBOUNCE_MS) { doorClosed = closed; sendStatus(); }

  // scale
  long v;
  if (hxRead(v)) {
    samples[sampleIdx] = v; sampleIdx = (sampleIdx + 1) % SMOOTH_N;
    if (sampleCount < SMOOTH_N) sampleCount++;
    lastSampleAt = now; hxOk = true;
  } else if (now - lastSampleAt > HX_TIMEOUT_MS) {
    hxOk = false;
    if (!lastHxError || now - lastHxError > 10000) { sendError("hx711 not responding"); lastHxError = now; }
  }

  // regular status
  if (now - lastStatus >= STATUS_EVERY_MS) sendStatus();

  // identify: blink the blue LED
  if (identifyUntil && (int32_t)(identifyUntil - now) > 0) digitalWrite(PIN_LED, ((now / 150) % 2) ? HIGH : LOW);
  else { identifyUntil = 0; digitalWrite(PIN_LED, HIGH); }

  delay(1);
}
