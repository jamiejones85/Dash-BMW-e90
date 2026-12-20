#pragma once

#include <stdint.h>

// Finds a steering-wheel button in the frame stream without knowing its ID in advance.
//
// Why this approach: the MFL button frame is only confirmed for K-CAN (0x1D6 in
// DBC-mega-merge captures). Whether it appears on PT-CAN and in the same format
// is unknown — we have no PT-CAN logs at all. Instead of guessing, the device
// discovers it automatically on the specific car.
//
// Two-pass algorithm:
//
//   1. BASELINE. The driver does not touch anything. For each ID we accumulate
//      a mask of bits that were ever set to 1. This is the "background" —
//      everything that changes on its own.
//
//   2. HUNT. The driver holds down the desired button. We look for a bit that
//      is currently 1 and was never 1 in the baseline. To avoid catching a
//      random frame, we require CONFIRM_HITS consecutive matches.
//
// Frames not seen during baseline are ignored in the second pass — see the
// comment in observe_hunt(). This guards against false binding on table overflow.
//
// Pure logic without Arduino — verified by unit tests on the host.

struct BtnBinding {
  uint16_t id = 0;
  uint8_t byte_idx = 0;
  uint8_t mask = 0;
  bool valid = false;
};

class BtnLearn {
 public:
  // 28 IDs is enough: E90 PT-CAN carries a few dozen, and button frames
  // are almost certainly among the frequently repeating ones.
  static const uint8_t MAX_IDS = 28;

  // Track only the first four bytes: button frames are short
  // (0x1D6 is only two bytes), and RAM on the Nano is precious.
  static const uint8_t TRACK_BYTES = 4;

  // How many consecutive times a candidate must be seen to be trusted.
  static const uint8_t CONFIRM_HITS = 5;

  void reset();

  // Phase 1: accumulate background activity.
  void observe_baseline(uint16_t id, const uint8_t* d, uint8_t len);

  // How many IDs have been seen so far — for diagnostics and verifying
  // that the bus is actually talking.
  uint8_t seen_ids() const { return n_; }

  // Phase 2: look for a new bit. true — binding found and stored in result().
  bool observe_hunt(uint16_t id, const uint8_t* d, uint8_t len);

  const BtnBinding& result() const { return found_; }

  // Whether the button is pressed in this frame according to the found binding.
  static bool pressed(const BtnBinding& b, uint16_t id, const uint8_t* d,
                      uint8_t len);

 private:
  struct Entry {
    uint16_t id;
    uint8_t ever[TRACK_BYTES];
  };

  int8_t index_of(uint16_t id) const;

  Entry tbl_[MAX_IDS];
  uint8_t n_ = 0;

  BtnBinding cand_;
  uint8_t hits_ = 0;
  BtnBinding found_;
};
