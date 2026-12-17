// SPDX-License-Identifier: CC-BY-NC-SA-4.0
// Temporary Rev A rail check. USB control only. Optional fixed TX slip, no network.
#include <Arduino.h>
#include <driver/gpio.h>
#include <esp_system.h>
#include <esp_timer.h>
#include <cstring>
#include <cstdio>
#include <config/boards/esp32s3_custom_pcb.h>

#ifdef SCRIBE_ONE_LINE
#include <driver/uart.h>
#endif

namespace {
constexpr gpio_num_t rail = static_cast<gpio_num_t>(BOARD_EFUSE_PRINTER_PIN);
constexpr uint32_t pulseUs = 4000000;
esp_timer_handle_t deadline = nullptr;
bool healthy = false, spent = false, armed = false, running = false;
portMUX_TYPE gate = portMUX_INITIALIZER_UNLOCKED;
bool expired = false;
uint32_t armedAt = 0, started = 0;
char expected[32] = {};
char line[48];
size_t length = 0;
bool invalid = false;

#ifdef SCRIBE_ONE_LINE
constexpr auto printer = UART_NUM_1;
constexpr char slip[] = "Hello Adam!\n\n\n\n";
bool requested = false, attempted = false;

bool prepareTx() {
    uart_config_t cfg = {};
    cfg.baud_rate = 9600;
    cfg.data_bits = UART_DATA_8_BITS;
    cfg.parity = UART_PARITY_DISABLE;
    cfg.stop_bits = UART_STOP_BITS_1;
    cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
    cfg.source_clk = UART_SCLK_APB;
    return uart_param_config(printer, &cfg) == ESP_OK &&
           uart_driver_install(printer, 256, 0, 0, nullptr, 0) == ESP_OK;
}

void releaseTx() {
    gpio_set_direction(static_cast<gpio_num_t>(BOARD_PRINTER_TX_PIN), GPIO_MODE_INPUT);
}
#endif

void cutoff(void *) {
    portENTER_CRITICAL(&gate);
#ifdef SCRIBE_ONE_LINE
    releaseTx();
#endif
    gpio_set_level(rail, 0);
    expired = true;
    portEXIT_CRITICAL(&gate);
}

void off() {
#ifdef SCRIBE_ONE_LINE
    releaseTx();
#endif
    if (gpio_set_level(rail, 0) != ESP_OK) healthy = false;
    running = armed = false;
    expected[0] = 0;
}

void status() {
#ifdef SCRIBE_ONE_LINE
    Serial.printf("ONE_LINE attempted=%d\n", attempted);
#endif
    Serial.printf("RAIL %s enable_pad=%d used=%d config_ok=%d reset=%d output_mv=unknown\n",
                  running ? "ON" : "OFF", gpio_get_level(rail), spent, healthy, int(esp_reset_reason()));
}

void command() {
    if (!strcmp(line, "STATUS")) { status(); return; }
    if (!strcmp(line, "OFF")) { off(); status(); return; }
    if (!healthy || spent || gpio_get_level(rail)) {
        off();
        status();
        return;
    }
#ifdef SCRIBE_ONE_LINE
    if (!strcmp(line, "ARM ONE LINE")) {
        requested = true;
        snprintf(expected, sizeof(expected), "PRINT %08lX", (unsigned long)esp_random());
        armedAt = millis();
        armed = true;
        Serial.printf("ARMED 10s %s\n", expected);
        return;
    }
    if (!strcmp(line, "ARM POWER ONLY")) requested = false;
#endif
    if (!strcmp(line, "ARM POWER ONLY")) {
        snprintf(expected, sizeof(expected), "PULSE %08lX", (unsigned long)esp_random());
        armedAt = millis();
        armed = true;
        Serial.printf("ARMED 10s %s\n", expected);
        return;
    }
    const bool valid = armed && millis()-armedAt < 10000 && !strcmp(line, expected);
    armed = false;
    if (!valid) { off(); Serial.println("REJECTED OFF"); return; }
    spent = true;
    started = micros();
    // A separate timer task drops the enable even if the USB loop stalls.
    const bool timed = esp_timer_start_once(deadline, pulseUs) == ESP_OK;
    // Serialise the final deadline check and assertion with the cutoff.
    // A delayed task must never reassert the output after timer expiry.
    portENTER_CRITICAL(&gate);
    running = timed && !expired && micros()-started < 100000 &&
              gpio_set_level(rail, 1) == ESP_OK;
    portEXIT_CRITICAL(&gate);
    if (!running) {
        healthy = false;
        off();
    }
    status();
}
}

void setup() {
    const auto latch = gpio_set_level(rail, 0);
    gpio_config_t config = {};
    config.pin_bit_mask = 1ULL << rail;
    config.mode = GPIO_MODE_INPUT_OUTPUT;
    config.pull_down_en = GPIO_PULLDOWN_ENABLE;
    const auto mode = gpio_config(&config);
    pinMode(BOARD_PRINTER_TX_PIN, INPUT);
    pinMode(BOARD_PRINTER_RX_PIN, INPUT);
    pinMode(BOARD_PRINTER_DTR_PIN, INPUT);
    pinMode(BOARD_EFUSE_LED_PIN, OUTPUT);
    digitalWrite(BOARD_EFUSE_LED_PIN, LOW);
    esp_timer_create_args_t args = {};
    args.callback = cutoff;
    args.name = "rail-off";
    healthy = latch == ESP_OK && mode == ESP_OK && !gpio_get_level(rail) &&
              esp_timer_create(&args, &deadline) == ESP_OK;
#ifdef SCRIBE_ONE_LINE
    healthy = healthy && prepareTx();
#endif
    off();
    Serial.begin(115200);
}

void loop() {
    if (!Serial) {
        off();
        length = 0;
        invalid = false;
        delay(1);
        return;
    }
    if (armed && millis()-armedAt >= 10000) off();
    if (running && (micros()-started >= pulseUs || Serial.available())) {
        off();
        status();
    }
#ifdef SCRIBE_ONE_LINE
    if (running && requested && !attempted && micros()-started >= 2000000) {
        attempted = true;
        if (micros()-started > 2200000 || !gpio_get_level(rail) ||
            uart_set_pin(printer, BOARD_PRINTER_TX_PIN, -1, -1, -1) != ESP_OK ||
            !Serial || Serial.available() || !gpio_get_level(rail) ||
            micros()-started > 2200000 ||
            uart_tx_chars(printer, slip, sizeof(slip)-1) != int(sizeof(slip)-1)) {
            healthy = false;
            off();
        }
        status();
    }
#endif
    if (!running && gpio_get_level(rail)) { healthy = false; off(); }
    if (Serial.available()) {
        int c = Serial.read();
        if (c == '\n') {
            line[length] = 0;
            if (invalid) off();
            else command();
            invalid = false;
            length = 0;
        } else if (c < 32 || c > 126 || length >= sizeof(line)-1) {
            invalid = true;
            off();
        } else {
            line[length++] = char(c);
        }
    }
    delay(1);
}
