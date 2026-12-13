// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// Revision: RevA, the only revision made. Module ESP32-S3-MINI-1-N8:
// 8 MB flash, NO PSRAM. (A RevB with an ESP32-S3-WROOM-1-N8R8 was planned and
// never built.)
//
// ESP32-S3 Custom PCB Characteristics:
// - Dual core Xtensa LX7 @ 240MHz
// - GPIOs 0-48 (49 total)
// - 3x UART, 2x I2C, 4x SPI, 8x PWM
// - 8x RMT channels (for FastLED)
// - Built-in USB Serial/JTAG on GPIO 19/20
// - Strapping pins: GPIO 0, 3, 45, 46
// - eFuse support for printer and LED power control
//
// Every pin is hard-wired on RevA: the firmware uses these constants and
// ignores any pin stored in NVS; the settings API refuses pin changes.
//
// GPIO Safety Guide:
// - Valid: the GPIOs the MINI-1 module breaks out, 0-21 and 35-48. GPIO 22-25
//          do not exist on the S3, and 26-34 are wired to the module's flash.
// - AVOID: 0 (strapping), 3 (strapping), 19 (USB D-), 20 (USB D+),
//          45 (strapping), 46 (strapping)
// - RESERVED: wired to one fixed function on the board (eFuse enables 9, 10;
//          printer DTR 15, TX 43, RX 44; status LED 16)

#ifndef ESP32S3_CUSTOM_PCB_H
#define ESP32S3_CUSTOM_PCB_H

#define BOARD_NAME "ESP32-S3-custom-PCB"
#define BOARD_MAX_GPIO 48

// eFuse GPIO pins for power control
#define BOARD_EFUSE_PRINTER_PIN 9
#define BOARD_EFUSE_LED_PIN 10

#define BOARD_LED_STRIP_PIN 14      // Safe (custom PCB LED strip data)
#define BOARD_PRINTER_TX_PIN 43     // Safe (UART TX to printer RX)
#define BOARD_PRINTER_RX_PIN 44     // Safe (UART RX from printer TX)
#define BOARD_PRINTER_DTR_PIN 15    // Safe (DTR for hardware flow control)
#define BOARD_STATUS_LED_PIN 16     // Safe (WS2812 RGB status LED)

// Button pins, numbered facing the printer: 1 front-left (J6, GPIO8), 2 back-left (J5, GPIO7),
// 3 back-right (J4, GPIO6), 4 front-right (J3, GPIO5)
static constexpr int BOARD_BUTTON_PINS[4] = {8, 7, 6, 5};

// GPIO types
enum GPIOType {
    GPIO_TYPE_SAFE = 0,     // Safe to use
    GPIO_TYPE_AVOID = 1,    // Should avoid (strapping, USB)
    GPIO_TYPE_RESERVED = 2  // Wired to a fixed function on the board
};

// GPIO information
struct GPIOInfo {
    int pin;
    GPIOType type;
    const char* description;
};

// Key GPIO map for ESP32-S3 custom PCB (not exhaustive - most GPIOs are safe)
static constexpr GPIOInfo BOARD_GPIO_MAP[] = {
    {0, GPIO_TYPE_AVOID, "Strapping pin"},
    {3, GPIO_TYPE_AVOID, "Strapping pin"},
    {5, GPIO_TYPE_SAFE, "Button 1"},
    {6, GPIO_TYPE_SAFE, "Button 2"},
    {7, GPIO_TYPE_SAFE, "Button 3"},
    {8, GPIO_TYPE_SAFE, "Button 4"},
    {9, GPIO_TYPE_RESERVED, "Printer eFuse enable"},
    {10, GPIO_TYPE_RESERVED, "LED strip eFuse enable"},
    {14, GPIO_TYPE_SAFE, "LED strip data"},
    {15, GPIO_TYPE_RESERVED, "Printer DTR"},
    {16, GPIO_TYPE_RESERVED, "Status LED (WS2812 RGB)"},
    {19, GPIO_TYPE_AVOID, "USB D- (Serial/JTAG)"},
    {20, GPIO_TYPE_AVOID, "USB D+ (Serial/JTAG)"},
    {43, GPIO_TYPE_RESERVED, "Printer TX"},
    {44, GPIO_TYPE_RESERVED, "Printer RX"},
    {45, GPIO_TYPE_AVOID, "Strapping pin"},
    {46, GPIO_TYPE_AVOID, "Strapping pin"}
};

static constexpr int BOARD_GPIO_MAP_SIZE = sizeof(BOARD_GPIO_MAP) / sizeof(BOARD_GPIO_MAP[0]);

// A GPIO the MINI-1 module breaks out: 0-21 and 35-48
constexpr bool isValidGPIO(int pin) {
    return (pin >= 0 && pin <= 21) || (pin >= 35 && pin <= BOARD_MAX_GPIO);
}

constexpr GPIOType gpioType(int pin) {
    for (int i = 0; i < BOARD_GPIO_MAP_SIZE; i++) {
        if (BOARD_GPIO_MAP[i].pin == pin) {
            return BOARD_GPIO_MAP[i].type;
        }
    }
    return GPIO_TYPE_SAFE;
}

// Valid, and neither a strapping or USB pin nor one wired to a fixed function
constexpr bool isSafeGPIO(int pin) {
    return isValidGPIO(pin) && gpioType(pin) == GPIO_TYPE_SAFE;
}

// Get human-readable description of GPIO
inline const char* getGPIODescription(int pin) {
    for (int i = 0; i < BOARD_GPIO_MAP_SIZE; i++) {
        if (BOARD_GPIO_MAP[i].pin == pin) {
            return BOARD_GPIO_MAP[i].description;
        }
    }
    return isValidGPIO(pin) ? "Not used on this board" : "Not on the module";
}

// Every pin the board wires, checked at compile time: each is on the module,
// none is a strapping or USB pin, and no two functions share one. This takes
// the place of a runtime conflict check: the pins cannot change.
static constexpr int BOARD_FIXED_PINS[] = {
    BOARD_PRINTER_TX_PIN, BOARD_PRINTER_RX_PIN, BOARD_PRINTER_DTR_PIN, BOARD_STATUS_LED_PIN,
    BOARD_LED_STRIP_PIN, BOARD_EFUSE_PRINTER_PIN, BOARD_EFUSE_LED_PIN,
    BOARD_BUTTON_PINS[0], BOARD_BUTTON_PINS[1], BOARD_BUTTON_PINS[2], BOARD_BUTTON_PINS[3]};

constexpr bool boardFixedPinsAreSound() {
    constexpr int count = sizeof(BOARD_FIXED_PINS) / sizeof(BOARD_FIXED_PINS[0]);
    for (int i = 0; i < count; i++) {
        if (!isValidGPIO(BOARD_FIXED_PINS[i]) || gpioType(BOARD_FIXED_PINS[i]) == GPIO_TYPE_AVOID) {
            return false;
        }
        for (int j = i + 1; j < count; j++) {
            if (BOARD_FIXED_PINS[i] == BOARD_FIXED_PINS[j]) {
                return false;
            }
        }
    }
    return true;
}
static_assert(boardFixedPinsAreSound(), "Board pins: one is not on the module, is a strapping or USB pin, or is used twice");

#endif // ESP32S3_CUSTOM_PCB_H
