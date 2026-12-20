#pragma once

#include <stdint.h>

// Debounce + short/long press detection.
// Pure logic: takes an already-read logic level and timestamp in ms.
//
// In its default mode, the TTP-223 already produces a fairly clean edge,
// but noise pickup over long DuPont wires is real, so debounce is kept.

enum class BtnEvent : uint8_t {
  None = 0,
  Click,      // released before LONG_MS
  LongPress,  // held for LONG_MS; fired once without waiting for release
};

class Button {
 public:
  static const uint32_t DEBOUNCE_MS = 25;
  static const uint32_t LONG_MS = 600;

  // level — current logic level (for TTP-223, pressed = true).
  BtnEvent update(bool level, uint32_t now_ms);

  bool pressed() const { return stable_; }

 private:
  bool stable_ = false;
  bool last_raw_ = false;
  uint32_t raw_change_ms_ = 0;
  uint32_t press_ms_ = 0;
  bool long_fired_ = false;
};
