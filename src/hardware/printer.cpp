// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "printer.h"
#include "dtr_trace.h"
#include <core/logging.h>
#include <core/config_loader.h>
#include <core/system_health.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>
#include <driver/uart.h>
#include <atomic>

PrinterManager printerManager;

// Only the selected printer task creates the UART and mutex.
PrinterManager::PrinterManager()
    : mutex(nullptr), ready(false), powerOnMs(0), uart(nullptr), paper((uint32_t)PaperState::UNKNOWN)
{
}

PrinterManager::~PrinterManager()
{
    if (uart != nullptr)
    {
        uart->end();
        delete uart;
        uart = nullptr;
    }

    if (mutex != nullptr)
    {
        vSemaphoreDelete(mutex);
        mutex = nullptr;
    }
}

// The eFuse off again: a printer that cannot be driven is left unpowered
// rather than floating or printing boot noise
void PrinterManager::powerOffInternal()
{
    digitalWrite(BOARD_EFUSE_PRINTER_PIN, LOW);
    markDtrTrace("power_off");
    ready.store(false);
    if (uart) uart->end();
    pinMode(BOARD_PRINTER_TX_PIN, INPUT);
    pinMode(BOARD_PRINTER_RX_PIN, INPUT);
}

// The paired printer follows the rocker. Idle means power enabled with
// TX/RX released. Only a check or pending work triggers a query.
bool PrinterManager::beginPaired()
{
    if (isSafeMode() || printerLeftOff()) return false;
    mutex = xSemaphoreCreateMutex();
    if (!mutex) return false;
    uart = new HardwareSerial(1);
    esp_timer_create_args_t args{};
    args.name = "a4l-exchange";
    args.arg = this;
    args.callback = [](void *arg) {
        static_cast<PrinterManager *>(arg)->expired.store(true);
        digitalWrite(BOARD_EFUSE_PRINTER_PIN, LOW);
    };
    if (esp_timer_create(&args, &exchangeTimer) != ESP_OK || !markPrinterPowerOn()) return false;
    powerOnMs.store(millis());
    digitalWrite(BOARD_EFUSE_PRINTER_PIN, HIGH);
    return true;
}

bool PrinterManager::openExchange()
{
    // This watchdog covers a stalled UART operation, never physical
    // completion. Never re-enable the rail after expiry or a UART fault.
    if (expired.load() || !exchangeTimer ||
        esp_timer_start_once(exchangeTimer, 5000000) != ESP_OK) return false;
    uart->begin(9600, SERIAL_8N1, BOARD_PRINTER_RX_PIN, BOARD_PRINTER_TX_PIN);
    delay(10);
    if (uart->baudRate() != 9600 || expired.load()) return false;
    ready.store(true);
    return true;
}

bool PrinterManager::endExchange(PaperState result, bool attempted)
{
    ready.store(false);
    if (result == PaperState::ERROR && attempted) powerOffInternal();
    else {
        uart->end();
        pinMode(BOARD_PRINTER_TX_PIN, INPUT);
        pinMode(BOARD_PRINTER_RX_PIN, INPUT);
    }
    if (!exchangeTimer || esp_timer_stop(exchangeTimer) != ESP_OK || expired.load()) {
        expired.store(true);
        digitalWrite(BOARD_EFUSE_PRINTER_PIN, LOW);
        return false;
    }
    return true;
}

