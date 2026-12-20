// Diagnostic tool. Build and flash:
//   pio run -e sniffer -t upload && pio device monitor
//
// THE MAIN QUESTION IT ANSWERS: which bus are you connected to.
// An E90 has three candidates, and they look identical to the eye:
//   K-CAN   100 kbit/s — body, cluster, fuel tanks, steering wheel buttons
//   PT-CAN  500 kbit/s — engine, EGS, ATF oil temperature
//   D-CAN   500 kbit/s — diagnostics, silent until queried
//
// Phase 1 — CENSUS, twice for 10 seconds each: at 100 and at 500 kbit/s.
//   Listens silently (MCP_LISTENONLY) and sends nothing onto the bus. Counts
//   frames, builds a table of unique IDs, and matches them against marker IDs
//   with known bus ownership. Prints only the summary table: a raw dump on a
//   live PT-CAN is 1,500–2,000 frames per second, which would swamp Serial
//   at 115200.
//
//   Silence at both bitrates -> D-CAN, request/response only.
//   Traffic -> check the marker verdict at the bottom of the table.
//
// Phase 2 — PID SWEEP at 500 kbit/s. Iterates through standard mode 01 PIDs
//   (0x00..0xA0) and prints responses. Extended to 0xA0 because DBC-mega-merge
//   mentions PID 0x6C as ATF oil temperature (unconfirmed).
//
// For BMW-specific data on PT-CAN there is an addressed UDS channel:
//   DME  request 0x600 -> response 0x608
//   EGS  request 0x604 -> response 0x60C   (gearbox adaptations & calibrations)
//   DSC  request 0x612 -> response 0x61A
// Service 0x22 with the required data identifier goes over the same channel.

#include <Arduino.h>
#include <SPI.h>
#include <mcp_can.h>

#include "pins.h"

static MCP_CAN can(PIN_CAN_CS);

static const uint32_t REQ_ID = 0x7DF;
static const uint32_t CENSUS_MS = 10000;
static const uint16_t STEP_MS = 150;

// ID dictionary. 40 entries is plenty of headroom: an E90 PT-CAN typically
// carries a few dozen unique identifiers.
static const uint8_t MAX_IDS = 40;

struct Seen {
  uint16_t id;
  uint16_t count;
  uint8_t len;
  uint8_t data[8];
};

static Seen tbl[MAX_IDS];
static uint8_t n_ids = 0;
static uint32_t total_frames = 0;
static uint16_t overflow_ids = 0;  // how many IDs did not fit in the table

// Bus markers. 'P' appears only on PT-CAN, 'K' only on K-CAN,
// 'B' is on both (DME broadcasts, gateway relays). The matched set makes it
// immediately clear which bus you tapped into. Definitions from DBC-mega-merge.
struct Known {
  uint16_t id;
  char bus;
  const char* name;
};

static const Known kKnown[] = {
    {0x0B5, 'P', "EGS torque + ATF temp"},
    {0x0BA, 'P', "TransmissionData gear"},
    {0x198, 'P', "GearSelectorSwitch"},
    {0x349, 'K', "FuelLevel left/right"},
    {0x2CA, 'K', "OutsideTemp"},
    {0x1D6, 'K', "SteeringButtons"},
    {0x0AA, 'B', "AccPedal/RPM"},
    {0x1D0, 'B', "EngineData coolant/oil"},
    {0x3B4, 'B', "BatteryVoltage"},
};
static const uint8_t N_KNOWN = sizeof(kKnown) / sizeof(kKnown[0]);

static const Known* known_entry(uint16_t id) {
  for (uint8_t i = 0; i < N_KNOWN; ++i) {
    if (kKnown[i].id == id) return &kKnown[i];
  }
  return nullptr;
}

static void record(uint16_t id, uint8_t len, const uint8_t* d) {
  ++total_frames;
  for (uint8_t i = 0; i < n_ids; ++i) {
    if (tbl[i].id == id) {
      ++tbl[i].count;
      tbl[i].len = len;
      for (uint8_t k = 0; k < len && k < 8; ++k) tbl[i].data[k] = d[k];
      return;
    }
  }
  if (n_ids >= MAX_IDS) {
    ++overflow_ids;
    return;
  }
  tbl[n_ids].id = id;
  tbl[n_ids].count = 1;
  tbl[n_ids].len = len;
  for (uint8_t k = 0; k < len && k < 8; ++k) tbl[n_ids].data[k] = d[k];
  ++n_ids;
}

