#pragma once

#include <stdint.h>

// OBD-II (ISO 15765-4) client over CAN. Pure logic without Arduino —
// builds and runs unit tests on the host.
//
// Exchange scheme: we send a request to functional address 0x7DF; one or more
// ECUs respond from 0x7E8..0x7EF. The diagnostic bus stays silent until queried,
// so passive listening is useless here.

namespace obd {

static const uint32_t REQ_ID = 0x7DF;
static const uint32_t RESP_ID_FIRST = 0x7E8;
static const uint32_t RESP_ID_LAST = 0x7EF;

static const uint8_t MODE_CURRENT = 0x01;
static const uint8_t POSITIVE_RESP = 0x41;  // MODE_CURRENT + 0x40
static const uint8_t NEGATIVE_RESP = 0x7F;

// Supported-PID bitmaps: each response is a 4-byte bitmask.
static const uint8_t PID_SUP_01_20 = 0x00;
static const uint8_t PID_SUP_21_40 = 0x20;
static const uint8_t PID_SUP_41_60 = 0x40;

static const uint8_t PID_COOLANT = 0x05;   // A-40, °C
static const uint8_t PID_IAT = 0x0F;       // A-40, °C, intake air temp
static const uint8_t PID_FUEL_PCT = 0x2F;  // A*100/255, % of tank
static const uint8_t PID_VOLTAGE = 0x42;   // (A*256+B), mV
static const uint8_t PID_OIL_TEMP = 0x5C;  // A-40, °C, not supported on all ECUs

// E90 sedan tank capacity. Standard OBD only reports percentage,
// so liters are derived from this value — accuracy reflects that.
static const uint8_t TANK_LITERS = 61;

}  // namespace obd

struct ObdData {
  int16_t coolant_c = 0;
  int16_t iat_c = 0;
  int16_t oil_c = 0;
  uint16_t volts_mv = 0;
  uint16_t fuel_pct_x10 = 0;

  // Zero means "never received".
  uint32_t coolant_ms = 0;
  uint32_t iat_ms = 0;
  uint32_t oil_ms = 0;
  uint32_t volts_ms = 0;
  uint32_t fuel_ms = 0;
};

class Obd {
 public:
  // Polled round-robin, so the staleness window is wider than broadcast.
  static const uint32_t STALE_MS = 3000;

  void reset();

  // Builds a single-frame Mode 01 request. out must be exactly 8 bytes.
  static void build_request(uint8_t pid, uint8_t* out);

  // Parses a response frame. true if the frame is ours and something updated.
  bool apply(uint32_t id, const uint8_t* d, uint8_t len, uint32_t now_ms);

  const ObdData& data() const { return d_; }

  // Whether the supported-PID map has been received for block 0..2 (0x00, 0x20, 0x40).
  bool have_map(uint8_t block) const;
  bool any_map() const;

  // Whether a PID is supported. Until at least one map arrives, return true —
  // otherwise polling would never start at boot.
  bool supported(uint8_t pid) const;

  static bool fresh(uint32_t stamp, uint32_t now_ms) {
    return stamp != 0 && (now_ms - stamp) < STALE_MS;
  }

  // Liters derived from percentage. Returns tenths to avoid pulling in float.
  uint16_t fuel_liters_x10() const;

 private:
  ObdData d_;
  uint32_t sup_[3] = {0, 0, 0};
  uint8_t map_seen_ = 0;  // bitmask of received maps
};