void PrinterManager::initialize()
{
    ready = false; // Ensure flag is false during init

    if (!PrinterSafety::revA.verified() || printerLeftOff() || isSafeMode())
    {
        LOG_WARNING("PRINTER", "Not switched on: left off after a restart at switch-on");
        return;
    }

    // Create printer mutex for multi-core protection (ESP32-S3)
    if (mutex == nullptr)
    {
        mutex = xSemaphoreCreateMutex();

        if (mutex == nullptr)
        {
            LOG_ERROR("PRINTER", "Failed to create printer mutex, printer power left off");
            powerOffInternal();
            return;
        }
    }

    // Acquire mutex for initialization (prevents concurrent UART access during setup)
    ManagerLock lock(mutex, "PRINTER", 10000); // 10 second timeout for init
    if (!lock.isLocked())
    {
        LOG_ERROR("PRINTER", "Failed to acquire mutex during initialization, printer power left off");
        powerOffInternal();
        return;
    }

    // Allocate UART if not already allocated
    if (uart == nullptr)
    {
        uart = new HardwareSerial(1);  // UART1
    }

    // Get board-specific printer configuration
    const RuntimeConfig &config = getRuntimeConfig();

    // Enable the printer eFuse
    // MUST happen immediately before UART init to prevent printer boot gibberish
    // The mark goes to NVS first: a board that resets the moment the rail
    // comes on leaves the printer off for the next boot
    if (!markPrinterPowerOn())
    {
        powerOffInternal();
        return;
    }
    // Additional software deadline only. Independent cutoff is required.
    // One session per boot, so an old timer can never act on another job.
    esp_timer_create_args_t args{};
    args.name = "printer-limit";
    args.arg = this;
    args.callback = [](void *arg) {
        static_cast<PrinterManager *>(arg)->expired.store(true);
        digitalWrite(BOARD_EFUSE_PRINTER_PIN, LOW);
    };
    esp_timer_handle_t timer = nullptr;
    if (esp_timer_create(&args, &timer) != ESP_OK ||
        esp_timer_start_once(timer, uint64_t(PrinterSafety::revA.maxPoweredMs) * 1000) != ESP_OK)
    {
        powerOffInternal();
        return;
    }
    powerOnMs.store(millis());
    if (expired.load()) return;
    digitalWrite(BOARD_EFUSE_PRINTER_PIN, HIGH);
    if (expired.load()) { powerOffInternal(); return; }
    markDtrTrace("power_on");

    // Ensure clean state - call end() first to clear any stale state
    uart->end();

    if (expired.load()) { powerOffInternal(); return; }
    // Initialize UART with board-specific RX/TX pins for bidirectional communication
    // RX pin receives printer status and feedback
    uart->begin(9600, SERIAL_8N1, config.printerRxPin, config.printerTxPin);
    if (uart->baudRate() != 9600 || expired.load())
    {
        // begin() logs nothing we can test for; a UART that did not start reads 0 baud
        LOG_ERROR("PRINTER", "UART1 did not start (RX %d, TX %d), printer power off",
                  config.printerRxPin, config.printerTxPin);
        powerOffInternal();
        return;
    }

    // UART started only. The preflight must still pass. The printer task waits
    // printerSettleMs from powerOnMs before it sends the first byte.
    ready.store(true, std::memory_order_release); // Force memory barrier for multi-core visibility
}

const char *PrinterManager::paperStateName(PaperState state)
{
    switch (state)
    {
    case PaperState::IN:
        return "in";
    case PaperState::OUT:
        return "out";
    case PaperState::ERROR:
        return "error";
    case PaperState::UNKNOWN:
        break;
    }
    return "unknown";
}

// One real-time DLE EOT n query: the reply byte, or -1 for none within
// printerStatusReplyMs. Mutex held.
static int askRealTimeStatus(HardwareSerial *uart, uint8_t n)
{
    const uint8_t query[3] = {0x10, 0x04, n};
    if (uart->available() || uart->write(query, sizeof(query)) != sizeof(query)) return -1;
    uart->flush(true); // TX only. Do not discard an early RX reply.
    unsigned long start = millis();
    while (millis() - start < printerStatusReplyMs)
    {
        if (uart->available() > 0)
        {
            int byte = uart->read();
            delay(5); // Reject extra buffered data, including an echoed command
            return uart->available() ? -1 : byte;
        }
        delay(1);
    }
    return -1;
}

#ifndef RELEASE_BUILD
// USB only. No user-provided UART bytes, no print and no retry. Keep each
// reply separate and expose malformed replies instead of guessing a status.
PaperState PrinterManager::readStatus4(PrinterSafety::Fault &fault)
{
    for (uint8_t n = 1; n <= 4; ++n) {
        if (!isReady() || uart->available()) {
            Serial.printf("STATUS4 %u stopped before TX (not ready or stale RX)\n", n);
            return PaperState::ERROR;
        }
        const uint8_t cmd[] = {0x10, 0x04, n};
        if (uart_tx_chars(UART_NUM_1, reinterpret_cast<const char *>(cmd), sizeof(cmd)) != sizeof(cmd) ||
            uart_wait_tx_done(UART_NUM_1, pdMS_TO_TICKS(100)) != ESP_OK) {
            Serial.printf("STATUS4 %u TX failed\n", n);
            return PaperState::ERROR;
        }
        uint8_t rx[16];
        unsigned count = 0;
        const uint32_t start = millis();
        unsigned firstMs = 0;
        while (isReady() && millis() - start < printerStatusReplyMs && count < sizeof(rx)) {
            int byte = uart->read();
            if (byte >= 0) {
                if (!count) firstMs = millis() - start;
                rx[count++] = uint8_t(byte);
            }
            delay(1);
        }
        char hex[sizeof(rx) * 3 + 1] = {};
        for (unsigned i = 0; i < count; ++i)
            snprintf(hex + 3*i, 4, " %02X", unsigned(rx[i]));
        Serial.printf("STATUS4 TX 10 04 %02X RX%s first_ms=%u%s\n", unsigned(n),
                      count ? hex : " none", firstMs, count == sizeof(rx) ? " capture full" : "");
        if (!isReady() || count != 1 || firstMs >= 150 || uart->available()) return PaperState::ERROR;
        if (n == 3) {
            fault = PrinterSafety::errorReply(rx[0], fault);
            if (fault != PrinterSafety::Fault::None) return PaperState::ERROR;
        }
        if (n == 4) return PrinterSafety::paperReply(rx[0]);
    }
    return PaperState::ERROR;
}
#endif

