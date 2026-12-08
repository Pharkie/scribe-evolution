// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "printer.h"
#include <core/logging.h>
#include <core/config_loader.h>
#include <core/system_health.h>
#include <esp_task_wdt.h>
#include <atomic>

PrinterManager printerManager;

// The UART and the mutex are created in initialize()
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
    pinMode(BOARD_EFUSE_PRINTER_PIN, OUTPUT);
    digitalWrite(BOARD_EFUSE_PRINTER_PIN, LOW);
}

void PrinterManager::initialize()
{
    ready = false; // Ensure flag is false during init

    if (printerLeftOff())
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
    pinMode(BOARD_EFUSE_PRINTER_PIN, OUTPUT);
    digitalWrite(BOARD_EFUSE_PRINTER_PIN, HIGH);
    powerOnMs.store(millis(), std::memory_order_release);

    // Ensure clean state - call end() first to clear any stale state
    uart->end();
    delay(100);

    // Initialize UART with board-specific RX/TX pins for bidirectional communication
    // RX pin receives printer status and feedback
    uart->begin(9600, SERIAL_8N1, config.printerRxPin, config.printerTxPin);
    if (uart->baudRate() == 0)
    {
        // begin() logs nothing we can test for; a UART that did not start reads 0 baud
        LOG_ERROR("PRINTER", "UART1 did not start (RX %d, TX %d), printer power off",
                  config.printerRxPin, config.printerTxPin);
        powerOffInternal();
        return;
    }

    // DTR (GPIO 15) is probably the printer's busy output: an input, read for
    // the log only (printerDtrFlowControl is false)
    pinMode(BOARD_PRINTER_DTR_PIN, INPUT_PULLUP);

    // Mark printer as ready - the UART is initialized. The printer task waits
    // printerSettleMs from powerOnMs before it sends the first byte.
    ready.store(true, std::memory_order_release); // Force memory barrier for multi-core visibility
}

PrinterManager::DtrProbe PrinterManager::probeDtrPin()
{
    DtrProbe probe;
    pinMode(BOARD_PRINTER_DTR_PIN, INPUT_PULLUP);
    delay(2); // Let a floating pad follow the pull
    probe.pullUp = digitalRead(BOARD_PRINTER_DTR_PIN);
    pinMode(BOARD_PRINTER_DTR_PIN, INPUT_PULLDOWN);
    delay(2);
    probe.pullDown = digitalRead(BOARD_PRINTER_DTR_PIN);
    pinMode(BOARD_PRINTER_DTR_PIN, INPUT_PULLUP);
    probe.taken = true;
    return probe;
}

void PrinterManager::logDtrProbe(const char *when, const DtrProbe &probe)
{
    if (!probe.taken)
    {
        LOG_WARNING("DTR", "Probe %s: not taken", when);
        return;
    }
    const char *verdict = probe.pullUp == probe.pullDown ? "same with both pulls: the line is driven"
                                                         : "follows the pull: the line floats";
    LOG_NOTICE("DTR", "GPIO %d probe %s: %d with pull-up, %d with pull-down (%s); flow control %s",
               BOARD_PRINTER_DTR_PIN, when, probe.pullUp, probe.pullDown, verdict,
               printerDtrFlowControl ? "on" : "off");
}

void PrinterManager::probeDtrBeforePower()
{
    dtrBeforePower = probeDtrPin();
}

void PrinterManager::probeDtrAfterPower()
{
    dtrAfterPower = probeDtrPin();
    logDtrProbe("before power", dtrBeforePower);
    logDtrProbe("after power", dtrAfterPower);
}

int PrinterManager::dtrLevel() const
{
    return digitalRead(BOARD_PRINTER_DTR_PIN);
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
    while (uart->available() > 0)
    {
        uart->read();
    }
    uart->write(query, sizeof(query));
    uart->flush();
    unsigned long start = millis();
    while (millis() - start < printerStatusReplyMs)
    {
        if (uart->available() > 0)
        {
            return uart->read();
        }
        delay(1);
    }
    return -1;
}

