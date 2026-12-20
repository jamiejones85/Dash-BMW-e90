#pragma once

#include <stdint.h>

// Alert logic. Kept separate from hardware so thresholds can be
// verified by unit tests rather than warming up the engine.

enum class Alert : uint8_t {
  None = 0,
  CoolantHot,
  AtfHot,
};

namespace alerts {

static const int16_t COOLANT_HOT_C = 110;

// ZF 6HP19: operating range 60..90 °C, alarm above 130 °C.
// Threshold taken from the TEMP_GRB signal comment in DBC-mega-merge.
static const int16_t ATF_HOT_C = 130;

// The valid flags indicate whether fresh data is available. Without them, stay
// silent: scaring the driver with a reading from a dropped sensor is worse than
// saying nothing. Engine overheating takes priority over gearbox overheating.
Alert evaluate(int16_t coolant_c, bool coolant_valid, int16_t atf_c,
               bool atf_valid);

}  // namespace alerts