int PrinterManager::readStatusByte(uint8_t n)
{
    if (!isReady() || uart->available()) return -1;
    const uint8_t query[] = {0x10, 0x04, n};
    if (uart_tx_chars(UART_NUM_1, reinterpret_cast<const char *>(query), sizeof(query)) != sizeof(query) ||
        uart_wait_tx_done(UART_NUM_1, pdMS_TO_TICKS(100)) != ESP_OK) return -1;
    const uint32_t start = millis();
    int value = -1;
    while (millis() - start < printerStatusReplyMs) {
        if (!isReady()) return -1;
        if (uart->available()) {
            if (value != -1 || millis() - start >= 150) return -1;
            value = uart->read();
            if (value < 0) return -1;
        }
        delay(1);
    }
    if (!isReady() || uart->available()) return -1;
    return value == -1 ? PrinterSafety::noReply : value;
}

PaperState PrinterManager::queryStatus()
{
    ManagerLock lock(mutex, "PRINTER", 5000);
    if (!lock.isLocked() || !isReady()) return PaperState::ERROR;
    return PrinterSafety::preflight([this](int n) {
        if (!isReady() || digitalRead(BOARD_PRINTER_DTR_PIN) != PrinterSafety::revA.readyLevel)
            return -1;
        return askRealTimeStatus(uart, n);
    });
}

void PrinterManager::writeByte(uint8_t value)
{
    if (failedWrite) return;
    // HardwareSerial::write reports success even when the driver fails.
    // TX buffering is disabled. Wait only for space in the hardware FIFO.
    if (exchangeTimer) {
        const uint32_t start = millis();
        while (isReady() && !uart->available() && millis() - start < 100) {
            int written = uart_tx_chars(UART_NUM_1, reinterpret_cast<const char *>(&value), 1);
            if (written == 1) return;
            if (written < 0) break;
            delay(1);
        }
        failedWrite = true;
        powerOffInternal();
        return;
    }
    if (!isReady() || uart->available() || uart->write(value) != 1)
    {
        failedWrite = true;
        powerOffInternal();
    }
}

// Internal methods: the caller already holds the mutex

// Reset, then 180 degree rotation. Sent at the start of every print job:
// the printer forgets the rotation when its power comes on after the
// ESP32's (USB first, then the rocker) or after its eFuse trips, and without
// it every print comes out upside down until a reboot. No heat command: ESC 7
// is not in the CSN-A4L manual, so the printer keeps its own heat settings,
// the ones its self-test uses.
void PrinterManager::configureInternal()
{
    // Initialize printer with ESC @ (reset command)
    writeByte(0x1B);
    writeByte('@'); // ESC @ and rotation are an ordered UART command stream.

    // Enable 180° rotation (which also reverses the line order)
    sendRotationCommandInternal();
}

// 180 degree rotation (ESC { 1), which also reverses the line order
void PrinterManager::sendRotationCommandInternal()
{
    writeByte(0x1B);
    writeByte('{');
    writeByte(0x01); // ESC { 1, followed by text on the same ordered UART
}

void PrinterManager::setInverseInternal(bool enable)
{
    writeByte(0x1D);
    writeByte('B');
    writeByte(enable ? 1 : 0); // GS B n
}

void PrinterManager::advancePaperInternal(int lines)
{
    for (int i = 0; i < lines; i++)
    {
        writeByte(0x0A); // LF
    }
}

