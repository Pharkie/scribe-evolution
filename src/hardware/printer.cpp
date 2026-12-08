// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "printer.h"
#include <core/logging.h>
#include <core/config_loader.h>
#include <esp_task_wdt.h>
#include <atomic>

PrinterManager printerManager;

// The UART and the mutex are created in initialize()
PrinterManager::PrinterManager()
    : mutex(nullptr), ready(false), powerOnMs(0), uart(nullptr)
{
    for (int i = 0; i < statusQueryCount; i++)
    {
        lastStatusReply[i].store(-2);
        lastStatusReplyMs[i].store(0);
    }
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

const char *PrinterManager::statusQueryName(int i)
{
    static const char *const names[] = {"ESC v", "GS r 1", "DLE EOT 4"};
    return names[i];
}

// Paper status probe. Each query is sent alone after emptying RX, and we
// wait up to printerStatusReplyMs for one byte. Mutex held.
void PrinterManager::probeStatusInternal(const char *when)
{
    static const uint8_t queries[statusQueryCount][3] = {
        {0x1B, 0x76, 0x00}, // ESC v 0
        {0x1D, 0x72, 0x01}, // GS r 1
        {0x10, 0x04, 0x04}, // DLE EOT 4
    };
    static const size_t lengths[statusQueryCount] = {3, 3, 3};

    uart->flush(); // Everything queued so far has left the UART
    for (int i = 0; i < statusQueryCount; i++)
    {
        while (uart->available() > 0)
        {
            uart->read();
        }
        uart->write(queries[i], lengths[i]);
        uart->flush();
        unsigned long start = millis();
        int reply = -1;
        while (millis() - start < printerStatusReplyMs)
        {
            if (uart->available() > 0)
            {
                reply = uart->read();
                break;
            }
            delay(1);
        }
        unsigned long waited = millis() - start;
        lastStatusReply[i].store(reply, std::memory_order_release);
        lastStatusReplyMs[i].store(waited, std::memory_order_release);
        if (reply < 0)
        {
            LOG_NOTICE("PRINTER", "status %s (%s) -> no reply", statusQueryName(i), when);
        }
        else
        {
            LOG_NOTICE("PRINTER", "status %s (%s) -> 0x%02X in %lu ms", statusQueryName(i), when, reply, waited);
        }
        esp_task_wdt_reset();
    }
}

void PrinterManager::probeStatus(const char *when)
{
    ManagerLock lock(mutex, "PRINTER", 5000);
    if (!lock.isLocked())
    {
        LOG_ERROR("PRINTER", "Failed to acquire printer mutex - status probe skipped");
        return;
    }
    probeStatusInternal(when);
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
    digitalWrite(BOARD_EFUSE_PRINTER_PIN, HIGH);
    powerOnMs.store(millis(), std::memory_order_release);
}

// Internal methods: the caller already holds the mutex

// Reset, heating settings, then 180 degree rotation. Sent at the start of
// every print job: the printer forgets them when its power comes
// on after the ESP32's (USB first, then the rocker) or after its eFuse trips,
// and without them every print comes out upside down until a reboot.
void PrinterManager::configureInternal()
{
    // Initialize printer with ESC @ (reset command)
    uart->write(0x1B);
    uart->write('@'); // ESC @
    delay(100);

    // Set printer heating parameters from system constants
    uart->write(0x1B);
    uart->write('7');
    uart->write(heatingDots);     // Heating dots from config
    uart->write(heatingTime);     // Heating time from config
    uart->write(heatingInterval); // Heating interval from config
    delay(50);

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

void PrinterManager::printWrappedInternal(const String& text)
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
}

// Public methods: each takes the mutex through ManagerLock

void PrinterManager::printWithHeader(const String& headerText, const String& bodyText)
{
    // Acquire printer mutex using RAII lock
    ManagerLock lock(mutex, "PRINTER", 5000);
    if (!lock.isLocked())
    {
        LOG_ERROR("PRINTER", "Failed to acquire printer mutex - print aborted");
        return;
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
    printWrappedInternal(cleanBodyText);

    // Feed watchdog between body and header printing
    esp_task_wdt_reset();

    // Print header last (appears at top after rotation)
    setInverseInternal(true);
    printWrappedInternal(cleanHeaderText);
    setInverseInternal(false);

    advancePaperInternal(2);

    // Paper status probe, to be replaced once the owner has read the lines
    probeStatusInternal("job end");

    // Feed watchdog after printing completes
    esp_task_wdt_reset();

    // Mutex automatically released by ManagerLock destructor
}
