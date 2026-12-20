// ==============================================================================
//  BMW E90 Instrument Cluster (KOMBI) Bench Emulator
//  Bench emulator for the BMW E90 instrument cluster (K-CAN 100 kbps)
// ==============================================================================
//  Allows powering up the instrument cluster on a bench without the vehicle:
//  - Ignition frame 0x130 (wake-up and Kl.15 keep-alive)
//  - Engine RPM 0x0AA (tachometer)
//  - Vehicle speed 0x1A6 (speedometer)
//  - Automatic transmission selector mode 0x1D2 (P, R, N, D, M1..M8)
//  - ACC indication 0x190/0x193 (car silhouette and 4 distance bars for Shift-Light)
//
//  Serial Monitor controls (115200 baud):
//    w / s - increase / decrease RPM (+/- 500 RPM)
//    p, r, n, d, m - switch transmission mode
//    1 .. 8 - select gear in M mode
//    a - cycle ACC bars (0 -> 1 -> 2 -> 3 -> 4 -> strobe)
//    t - auto-test (0..7000 RPM sweep to test the shift light)
// ==============================================================================

#include <SPI.h>
#include <mcp_can.h>

// ------------------------------------------------------------------------------
// Hardware configuration
// ------------------------------------------------------------------------------
#define CAN_CS_PIN    10     // MCP2515 CS pin (typically D10 on Nano)
#define CAN_OSC_8MHZ  1      // 1 if the board has an 8 MHz crystal, 0 if 16 MHz

#if CAN_OSC_8MHZ
  #define MCP_CLOCK_SETTING MCP_8MHZ
#else
  #define MCP_CLOCK_SETTING MCP_16MHZ
#endif

MCP_CAN CAN(CAN_CS_PIN);

// ------------------------------------------------------------------------------
// Bench state variables
// ------------------------------------------------------------------------------
bool sweepMode = false;
int  targetRpm = 0;
int  speedKmh  = 0;

// Transmission modes:
// 0=P, 1=R, 2=N, 3=D, 4=M
uint8_t gearMode = 3;  // Default: 'D'
uint8_t currentGear = 1; // Gear 1..8

// ACC bar stages:
// 0=off, 1=1 bar, 2=2 bars, 3=3 bars, 4=all 4, 5=strobe
uint8_t accBars = 0;
bool accBlinkState = false;

// Frame transmission timers
unsigned long last100ms = 0;
unsigned long last200ms = 0;
unsigned long lastSweep = 0;
uint8_t aliveCounterAA  = 0;

// ------------------------------------------------------------------------------
// CAN transmission helper functions
// ------------------------------------------------------------------------------

// 0x130: Car Access System (CAS) - ignition and key status
void sendIgnitionStatus() {
    // Byte 0: 0x45 (Kl.15 ON, engine running), Byte 1: 0x40 (key inserted)
    unsigned char frame[8] = { 0x45, 0x40, 0x20, 0x8F, 0xFE, 0x00, 0x00, 0x00 };
    CAN.sendMsgBuf(0x130, 0, 8, frame);
}

// 0x0AA: Engine RPM (DME)
void sendEngineRpm(int rpm) {
    if (rpm < 0) rpm = 0;
    if (rpm > 8000) rpm = 8000;
    uint16_t rawRpm = (uint16_t)(rpm * 4); // scale factor 0.25 RPM

    aliveCounterAA = (aliveCounterAA + 1) & 0x0E;

    unsigned char frame[8] = { 0 };
    frame[0] = 0xFE; // Dummy CRC/status
    frame[1] = aliveCounterAA | 0x01;
    frame[2] = 0x00;
    frame[3] = 0x00;
    frame[4] = rawRpm & 0xFF;
    frame[5] = (rawRpm >> 8) & 0xFF;
    frame[6] = 0x00;
    frame[7] = 0x00;

    CAN.sendMsgBuf(0x0AA, 0, 8, frame);
}

// 0x1A6: Vehicle speed (DSC)
void sendVehicleSpeed(int kmh) {
    if (kmh < 0) kmh = 0;
    uint16_t rawSpeed = (uint16_t)(kmh * 10);

    unsigned char frame[8] = { 0 };
    frame[0] = rawSpeed & 0xFF;
    frame[1] = (rawSpeed >> 8) & 0x0F;
    frame[2] = rawSpeed & 0xFF;
    frame[3] = (rawSpeed >> 8) & 0x0F;
    frame[4] = 0x00;
    frame[5] = 0x00;
    frame[6] = 0x00;
    frame[7] = 0x00;

    CAN.sendMsgBuf(0x1A6, 0, 8, frame);
}

// 0x1D2: Automatic transmission selector and gear number
void sendGearSelection(uint8_t mode, uint8_t gear) {
    unsigned char frame[5] = { 0 };

    // Byte 0: display mode
    // 0x0B = P, 0x0D = R, 0x0E = N, 0x07 = D, 0x5C = M/S
    switch (mode) {
        case 0: frame[0] = 0x0B; break; // P
        case 1: frame[0] = 0x0D; break; // R
        case 2: frame[0] = 0x0E; break; // N
        case 3: frame[0] = 0x07; break; // D
        case 4: frame[0] = 0x5C; break; // M
        default: frame[0] = 0x07; break;
    }

    // Byte 1: low bits - gear number (1..8)
    if (mode == 4) { // Manual
        frame[1] = (gear & 0x0F);
    } else {
        frame[1] = 0x00;
    }

    frame[2] = 0x00;
    frame[3] = 0x00;
    frame[4] = 0x00;

    CAN.sendMsgBuf(0x1D2, 0, 5, frame);
}