int PrinterManager::printWrappedInternal(const String& text)
{
    std::vector<String> lines;
    lines.reserve(20); // Reserve space to avoid frequent reallocations

    int startPos = 0;
    int textLength = text.length();

    // Process text character by character to handle newlines efficiently
    while (startPos < textLength)
    {
        // Find next newline or end of string
        int newlinePos = text.indexOf('\n', startPos);
        if (newlinePos == -1)
            newlinePos = textLength;

        // Extract current line (may be empty)
        String currentLine = text.substring(startPos, newlinePos);

        // Word wrap the current line if needed
        if (currentLine.length() == 0)
        {
            // Empty line - preserve it for spacing
            lines.push_back("");
        }
        else
        {
            // Process line with word wrapping
            int lineStart = 0;
            while (lineStart < currentLine.length())
            {
                int lineEnd = lineStart + maxCharsPerLine;

                if (lineEnd >= currentLine.length())
                {
                    // Rest of line fits
                    lines.push_back(currentLine.substring(lineStart));
                    break;
                }

                // Find word boundary to break at
                int breakPoint = currentLine.lastIndexOf(' ', lineEnd);
                if (breakPoint <= lineStart)
                {
                    // No space found - break at character limit
                    breakPoint = lineEnd;
                }

                lines.push_back(currentLine.substring(lineStart, breakPoint));

                // Skip any leading spaces on next line
                lineStart = breakPoint;
                while (lineStart < currentLine.length() && currentLine.charAt(lineStart) == ' ')
                {
                    lineStart++;
                }
            }
        }

        // Move to next line
        startPos = newlinePos + 1;
    }

    // Print lines in reverse order to compensate for 180° printer rotation
    for (int i = lines.size() - 1; i >= 0; i--)
    {
        for (size_t j = 0; j < lines[i].length() && !failedWrite; ++j)
            writeByte(lines[i][j]);
        writeByte(13);
        writeByte(10);
        if (failedWrite) return 0;
    }
    return (int)lines.size();
}

// Public methods: each takes the mutex through ManagerLock

bool PrinterManager::prepareBody(const String &text, String &body)
{
    String cleaned = cleanString(text);
    if (!cleaned)
    {
        LOG_ERROR("PRINTER", "Out of memory preparing a %u byte slip: not printed (largest block %u)",
                  text.length(), ESP.getMaxAllocHeap());
        return false;
    }
    body = std::move(cleaned);
    body.replace("\r", "");
    body.replace("\t", " ");
    if (body.isEmpty() || body.length() > maxSlipBytes) return false;
    unsigned feeds = 0;
    for (size_t i = 0; i < body.length(); ++i) {
        const unsigned char c = body[i];
        if (c == '\n') {
            if (++feeds > 32) return false;
        } else if (c < 32 || c > 126) return false;
    }
    return true;
}

int PrinterManager::printWithHeader(const String& headerText, const String& bodyText)
{
    // Acquire printer mutex using RAII lock
    ManagerLock lock(mutex, "PRINTER", 5000);
    if (!lock.isLocked())
    {
        LOG_ERROR("PRINTER", "Failed to acquire printer mutex - print aborted");
        return 0;
    }

    LOG_NOTICE("PRINTER", "Printing %u bytes", (unsigned)bodyText.length());

    // Clean both header and body text before printing. Paired jobs need no copy:
    // the body was cleaned before opening the UART and the date is plain ASCII.
    const String cleanedHeader = exchangeTimer ? String() : cleanString(headerText);
    const String cleanedBody = exchangeTimer ? String() : cleanString(bodyText);
    if (!cleanedHeader || !cleanedBody)
    {
        LOG_ERROR("PRINTER", "Out of memory cleaning a %u byte slip: not printed (largest block %u)",
                  bodyText.length(), ESP.getMaxAllocHeap());
        return 0;
    }
    const String &cleanHeaderText = exchangeTimer ? headerText : cleanedHeader;
    const String &cleanBodyText = exchangeTimer ? bodyText : cleanedBody;

    // Feed watchdog before starting thermal printing
    esp_task_wdt_reset();

    if (!isReady() || paperState() != PaperState::IN ||
        (!exchangeTimer && digitalRead(BOARD_PRINTER_DTR_PIN) != PrinterSafety::revA.readyLevel)) return 0;
    markDtrTrace("tx_start");
    configureInternal();

    // Print body text first (appears at bottom after rotation)
    int lines = printWrappedInternal(cleanBodyText);

    // Feed watchdog between body and header printing
    esp_task_wdt_reset();

    // Print header last (appears at top after rotation)
    setInverseInternal(true);
    lines += printWrappedInternal(cleanHeaderText);
    setInverseInternal(false);

    advancePaperInternal(PrinterSafety::feedLines);
    lines += PrinterSafety::feedLines;

    // Every byte has left the UART (9600 baud: about 1 ms a byte); the
    // printer may still be printing them
    if (failedWrite || !isReady()) return 0;
    if (exchangeTimer) {
        // At 9600 baud, 128 remaining FIFO bytes take about 134 ms.
        if (uart_wait_tx_done(UART_NUM_1, pdMS_TO_TICKS(300)) != ESP_OK) return 0;
    } else uart->flush(true);
    markDtrTrace("tx_end");
    if (uart->available() || !isReady()) return 0;

    // Feed watchdog after printing completes
    esp_task_wdt_reset();

    return lines;
    // Mutex automatically released by ManagerLock destructor
}
