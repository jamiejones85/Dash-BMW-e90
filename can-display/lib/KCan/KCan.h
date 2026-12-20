#pragma once

#include <stdint.h>

// Broadcast frame decoder for E90 K-CAN (100 kbit/s).
//
// Unlike the diagnostic bus, nothing needs to be requested here: ECUs broadcast
// continuously on their own. Pure logic without Arduino — tested on the host
// using real frames from captures.
//
// DEFINITION SOURCE: bmw_e9x_e8x1_merged.dbc from the DBC-mega-merge
// repository. All signals below are confirmed by live-car captures and an HIL
// test bench, not guessed from first principles.

namespace kcan {

static const uint32_t ID_ENGINE_DATA = 0x1D0;  // DME: coolant and oil temps
static const uint32_t ID_FUEL_LEVEL = 0x349;   // Gate1: tank sensors, liters
static const uint32_t ID_BATTERY = 0x3B4;      // DME: battery/system voltage
static const uint32_t ID_OUTSIDE_TEMP = 0x2CA; // Kombi: outside temperature

// Engine oil: on N47 diesels this byte is always 0xFF — the signal is not
// broadcast on K-CAN. This is missing data, not a read error.
static const uint8_t OIL_TEMP_ABSENT = 0xFF;

}  // namespace kcan

struct KCanData {
  int16_t coolant_c = 0;
  int16_t oil_c = 0;
  int16_t outside_c_x10 = 0;   // tenths of °C
  uint16_t volts_mv = 0;
  uint16_t fuel_left_l_x10 = 0;   // tenths of a liter
  uint16_t fuel_right_l_x10 = 0;

  uint32_t coolant_ms = 0;
  uint32_t oil_ms = 0;
  uint32_t outside_ms = 0;
  uint32_t volts_ms = 0;
  uint32_t fuel_ms = 0;
};

class KCan {
 public:
  // All listed frames broadcast faster than once per second.
  static const uint32_t STALE_MS = 2000;

  void reset();

  // true if the frame was recognized and something was updated.
  bool apply(uint32_t id, const uint8_t* d, uint8_t len, uint32_t now_ms);

  const KCanData& data() const { return d_; }

  static bool fresh(uint32_t stamp, uint32_t now_ms) {
    return stamp != 0 && (now_ms - stamp) < STALE_MS;
  }

  uint16_t fuel_total_l_x10() const {
    return d_.fuel_left_l_x10 + d_.fuel_right_l_x10;
  }

 private:
  KCanData d_;
};