// 0x190: ACC indication (bars and car silhouette)
void sendAccStatus(uint8_t bars, bool blink) {
    unsigned char frame[8] = { 0 };

    // If strobe is active and currently in the off half-cycle
    if (bars == 5 && !blink) {
        CAN.sendMsgBuf(0x190, 0, 8, frame);
        return;
    }

    uint8_t stage = (bars == 5) ? 4 : bars;

    // Byte 0: bar display bits (1..4)
    // Byte 1: car silhouette flag
    if (stage > 0) {
        frame[0] = 0x08 | (stage & 0x07); // Bar status
        frame[1] = 0x40;                  // Active ACC car silhouette flag
        frame[2] = (stage * 25);          // Distance
    }

    CAN.sendMsgBuf(0x190, 0, 8, frame);
}

// ------------------------------------------------------------------------------
// Setup
// ------------------------------------------------------------------------------
void setup() {
    Serial.begin(115200);
    while (!Serial) { delay(10); }

    Serial.println(F("\n========================================"));
    Serial.println(F(" BMW E90 KOMBI Bench Simulator"));
    Serial.println(F("========================================"));

    // Initialize MCP2515 at 100 kbps (K-CAN)
    if (CAN.begin(MCP_ANY, CAN_100KBPS, MCP_CLOCK_SETTING) == CAN_OK) {
        Serial.println(F("[OK] CAN controller initialized (100 kbps)"));
    } else {
        Serial.println(F("[ERROR] Failed to initialize MCP2515!"));
        Serial.println(F("Check SPI wiring and crystal oscillator (8 or 16 MHz)."));
        while (1) { delay(500); }
    }

    CAN.setMode(MCP_NORMAL);

    Serial.println(F("\nControl commands:"));
    Serial.println(F("  w / s  - Tachometer RPM (+/- 500 RPM)"));
    Serial.println(F("  p/r/n/d/m - Transmission selector (P, R, N, D, M)"));
    Serial.println(F("  1 .. 8 - Gear selection in M mode"));
    Serial.println(F("  a      - ACC bar test (0..4 and strobe)"));
    Serial.println(F("  t      - Automatic RPM sweep 0..7000"));
    Serial.println(F("----------------------------------------\n"));
}

// ------------------------------------------------------------------------------
// Main loop
// ------------------------------------------------------------------------------
void loop() {
    unsigned long now = millis();

    // 1. Handle commands from Serial Monitor
    if (Serial.available()) {
        char c = (char)Serial.read();
        switch (c) {
            case 'w': case 'W':
                sweepMode = false;
                targetRpm = min(targetRpm + 500, 7500);
                speedKmh = targetRpm / 50;
                Serial.print(F("RPM: ")); Serial.println(targetRpm);
                break;
            case 's': case 'S':
                sweepMode = false;
                targetRpm = max(targetRpm - 500, 0);
                speedKmh = targetRpm / 50;
                Serial.print(F("RPM: ")); Serial.println(targetRpm);
                break;
            case 'p': case 'P': gearMode = 0; Serial.println(F("Mode: [P]")); break;
            case 'r': case 'R': gearMode = 1; Serial.println(F("Mode: [R]")); break;
            case 'n': case 'N': gearMode = 2; Serial.println(F("Mode: [N]")); break;
            case 'd': case 'D': gearMode = 3; Serial.println(F("Mode: [D]")); break;
            case 'm': case 'M': gearMode = 4; Serial.println(F("Mode: [M]")); break;
            case '1': case '2': case '3': case '4':
            case '5': case '6': case '7': case '8':
                gearMode = 4; // Switch to Manual
                currentGear = c - '0';
                Serial.print(F("Gear: M")); Serial.println(currentGear);
                break;
            case 'a': case 'A':
                accBars = (accBars + 1) % 6;
                Serial.print(F("ACC stage: ")); Serial.println(accBars);
                break;
            case 't': case 'T':
                sweepMode = !sweepMode;
                Serial.print(F("Auto-Sweep: ")); Serial.println(sweepMode ? F("ON") : F("OFF"));
                break;
        }
    }

    // 2. Auto-sweep logic for shift-light demonstration
    if (sweepMode && (now - lastSweep >= 50)) {
        lastSweep = now;
        static int sweepDir = 100;
        targetRpm += sweepDir;
        if (targetRpm >= 7000) { sweepDir = -150; }
        if (targetRpm <= 800)  { sweepDir = 100; }
        speedKmh = targetRpm / 50;

        // Automatic shift-light by RPM:
        if (targetRpm >= 6200)      accBars = 5; // strobe
        else if (targetRpm >= 6000) accBars = 3;
        else if (targetRpm >= 5500) accBars = 2;
        else if (targetRpm >= 5000) accBars = 1;
        else                        accBars = 0;
    }

    // 3. Send fast frames (every 100 ms)
    if (now - last100ms >= 100) {
        last100ms = now;
        sendIgnitionStatus();
        sendEngineRpm(targetRpm);
        sendVehicleSpeed(speedKmh);
        sendGearSelection(gearMode, currentGear);
    }

    // 4. Send slow frames (every 200 ms) and strobe toggle
    if (now - last200ms >= 200) {
        last200ms = now;
        accBlinkState = !accBlinkState;
        sendAccStatus(accBars, accBlinkState);
    }
}
