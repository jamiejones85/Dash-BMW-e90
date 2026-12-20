#pragma once

#include <stdint.h>

#include <clib/u8g2.h>

#include "Alerts.h"

// Screen rendering. Intentionally uses the u8g2 C API instead of the Arduino
// wrapper so the exact same code builds for both AVR and the host. That way
// the simulator (sim/) renders the real firmware output rather than a mockup
// that would drift from the code over time.

// Screens are cycled with a steering-wheel button. The first is an overview,
// followed by individual parameters shown large.
enum class ScreenId : uint8_t {
  All = 0,   // all parameters at once
  Coolant,   // coolant temperature with icon
  Voltage,   // battery/system voltage
  COUNT
};

// Steering-wheel button learning is drawn as an overlay over everything else.
enum class LearnPhase : uint8_t {
  None = 0,
  Baseline,  // touch nothing, accumulate background
  Hold,      // hold the desired button
  Saved,     // binding saved
  Failed     // not found, running without a button
};

struct ScreenData {
  ScreenId screen = ScreenId::All;
  LearnPhase learn = LearnPhase::None;
  uint8_t learn_secs = 0;

  bool can_ok = true;
  Alert alert = Alert::None;

  int16_t coolant_c = 0;
  bool coolant_ok = false;

  int16_t atf_c = 0;
  bool atf_ok = false;

  int16_t oil_c = 0;
  bool oil_ok = false;

  uint16_t volts_mv = 0;
  bool volts_ok = false;

  // Intake air temp and fuel have not been found on PT-CAN yet: keep slots
  // in the layout so future discovery can simply populate them.
  int16_t iat_c = 0;
  bool iat_ok = false;

  uint16_t fuel_total_l_x10 = 0;
  bool fuel_ok = false;

  uint16_t fuel_left_l_x10 = 0;
  uint16_t fuel_right_l_x10 = 0;
  bool tanks_ok = false;
};

// Draws a full frame, including the page loop. In page mode (AVR)
// it loops eight times; in full-buffer mode (host), once.
void screen_draw(u8g2_t* u, const ScreenData& d);
