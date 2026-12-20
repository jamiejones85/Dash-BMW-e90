#pragma once

#include <stdint.h>

// Broadcast frame decoder for E90 PT-CAN (500 kbit/s).
//
// PT-CAN is the powertrain bus: DME, EGS, DSC. Unlike the diagnostic bus,
// ECUs broadcast on their own and nothing needs to be requested. Its main
// advantage for us: this is the only bus carrying automatic transmission oil temp.
//
// DEFINITION SOURCE: bmw_e9x_e8x1_merged.dbc (DBC-mega-merge).
// The DME frames (0x1D0, 0x3B4) are confirmed by real captures — the gateway
// relays them onto K-CAN, where the logs were recorded. The EGS frame (0x0B5)
// is not forwarded to K-CAN, so it is verified only against the DBC: bit widths
// and formulas come from there, but we have no live-car bytes for it.

namespace ptcan {

static const uint32_t ID_EGS_TORQUE = 0x0B5;   // EGS: ATF temperature
static const uint32_t ID_ENGINE_DATA = 0x1D0;  // DME: coolant and oil temps
static const uint32_t ID_BATTERY = 0x3B4;      // DME: battery/system voltage

// Engine oil: on N47 diesels this byte is always 0xFF. On petrol engines
// (including N46) it carries a real value.
static const uint8_t OIL_TEMP_ABSENT = 0xFF;

// ST_OTMP_GRB — gearbox overheat status computed by the EGS itself.
static const uint8_t GEARBOX_TEMP_OK = 0;

}  // namespace ptcan

struct PtCanData {
  int16_t coolant_c = 0;
  int16_t oil_c = 0;
  int16_t atf_c = 0;
  uint16_t volts_mv = 0;
  uint8_t gearbox_temp_st = 0;  // ST_OTMP_GRB, 0 = normal

  uint32_t coolant_ms = 0;
  uint32_t oil_ms = 0;
  uint32_t atf_ms = 0;
  uint32_t volts_ms = 0;
};

class PtCan {
 public:
  // Listed frames broadcast faster than once every 100 ms.
  static const uint32_t STALE_MS = 1000;

  void reset();

  // true if the frame was recognized and something was updated.
  bool apply(uint32_t id, const uint8_t* d, uint8_t len, uint32_t now_ms);

  const PtCanData& data() const { return d_; }

  static bool fresh(uint32_t stamp, uint32_t now_ms) {
    return stamp != 0 && (now_ms - stamp) < STALE_MS;
  }

 private:
  PtCanData d_;
};
