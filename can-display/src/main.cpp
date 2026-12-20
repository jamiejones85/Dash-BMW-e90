#include <Arduino.h>
#include <SPI.h>
#include <Wire.h>
#include <avr/wdt.h>
#include <EEPROM.h>

#include <FastLED.h>
#include <U8g2lib.h>
#include <mcp_can.h>

#include "Alerts.h"
#include "BtnLearn.h"
#include "Diag.h"
#include "Buttons.h"
#include "PtCan.h"
#include "Screen.h"
#include "pins.h"

// U8g2 page mode: 128-byte buffer instead of 1024. The full-frame buffer
// does not fit on the Nano together with everything else.
static U8G2_SSD1306_128X64_NONAME_1_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);

static MCP_CAN can(PIN_CAN_CS);
static CRGB leds[NUM_LEDS];

static PtCan pt;
static Diag dg;

// Poll intake temp once per second: no need to do it faster, and we avoid unnecessary bus traffic.
static const uint16_t DIAG_PERIOD_MS = 1000;
static uint32_t diag_last_ms = 0;

static const uint16_t BLINK_MS = 400;

// --- steering wheel button ---

// The button frame ID is not known in advance: we have not confirmed it on
// PT-CAN. The device discovers it automatically on first power-up and stores
// the binding in EEPROM. Algorithm details are in lib/BtnLearn.
static const uint16_t EE_ADDR = 0;
static const uint8_t EE_MAGIC = 0xB7;   // change when record format changes

static const uint16_t LEARN_BASELINE_MS = 15000;
static const uint16_t LEARN_HOLD_MS = 30000;
static const uint16_t LEARN_SAVED_MS = 2000;

static BtnLearn learner;
static BtnBinding binding;
static Button wheel_btn;

static LearnPhase learn_phase = LearnPhase::None;
static uint32_t learn_t0 = 0;
static ScreenId screen = ScreenId::All;

static void ee_load() {
  uint8_t magic = EEPROM.read(EE_ADDR);
  if (magic != EE_MAGIC) return;
  uint8_t lo = EEPROM.read(EE_ADDR + 1);
  uint8_t hi = EEPROM.read(EE_ADDR + 2);
  BtnBinding b;
  b.id = static_cast<uint16_t>(lo) | (static_cast<uint16_t>(hi) << 8);
  b.byte_idx = EEPROM.read(EE_ADDR + 3);
  b.mask = EEPROM.read(EE_ADDR + 4);
  // An empty mask makes no sense — treat the record as corrupted.
  if (b.mask == 0) return;
  b.valid = true;
  binding = b;
}

static void ee_save(const BtnBinding& b) {
  EEPROM.update(EE_ADDR + 1, static_cast<uint8_t>(b.id & 0xFF));
  EEPROM.update(EE_ADDR + 2, static_cast<uint8_t>(b.id >> 8));
  EEPROM.update(EE_ADDR + 3, b.byte_idx);
  EEPROM.update(EE_ADDR + 4, b.mask);
  EEPROM.update(EE_ADDR, EE_MAGIC);   // write magic last
}

static bool can_ok = false;
static Alert cur_alert = Alert::None;

// Frames we care about. The MCP2515 has six hardware filters; three are
// used, and the rest duplicate the last one for now. The free slots are
// headroom for what sniffing discovers (intake temp, fuel).
static const uint32_t kWanted[] = {
    ptcan::ID_EGS_TORQUE,  // 0x0B5 ATF oil temperature
    ptcan::ID_ENGINE_DATA, // 0x1D0 coolant and engine oil
    ptcan::ID_BATTERY,     // 0x3B4 voltage
    diag::DME_RESP,        // 0x608 DME response to our intake temp request
};
static const uint8_t N_WANTED = sizeof(kWanted) / sizeof(kWanted[0]);

