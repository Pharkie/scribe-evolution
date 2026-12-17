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
#include <Preferences.h>
#endif

namespace {
constexpr gpio_num_t rail = static_cast<gpio_num_t>(BOARD_EFUSE_PRINTER_PIN);
constexpr uint32_t pulseUs = 4000000;
uint32_t windowUs = pulseUs;
esp_timer_handle_t deadline = nullptr;
bool healthy = false, spent = false, armed = false, running = false;
portMUX_TYPE gate = portMUX_INITIALIZER_UNLOCKED;
bool expired = false;
bool continuous = false;
uint32_t armedAt = 0, started = 0;
char expected[32] = {};
char line[48];
size_t length = 0;
bool invalid = false;

#ifdef SCRIBE_ONE_LINE
constexpr auto printer = UART_NUM_1;
constexpr char slip[] = "Hello Adam!\n\n\n\n";
bool requested = false, attempted = false;

Preferences settings;
bool storeReady = false;
bool startup = false;
bool paperFault = false;

void powerOn() {
    if (healthy && !spent && !running && gpio_set_level(rail, 1) == ESP_OK &&
        gpio_get_level(rail)) {
        continuous = true;
        armed = requested = false;
    } else {
        gpio_set_level(rail, 0);
        healthy = continuous = false;
    }
}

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
    running = armed = continuous = false;
    expected[0] = 0;
}

void status() {
#ifdef SCRIBE_ONE_LINE
    Serial.printf("ONE_LINE manual_s=60 attempted=%d startup=%d continuous=%d store=%d trace=1 fault=%d\n", attempted, startup, continuous, storeReady, paperFault);
#endif
    Serial.printf("RAIL %s enable_pad=%d used=%d config_ok=%d reset=%d output_mv=unknown\n",
                  (continuous || running) ? "ON" : "OFF", gpio_get_level(rail), spent, healthy, int(esp_reset_reason()));
}

#ifdef SCRIBE_ONE_LINE
// Cashino pp. 40–43. One explicit request per command. Keep the wire
// evidence separate from the local interpretation and fault state.
struct Capture {
    uint8_t bytes[256];
    unsigned size = 0;
    int firstMs = -1, lastMs = -1;
    int error = 0;

    void collect(unsigned windowMs) {
        const uint32_t start = millis();
        while (millis() - start < windowMs && size < sizeof(bytes)) {
            int n = uart_read_bytes(printer, bytes + size, sizeof(bytes) - size, 0);
            if (n < 0) { error = n; return; }
            if (n) {
                lastMs = int(millis() - start);
                if (!size) firstMs = lastMs;
                size += unsigned(n);
            }
            delay(1);
        }
    }
    void report(const char *label) const {
        Serial.printf("%s count=%u first_ms=%d last_ms=%d err=%d full=%d hex=",
                      label, size, firstMs, lastMs, error, int(size == sizeof(bytes)));
        for (unsigned i = 0; i < size; ++i) Serial.printf("%02X", unsigned(bytes[i]));
        Serial.println("");
    }
};