static void print_hex(uint8_t v) {
  if (v < 0x10) Serial.print('0');
  Serial.print(v, HEX);
}

static void reset_table() {
  n_ids = 0;
  total_frames = 0;
  overflow_ids = 0;
}

static void census(const __FlashStringHelper* label) {
  Serial.print(F("== phase 1: silent census @ "));
  Serial.print(label);
  Serial.println(F(", 10 s =="));
  const uint32_t t0 = millis();
  while (millis() - t0 < CENSUS_MS) {
    if (digitalRead(PIN_CAN_INT) != LOW) continue;
    // Library INT32U is unsigned long, not uint32_t.
    unsigned long id = 0;
    uint8_t len = 0, buf[8];
    if (can.readMsgBuf(&id, &len, buf) != CAN_OK) continue;
    record(static_cast<uint16_t>(id & 0x7FFul), len, buf);
  }

  Serial.print(F("frames: "));
  Serial.print(total_frames);
  Serial.print(F("   ~"));
  Serial.print(total_frames / (CENSUS_MS / 1000));
  Serial.print(F("/s   unique ids: "));
  Serial.println(n_ids);

  if (n_ids == 0) {
    Serial.println(F("SILENT at this bitrate."));
    return;
  }

  // Sort by descending frequency: periodic frames rise to the top,
  // rare events sink to the bottom. Selection sort, n is at most 40.
  for (uint8_t i = 0; i + 1 < n_ids; ++i) {
    uint8_t mx = i;
    for (uint8_t j = i + 1; j < n_ids; ++j)
      if (tbl[j].count > tbl[mx].count) mx = j;
    if (mx != i) {
      Seen t = tbl[i];
      tbl[i] = tbl[mx];
      tbl[mx] = t;
    }
  }

  Serial.println(F("TRAFFIC -> broadcast bus. Hardware filters required."));
  Serial.println(F("id\tcount\tdata\t\tsignal"));

  uint8_t hits_pt = 0, hits_k = 0;
  for (uint8_t i = 0; i < n_ids; ++i) {
    Serial.print(F("0x"));
    Serial.print(tbl[i].id, HEX);
    Serial.print(F("\t"));
    Serial.print(tbl[i].count);
    Serial.print(F("\t"));
    for (uint8_t k = 0; k < tbl[i].len; ++k) {
      print_hex(tbl[i].data[k]);
      Serial.print(' ');
    }
    const Known* k = known_entry(tbl[i].id);
    if (k) {
      if (k->bus == 'P') ++hits_pt;
      if (k->bus == 'K') ++hits_k;
      Serial.print(F("\t<- ["));
      Serial.print(k->bus);
      Serial.print(F("] "));
      Serial.print(k->name);
    }
    Serial.println();
  }

  Serial.print(F("markers: PT-CAN-only "));
  Serial.print(hits_pt);
  Serial.print(F(", K-CAN-only "));
  Serial.println(hits_k);
  if (hits_pt > hits_k) {
    Serial.println(F("=> PT-CAN. lib/PtCan decoders apply. ATF temp available."));
  } else if (hits_k > hits_pt) {
    Serial.println(F("=> K-CAN. lib/KCan applies. No ATF temp on this bus."));
  } else {
    Serial.println(F("=> inconclusive. Compare ids against the DBC by hand."));
  }
  if (overflow_ids) {
    Serial.print(F("WARNING: table full, ids dropped: "));
    Serial.println(overflow_ids);
  }
}