static void setup_can() {
  const uint8_t clk =
#if MCP2515_CRYSTAL_MHZ == 16
      MCP_16MHZ;
#else
      MCP_8MHZ;
#endif

  // PT-CAN is 500 kbit/s.
  can_ok = (can.begin(MCP_ANY, CAN_500KBPS, clk) == CAN_OK);
  if (!can_ok) return;

  // Filters are mandatory here: PT-CAN produces roughly 1,500 frames per
  // second, the MCP2515 has only two receive buffers, and the Nano drains
  // them over SPI. Overflow would be silent — frames would simply be lost.
  // Mask 0x7FF means an exact match on all 11 bits.
  can.init_Mask(0, 0, 0x07FF);
  can.init_Mask(1, 0, 0x07FF);

  // During learning the filters must stay open: we do not yet know which
  // frame carries the button. A zero mask means "accept everything".
  if (learn_phase != LearnPhase::None) {
    can.init_Mask(0, 0, 0x0000);
    can.init_Mask(1, 0, 0x0000);
  } else {
    // RXB0 is served by filters 0..1, RXB1 by filters 2..5.
    // An unused filter would let everything through, so extra slots duplicate
    // the last wanted ID. A learned button frame takes a free slot.
    for (uint8_t i = 0; i < 6; ++i) {
      uint32_t id = kWanted[i < N_WANTED ? i : N_WANTED - 1];
      if (i == N_WANTED && binding.valid) id = binding.id;
      can.init_Filt(i, 0, id);
    }
  }

  // NORMAL, not LISTENONLY: the device polls DME for intake temperature,
  // which requires transmitting. This is an intentional change in posture —
  // before polling was added, the firmware physically could not send a frame.
  // Exactly one request per second; see docs/diag-jobs.md.
  can.setMode(MCP_NORMAL);
  pinMode(PIN_CAN_INT, INPUT);
}

// Button level updates only when its frame arrives. Clearing it on every
// loop() iteration would be wrong: frames are periodic, the level stays
// unchanged between them, and resetting it would cause false releases.
static bool btn_level = false;

static void poll_rx() {
  const uint32_t now = millis();
  while (digitalRead(PIN_CAN_INT) == LOW) {
    // Type dictated by the library: INT32U is unsigned long, not uint32_t.
    // They match on AVR, but not on 32-bit platforms.
    unsigned long id = 0;
    uint8_t len = 0, buf[8];
    if (can.readMsgBuf(&id, &len, buf) != CAN_OK) break;
    const uint16_t cid = static_cast<uint16_t>(id & 0x7FFul);

    pt.apply(cid, buf, len, now);
    dg.apply(cid, buf, len, now);

    if (learn_phase == LearnPhase::Baseline) {
      learner.observe_baseline(cid, buf, len);
    } else if (learn_phase == LearnPhase::Hold) {
      if (learner.observe_hunt(cid, buf, len)) {
        binding = learner.result();
        ee_save(binding);
        learn_phase = LearnPhase::Saved;
        learn_t0 = now;
      }
    } else if (binding.valid && cid == binding.id) {
      btn_level = BtnLearn::pressed(binding, cid, buf, len);
    }
  }
}

static void poll_diag() {
  const uint32_t now = millis();
  if (!can_ok || learn_phase != LearnPhase::None) return;
  if (now - diag_last_ms < DIAG_PERIOD_MS) return;
  diag_last_ms = now;

  uint8_t req[8];
  Diag::build_request(diag::INTAKE_PAYLOAD, diag::INTAKE_PAYLOAD_LEN, req);
  can.sendMsgBuf(diag::DME_REQ, 0, 8, req);
}

static void update_alerts() {
  const uint32_t now = millis();
  const PtCanData& d = pt.data();

  cur_alert = alerts::evaluate(d.coolant_c, PtCan::fresh(d.coolant_ms, now),
                               d.atf_c, PtCan::fresh(d.atf_ms, now));

  // Desired LED state: 0 off, 1 red (engine),
  // 2 orange (gearbox). Slow blink with period BLINK_MS.
  uint8_t want = 0;
  if (cur_alert != Alert::None && (now / BLINK_MS) % 2)
    want = (cur_alert == Alert::CoolantHot) ? 1 : 2;

  // IMPORTANT: FastLED.show() disables interrupts on AVR for the entire
  // transfer. Calling it on every loop() pass would keep interrupts off
  // almost continuously: millis() starts lagging (breaking all staleness
  // logic), tone() breaks, and I2C reception suffers. So only call it on
  // state changes — a couple of times per second instead of thousands.
  static uint8_t shown = 0xFF;
  if (want != shown) {
    shown = want;
    fill_solid(leds, NUM_LEDS,
               want == 0 ? CRGB::Black
                         : (want == 1 ? CRGB::Red : CRGB::OrangeRed));
    FastLED.show();
  }

  static Alert prev = Alert::None;
  if (cur_alert != Alert::None && prev != cur_alert) {
    tone(PIN_BUZZER, cur_alert == Alert::CoolantHot ? 2000 : 1500, 200);
  }
  prev = cur_alert;
}