// Standard ESC/POS real-time status (CSN-A4L manual pp. 39-42), answered in
// 1-2 ms; 0x12 is "all fine" for each (board test: DLE EOT 4 gave 0x12 with
// paper, 0x72 without, and with the lid open).
//   DLE EOT 1 (printer):  bit 3 (0x08) offline
//   DLE EOT 2 (offline cause): bit 5 (0x20) stopped for paper end, bit 6
//     (0x40) error. Bit 2 (cover open) was never set in the board test.
//   DLE EOT 3 (error):    bit 3 (0x08) auto-cutter error, bit 5 (0x20)
//     unrecoverable error, bit 6 (0x40) auto-recoverable error (head
//     temperature and the like)
//   DLE EOT 4 (paper):    bits 5 and 6 (0x60) paper end
// Asked only while the printer is idle: never while it may still be printing.
PaperState PrinterManager::queryStatus()
{
    ManagerLock lock(mutex, "PRINTER", 5000);
    if (!lock.isLocked())
    {
        LOG_ERROR("PRINTER", "Failed to acquire printer mutex - status query skipped");
        return paperState();
    }

    int printer = askRealTimeStatus(uart, 1);
    int offline = askRealTimeStatus(uart, 2);
    int error = askRealTimeStatus(uart, 3);
    int paperEnd = askRealTimeStatus(uart, 4);

    PaperState reading;
    const char *why;
    if (printer < 0 && offline < 0 && error < 0 && paperEnd < 0)
    {
        if (lastQueryAnswered)
        {
            LOG_WARNING("PRINTER", "Status query: no reply in %lu ms, printing as if ready",
                        printerStatusReplyMs);
        }
        lastQueryAnswered = false;
        reading = PaperState::UNKNOWN;
        why = "no reply";
    }
    else
    {
        lastQueryAnswered = true;
        if ((paperEnd >= 0 && (paperEnd & 0x60) == 0x60) || (offline >= 0 && (offline & 0x20)))
        {
            reading = PaperState::OUT;
            why = "paper out";
        }
        else if ((error >= 0 && (error & 0x68)) || (offline >= 0 && (offline & 0x40)))
        {
            reading = PaperState::ERROR;
            why = "error";
        }
        else if (printer >= 0 && (printer & 0x08))
        {
            reading = PaperState::ERROR;
            why = "offline";
        }
        else
        {
            reading = PaperState::IN;
            why = "ready";
        }
    }

    // A new state only when two readings in a row agree
    PaperState previous = paperState();
    bool agreed = reading == lastReading;
    lastReading = reading;
    if (!agreed || reading == previous)
    {
        return previous;
    }

    // The raw bytes, so a board test can confirm the bits ("--": no reply)
    char r1[5] = "--", r2[5] = "--", r3[5] = "--", r4[5] = "--";
    if (printer >= 0) snprintf(r1, sizeof(r1), "0x%02X", printer & 0xFF);
    if (offline >= 0) snprintf(r2, sizeof(r2), "0x%02X", offline & 0xFF);
    if (error >= 0) snprintf(r3, sizeof(r3), "0x%02X", error & 0xFF);
    if (paperEnd >= 0) snprintf(r4, sizeof(r4), "0x%02X", paperEnd & 0xFF);
    LOG_NOTICE("PRINTER", "status 1=%s 2=%s 3=%s 4=%s -> %s", r1, r2, r3, r4, why);

    if (paperStateHolds(reading))
    {
        // Keep the time it first stopped being ready
        uint32_t since = paperStateHolds(previous) ? paperOutSinceMs() : ((uint32_t)millis() & ~3u);
        paper.store(since | (uint32_t)reading, std::memory_order_release);
    }
    else
    {
        paper.store((uint32_t)reading, std::memory_order_release);
    }
    return reading;
}

void PrinterManager::powerCycle()
{
    if (!isReady())
    {
        // Never started, or init failed and left it unpowered: try a normal start
        LOG_WARNING("PRINTER", "Power-cycle on a printer that is not ready: starting it");
        initialize();
        return;
    }

    ManagerLock lock(mutex, "PRINTER", 5000);
    if (!lock.isLocked())
    {
        LOG_ERROR("PRINTER", "Failed to acquire printer mutex - power-cycle aborted");
        return;
    }

    LOG_NOTICE("PRINTER", "Power-cycling the printer: eFuse off for %lu ms", printerPowerCycleOffMs);
    powerOffInternal();
    delay(printerPowerCycleOffMs);
    esp_task_wdt_reset();
    if (!markPrinterPowerOn())
    {
        // The rail stays off; the mark's own error line says why
        ready.store(false, std::memory_order_release);
        return;
    }
    digitalWrite(BOARD_EFUSE_PRINTER_PIN, HIGH);
    powerOnMs.store(millis(), std::memory_order_release);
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
    uart->write(0x1B);
    uart->write('@'); // ESC @
    delay(100);

    // Enable 180° rotation (which also reverses the line order)
    sendRotationCommandInternal();
}

// 180 degree rotation (ESC { 1), which also reverses the line order
void PrinterManager::sendRotationCommandInternal()
{
    uart->write(0x1B);
    uart->write('{');
    uart->write(0x01); // ESC { 1
    delay(200);
}

void PrinterManager::setInverseInternal(bool enable)
{
    uart->write(0x1D);
    uart->write('B');
    uart->write(enable ? 1 : 0); // GS B n
}

void PrinterManager::advancePaperInternal(int lines)
{
    for (int i = 0; i < lines; i++)
    {
        uart->write(0x0A); // LF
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
        uart->println(lines[i]);
    }
    return (int)lines.size();
}

// Public methods: each takes the mutex through ManagerLock

int PrinterManager::printWithHeader(const String& headerText, const String& bodyText)
{
    // Acquire printer mutex using RAII lock
    ManagerLock lock(mutex, "PRINTER", 5000);
    if (!lock.isLocked())
    {
        LOG_ERROR("PRINTER", "Failed to acquire printer mutex - print aborted");
        return 0;
    }

    // Log what we're printing at notice level (show first line of body for context)
    String preview = bodyText;
    int newlinePos = preview.indexOf('\n');
    if (newlinePos > 0) {
        preview = preview.substring(0, newlinePos);
    }
    if (preview.length() > 50) {
        preview = preview.substring(0, 50) + "...";
    }
    LOG_NOTICE("PRINTER", "Printing: %s", preview.c_str());

    // Clean both header and body text before printing
    String cleanHeaderText = cleanString(headerText);
    String cleanBodyText = cleanString(bodyText);

    // Feed watchdog before starting thermal printing
    esp_task_wdt_reset();

    configureInternal();

    // Print body text first (appears at bottom after rotation)
    int lines = printWrappedInternal(cleanBodyText);

    // Feed watchdog between body and header printing
    esp_task_wdt_reset();

    // Print header last (appears at top after rotation)
    setInverseInternal(true);
    lines += printWrappedInternal(cleanHeaderText);
    setInverseInternal(false);

    advancePaperInternal(2);
    lines += 2;

    // Every byte has left the UART (9600 baud: about 1 ms a byte); the
    // printer may still be printing them
    uart->flush();

    // Feed watchdog after printing completes
    esp_task_wdt_reset();

    return lines;
    // Mutex automatically released by ManagerLock destructor
}