void readSensor(bool lid) {
    const char query[] = {0x10, 0x04, char(lid ? 2 : 4)};
    Capture before, reply;
    const char *fault = nullptr;
    int sent = 0, done = -1;
    const int pins = uart_set_pin(printer, BOARD_PRINTER_TX_PIN, BOARD_PRINTER_RX_PIN, -1, -1);
    if (pins != ESP_OK) fault = "pin_setup";
    else {
        before.collect(10);
        if (before.error) fault = "pre_read_error";
        else if (before.size) fault = "pending_before_tx";
        else if (!Serial) fault = "usb_closed";
        else if (Serial.available()) fault = "usb_input_pending";
        else if (!gpio_get_level(rail)) fault = "enable_low";
        else {
            sent = uart_tx_chars(printer, query, sizeof(query));
            if (sent != 3) fault = "short_write";
            else {
                done = uart_wait_tx_done(printer, pdMS_TO_TICKS(25));
                if (done != ESP_OK) fault = "tx_wait_failed";
            }
        }
    }
    releaseTx();
    // Keep listening past the original 150 ms deadline to show late bytes.
    if (sent > 0) reply.collect(300);
    const unsigned b = reply.size ? reply.bytes[0] : 0;
    if (!fault) {
        if (reply.error) fault = "rx_read_error";
        else if (!reply.size) fault = "timeout";
        else if (reply.size > 1) fault = "extra_bytes";
        else if (reply.firstMs >= 150) fault = "late_reply";
        else if ((b & 0x93) != 0x12) fault = "invalid_fixed_bits";
        else if (!lid && b != 0x12 && b != 0x1e && b != 0x72 && b != 0x7e)
            fault = "invalid_paper_bits";
    }
    if (fault) { paperFault = true; off(); }
    Serial.printf("REQUEST hex=1004%02X pins=%d tx_count=%d tx_done_rc=%d\n",
                  unsigned(query[2]), pins, sent, done);
    before.report("PRE");
    reply.report("RX");
    if (fault) Serial.printf("LOCAL fault=%s enable_pad=%d\n", fault, gpio_get_level(rail));
    else if (lid)
        Serial.printf("DECODE lid=%s shortage=%d feed=%d error=%d\n",
                      b & 4 ? "OPEN" : "CLOSED", !!(b & 32), !!(b & 8), !!(b & 64));
    else Serial.printf("DECODE paper=%s\n",
                       b & 0x60 ? "OUT" : b == 0x1e ? "NEAR" : "IN");
}
#endif

void command() {
    if (!strcmp(line, "STATUS")) { status(); return; }
    if (!strcmp(line, "OFF")) { off(); status(); return; }
#ifdef SCRIBE_ONE_LINE
    if (!strcmp(line, "STARTUP OFF")) {
        off();
        if (storeReady && settings.putBool("auto", false) == 1) startup = false;
        else healthy = false;
        status();
        return;
    }
    if (paperFault) { off(); status(); return; }
    const bool lid = !strcmp(line, "READ LID");
    if ((lid || !strcmp(line, "READ PAPER")) && continuous && healthy && !spent && !running) {
        readSensor(lid);
        return;
    }
    if (!strcmp(line, "STARTUP ON") && healthy && storeReady && !spent && !running) {
        if (settings.putBool("auto", true) == 1) {
            startup = true;
            powerOn();
        } else { off(); healthy = false; }
        status();
        return;
    }
    if (continuous) { off(); status(); return; }
#endif
    if (!healthy || spent || gpio_get_level(rail)) {
        off();
        status();
        return;
    }
#ifdef SCRIBE_ONE_LINE
    if (!strcmp(line, "ARM MANUAL")) {
        requested = false;
        windowUs = 60000000;
        snprintf(expected, sizeof(expected), "MANUAL %08lX", (unsigned long)esp_random());
        armedAt = millis();
        armed = true;
        Serial.printf("ARMED 10s %s\n", expected);
        return;
    }
    if (!strcmp(line, "ARM ONE LINE")) {
        windowUs = pulseUs;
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
        windowUs = pulseUs;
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
    const bool timed = esp_timer_start_once(deadline, windowUs) == ESP_OK;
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
#ifdef SCRIBE_ONE_LINE
    storeReady = settings.begin("scribe-bench", false);
    startup = storeReady && settings.getBool("auto", false);
    if (startup && healthy) powerOn();
#endif
}

void loop() {
    if (!Serial) {
        if (!continuous) off();
        length = 0;
        invalid = false;
        delay(1);
        return;
    }
    if (armed && millis()-armedAt >= 10000) off();
    if (running && (micros()-started >= windowUs || Serial.available())) {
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
    if (!continuous && !running && gpio_get_level(rail)) { healthy = false; off(); }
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