static void poll_learn() {
  if (learn_phase == LearnPhase::None) return;
  const uint32_t now = millis();

  switch (learn_phase) {
    case LearnPhase::Baseline:
      if (now - learn_t0 >= LEARN_BASELINE_MS) {
        learn_phase = LearnPhase::Hold;
        learn_t0 = now;
      }
      break;

    case LearnPhase::Hold:
      // Press is caught in poll_rx; we only reach here on timeout.
      if (now - learn_t0 >= LEARN_HOLD_MS) {
        learn_phase = LearnPhase::Failed;
        learn_t0 = now;
      }
      break;

    case LearnPhase::Saved:
    case LearnPhase::Failed:
      if (now - learn_t0 >= LEARN_SAVED_MS) {
        learn_phase = LearnPhase::None;
        // Learning ran with open filters; now narrow reception back down
        // to the wanted frames and include the learned button frame.
        setup_can();
      }
      break;

    default:
      break;
  }
}

static void poll_button() {
  if (!binding.valid || learn_phase != LearnPhase::None) return;
  if (wheel_btn.update(btn_level, millis()) == BtnEvent::Click) {
    screen = static_cast<ScreenId>(
        (static_cast<uint8_t>(screen) + 1) %
        static_cast<uint8_t>(ScreenId::COUNT));
  }
}

// All layout lives in lib/Screen using the u8g2 C API — the host simulator
// runs the exact same code (see sim/), so the rendering matches hardware.
static void draw() {
  const uint32_t now = millis();
  const PtCanData& d = pt.data();

  ScreenData sd;
  sd.screen = screen;
  sd.learn = learn_phase;
  sd.learn_secs = (learn_phase == LearnPhase::Baseline)
                      ? static_cast<uint8_t>((LEARN_BASELINE_MS -
                                              (now - learn_t0)) / 1000)
                      : 0;
  sd.can_ok = can_ok;
  sd.alert = cur_alert;

  sd.coolant_c = d.coolant_c;
  sd.coolant_ok = PtCan::fresh(d.coolant_ms, now);
  sd.atf_c = d.atf_c;
  sd.atf_ok = PtCan::fresh(d.atf_ms, now);
  sd.oil_c = d.oil_c;
  sd.oil_ok = PtCan::fresh(d.oil_ms, now);
  sd.volts_mv = d.volts_mv;
  sd.volts_ok = PtCan::fresh(d.volts_ms, now);
  sd.iat_c = dg.data().iat_c;
  sd.iat_ok = Diag::fresh(dg.data().iat_ms, now);

  // Fuel stays empty: KOMBI is not on PT-CAN, and the scaling of the
  // STATUS_TANKINHALT response is not documented in SGBD. See docs/diag-jobs.md.
  sd.fuel_ok = false;
  sd.tanks_ok = false;

  screen_draw(oled.getU8g2(), sd);
}

void setup() {
  pinMode(PIN_BUZZER, OUTPUT);

  oled.begin();
  Wire.setClock(400000);

  FastLED.addLeds<WS2812B, PIN_LEDS, GRB>(leds, NUM_LEDS);
  FastLED.setBrightness(60);
  fill_solid(leds, NUM_LEDS, CRGB::Black);
  FastLED.show();

  ee_load();
  // No binding yet — first power-up, enter learning mode.
  if (!binding.valid) {
    learn_phase = LearnPhase::Baseline;
    learn_t0 = millis();
    learner.reset();
  }

  setup_can();

  // Enable the watchdog last: display and MCP2515 init must not trigger it.
  // The device runs unattended in the car, where nobody will reset a hung unit.
  //
  // This is safe specifically because the board uses the new bootloader
  // (Optiboot, board = nanoatmega328new): it clears WDRF and disables the
  // watchdog on startup. The old bootloader entered an infinite reset loop
  // after a WDT reset.
  wdt_enable(WDTO_2S);
}

void loop() {
  wdt_reset();

  poll_rx();
  poll_diag();
  poll_learn();
  poll_button();
  update_alerts();

  static uint32_t draw_ms = 0;
  const uint32_t now = millis();
  if (now - draw_ms >= 100) {
    draw_ms = now;
    draw();
  }
}
