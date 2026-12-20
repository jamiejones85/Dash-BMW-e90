#pragma once

#include <stdint.h>

// Diagnostic polling of ECUs over PT-CAN.
//
// Some parameters are missing from broadcast traffic, but ECUs return them on
// request. Telegrams are taken not from reverse-engineering, but from SGBD
// files in SP-Daten — see docs/diag-jobs.md for how they were extracted.
//
// WARNING: enabling polling means the device starts TRANSMITTING on the
// powertrain bus. Prior to this, the firmware ran in MCP_LISTENONLY and
// could not physically send a single frame.

namespace diag {

// Physical addressing on PT-CAN. Source: comments on PTCAN_RESP_* messages
// in DBC-mega-merge, referencing a BMW ISTA trace.
static const uint32_t DME_REQ = 0x600;
static const uint32_t DME_RESP = 0x608;

// STATUS_AN_LUFTTEMPERATUR on MEV17N46: intake air temperature.
// Service 0x30, two-byte identifier.
static const uint8_t INTAKE_PAYLOAD[] = {0x30, 0x0A, 0x01};
static const uint8_t INTAKE_PAYLOAD_LEN = 3;

// Positive response to service 0x30.
static const uint8_t POSITIVE_30 = 0x70;

}  // namespace diag

struct DiagData {
  int16_t iat_c = 0;       // intake air temperature, whole degrees
  uint32_t iat_ms = 0;
};

class Diag {
 public:
  // Polled once per second, so the staleness window is wider than broadcast.
  static const uint32_t STALE_MS = 4000;

  void reset();

  // Builds a single-frame ISO-TP request. out must be exactly 8 bytes.
  static void build_request(const uint8_t* payload, uint8_t n, uint8_t* out);

  // Parses a response. true if the frame is ours and a value was updated.
  bool apply(uint32_t id, const uint8_t* d, uint8_t len, uint32_t now_ms);

  const DiagData& data() const { return d_; }

  static bool fresh(uint32_t stamp, uint32_t now_ms) {
    return stamp != 0 && (now_ms - stamp) < STALE_MS;
  }

 private:
  DiagData d_;
};
