#pragma once

// Arduino Nano V3.0 (ATmega328P) pinout.
//
// Reserved by hardware — do not touch:
//   D11 MOSI, D12 MISO, D13 SCK  — SPI to MCP2515
//   A4 SDA, A5 SCL               — I2C to OLED (0x3C)

// --- MCP2515 (CAN) ---
static const uint8_t PIN_CAN_CS = 10;
static const uint8_t PIN_CAN_INT = 2;  // INT0, must be pin 2 or 3

// --- Addressable LED WS2812B ---
// Only one is used in this build. Count barely affects memory:
// 3 bytes of RAM per LED, while FastLED itself costs ~3 KB of flash.
static const uint8_t PIN_LEDS = 6;
static const uint8_t NUM_LEDS = 1;

// --- Passive buzzer KY-006 ---
// On AVR, tone() always claims Timer2 regardless of the pin.
static const uint8_t PIN_BUZZER = 9;

// --- Reserved for expansion ---
// Currently unused. TTP-223 touch buttons: active-HIGH output,
// no pull-up/pull-down needed. BME280 shares the same I2C bus
// (address 0x76 or 0x77) and requires no extra pins.
static const uint8_t PIN_BTN[4] = {3, 4, 5, 7};
static const uint8_t NUM_BTNS = 4;
