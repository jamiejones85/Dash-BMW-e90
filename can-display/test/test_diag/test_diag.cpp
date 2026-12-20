#include <unity.h>

#include "Diag.h"

// The request telegram comes from SGBD MEV17N46 (SP-Daten 69.0) and is
// verifiable: the extraction method was confirmed on a job where the
// identifier is duplicated in a comment. However, the RESPONSE LAYOUT was
// inferred from the job's result order and has not yet been verified on a
// real car — these tests lock down what the code assumes, and will fail if
// the layout has to be adjusted. That is intentional.

static Diag g;

void setUp() { g.reset(); }
void tearDown() {}

// --- request ---

static void test_request_is_iso_tp_single_frame() {
  uint8_t b[8];
  Diag::build_request(diag::INTAKE_PAYLOAD, diag::INTAKE_PAYLOAD_LEN, b);
  TEST_ASSERT_EQUAL_UINT8(0x03, b[0]);  // payload length
  TEST_ASSERT_EQUAL_UINT8(0x30, b[1]);
  TEST_ASSERT_EQUAL_UINT8(0x0A, b[2]);
  TEST_ASSERT_EQUAL_UINT8(0x01, b[3]);
}

// --- response ---

// [len][70][0A][01][adc_hi][adc_lo][t_hi][t_lo]
static void resp(uint8_t* d, int16_t raw16) {
  d[0] = 0x07;
  d[1] = 0x70;
  d[2] = 0x0A;
  d[3] = 0x01;
  d[4] = 0x02;  // raw ADC, unused
  d[5] = 0x30;
  d[6] = static_cast<uint8_t>((raw16 >> 8) & 0xFF);
  d[7] = static_cast<uint8_t>(raw16 & 0xFF);
}

static void test_intake_typical() {
  uint8_t d[8];
  resp(d, 34 * 16);  // 34 °C
  TEST_ASSERT_TRUE(g.apply(diag::DME_RESP, d, 8, 1000));
  TEST_ASSERT_EQUAL_INT16(34, g.data().iat_c);
}

static void test_intake_below_zero() {
  uint8_t d[8];
  resp(d, -15 * 16);
  TEST_ASSERT_TRUE(g.apply(diag::DME_RESP, d, 8, 1000));
  TEST_ASSERT_EQUAL_INT16(-15, g.data().iat_c);
}

static void test_out_of_range_rejected() {
  // If the response layout turns out to be different, garbage will land here.
  // Values impossible for an intake sensor must be rejected.
  uint8_t d[8];
  resp(d, 900 * 16);
  TEST_ASSERT_FALSE(g.apply(diag::DME_RESP, d, 8, 1000));
  TEST_ASSERT_FALSE(Diag::fresh(g.data().iat_ms, 1000));
}

static void test_wrong_id_ignored() {
  uint8_t d[8];
  resp(d, 20 * 16);
  TEST_ASSERT_FALSE(g.apply(0x1D0, d, 8, 1000));
}

static void test_negative_response_ignored() {
  // 0x7F — "service not supported".
  const uint8_t d[8] = {0x03, 0x7F, 0x30, 0x11, 0, 0, 0, 0};
  TEST_ASSERT_FALSE(g.apply(diag::DME_RESP, d, 8, 1000));
}

static void test_echo_mismatch_ignored() {
  // A response for a different identifier of the same service must be ignored.
  uint8_t d[8];
  resp(d, 20 * 16);
  d[2] = 0x1C;  // voltage response, not intake temp
  TEST_ASSERT_FALSE(g.apply(diag::DME_RESP, d, 8, 1000));
}

static void test_multiframe_ignored() {
  uint8_t d[8];
  resp(d, 20 * 16);
  d[0] = 0x10;  // first frame of a multi-frame response
  TEST_ASSERT_FALSE(g.apply(diag::DME_RESP, d, 8, 1000));
}

static void test_short_frame_rejected() {
  uint8_t d[8];
  resp(d, 20 * 16);
  TEST_ASSERT_FALSE(g.apply(diag::DME_RESP, d, 4, 1000));
}

static void test_staleness() {
  uint8_t d[8];
  resp(d, 25 * 16);
  g.apply(diag::DME_RESP, d, 8, 1000);
  TEST_ASSERT_TRUE(Diag::fresh(g.data().iat_ms, 4000));
  TEST_ASSERT_FALSE(Diag::fresh(g.data().iat_ms, 6000));
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_request_is_iso_tp_single_frame);
  RUN_TEST(test_intake_typical);
  RUN_TEST(test_intake_below_zero);
  RUN_TEST(test_out_of_range_rejected);
  RUN_TEST(test_wrong_id_ignored);
  RUN_TEST(test_negative_response_ignored);
  RUN_TEST(test_echo_mismatch_ignored);
  RUN_TEST(test_multiframe_ignored);
  RUN_TEST(test_short_frame_rejected);
  RUN_TEST(test_staleness);
  return UNITY_END();
}