void setup() {
  Serial.begin(115200);
  // Intentionally no wait for Serial readiness: on ATmega328P,
  // HardwareSerial::operator bool() always returns true, so while (!Serial)
  // would be a no-op. It is only needed on native-USB boards (Leonardo, Micro),
  // where it would actually hang standalone boot without a PC.

  const uint8_t clk =
#if MCP2515_CRYSTAL_MHZ == 16
      MCP_16MHZ;
#else
      MCP_8MHZ;
#endif

  // Run the census at both bitrates: K-CAN runs at 100 kbit/s, PT-CAN and
  // D-CAN at 500. At the wrong bitrate the bus looks silent, so one try is
  // not enough.
  if (can.begin(MCP_ANY, CAN_100KBPS, clk) != CAN_OK) {
    Serial.println(F("MCP2515 init FAILED: check CS wiring and crystal"));
    while (true) {}
  }
  pinMode(PIN_CAN_INT, INPUT);
  can.setMode(MCP_LISTENONLY);
  census(F("100 kbit/s (K-CAN)"));

  reset_table();
  if (can.begin(MCP_ANY, CAN_500KBPS, clk) != CAN_OK) {
    Serial.println(F("MCP2515 re-init at 500k FAILED"));
    while (true) {}
  }
  can.setMode(MCP_LISTENONLY);
  census(F("500 kbit/s (PT-CAN / D-CAN)"));

  // Sweep runs at 500: diagnostics live only there.
  if (can.begin(MCP_ANY, CAN_500KBPS, clk) != CAN_OK) {
    Serial.println(F("MCP2515 re-init for sweep FAILED"));
    while (true) {}
  }
  can.setMode(MCP_NORMAL);  // normal mode is required for transmitting
  Serial.println(F("== phase 2: PID sweep 0x00..0xA0 @ 500 kbit/s =="));
}

void loop() {
  static uint8_t pid = 0x00;
  static uint32_t last = 0;

  while (digitalRead(PIN_CAN_INT) == LOW) {
    unsigned long id = 0;
    uint8_t len = 0, buf[8];
    if (can.readMsgBuf(&id, &len, buf) != CAN_OK) break;
    // In phase 2 only diagnostic responses matter; silently skip everything
    // else so PT-CAN broadcast traffic does not flood the output.
    const uint32_t clean = static_cast<uint32_t>(id) & 0x1FFFFFFFul;
    if (clean < 0x7E8 || clean > 0x7EF) continue;
    Serial.print(F("   <- 0x"));
    Serial.print(clean, HEX);
    Serial.print(F("  "));
    for (uint8_t i = 0; i < len; ++i) {
      print_hex(buf[i]);
      Serial.print(' ');
    }
    Serial.println();
  }

  if (millis() - last < STEP_MS) return;
  last = millis();

  uint8_t req[8] = {0x02, 0x01, pid, 0x55, 0x55, 0x55, 0x55, 0x55};
  Serial.print(F("-> PID 0x"));
  print_hex(pid);
  Serial.println();
  can.sendMsgBuf(REQ_ID, 0, 8, req);

  if (pid == 0xA0) {
    // Phase 3: addressed request to DME on PT-CAN. Prints the raw response
    // to verify the layout that lib/Diag currently only infers from the SGBD
    // result order rather than knowing for sure.
    Serial.println(F("== phase 3: DME intake temp, raw response =="));
    uint8_t r[8] = {0x03, 0x30, 0x0A, 0x01, 0x55, 0x55, 0x55, 0x55};
    Serial.println(F("-> 0x600  03 30 0A 01"));
    can.sendMsgBuf(0x600, 0, 8, r);
    delay(200);
    while (digitalRead(PIN_CAN_INT) == LOW) {
      unsigned long id = 0;
      uint8_t len = 0, buf[8];
      if (can.readMsgBuf(&id, &len, buf) != CAN_OK) break;
      if ((id & 0x7FFul) != 0x608) continue;
      Serial.print(F("   <- 0x608  "));
      for (uint8_t i = 0; i < len; ++i) { print_hex(buf[i]); Serial.print(' '); }
      Serial.println();
      Serial.println(F("   bytes 6-7 divided by 16 should give a sensible"));
      Serial.println(F("   intake temp; if not, the layout is different"));
    }
    Serial.println(F("== done, restarting =="));
    pid = 0x00;
  } else {
    ++pid;
  }
}
