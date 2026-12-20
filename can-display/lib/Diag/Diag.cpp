#include "Diag.h"

void Diag::reset() { d_ = DiagData(); }

void Diag::build_request(const uint8_t* payload, uint8_t n, uint8_t* out) {
  if (out == nullptr || payload == nullptr || n > 7) return;
  // ISO-TP single frame: high nibble 0, low nibble is length.
  out[0] = n & 0x0F;
  for (uint8_t i = 0; i < n; ++i) out[1 + i] = payload[i];
  // Trailing bytes are conventionally padded; reception is unaffected.
  for (uint8_t i = 1 + n; i < 8; ++i) out[i] = 0x55;
}

bool Diag::apply(uint32_t id, const uint8_t* d, uint8_t len, uint32_t now_ms) {
  if (d == nullptr || id != diag::DME_RESP || len < 3) return false;

  const uint8_t pci = d[0];
  if ((pci & 0xF0) != 0x00) return false;  // multi-frame responses not needed
  const uint8_t n = pci & 0x0F;
  if (n < 3 || static_cast<uint16_t>(n) + 1 > len) return false;

  if (d[1] != diag::POSITIVE_30) return false;
  // Identifier echo: verify this response matches our request.
  if (d[2] != diag::INTAKE_PAYLOAD[1] || d[3] != diag::INTAKE_PAYLOAD[2])
    return false;

  // RESPONSE LAYOUT IS INFERRED, NOT CONFIRMED. From the SGBD we know the job
  // returns two 2-byte values in order: first the raw sensor ADC voltage,
  // then temperature. We assume they appear in the frame in the same order
  // right after the identifier echo. Needs one live-car run to verify: intake
  // temperature on a warmed-up car should look plausible.
  if (n < 7) return false;
  const uint8_t* p = d + 4;  // skip echo 0x0A 0x01

  // Temperature: signed 16-bit, step 1/16 °C.
  // Range from SGBD: -2047.9375 .. 2047.9375 over two bytes — exactly
  // division by 16.
  const int16_t raw =
      static_cast<int16_t>((static_cast<uint16_t>(p[2]) << 8) | p[3]);
  const int16_t c = static_cast<int16_t>(raw / 16);

  // Reject blatantly impossible values: a car intake sensor never falls
  // outside this range, whereas garbage from a wrong layout easily does.
  if (c < -60 || c > 150) return false;

  d_.iat_c = c;
  d_.iat_ms = now_ms;
  return true;
}
