// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef PRINTER_H
#define PRINTER_H

#include <Arduino.h>
#include <HardwareSerial.h>
#include <vector>
#include <atomic>
#include <config/config.h>
#include <utils/character_mapping.h>
#include <core/ManagerLock.h>

/**
 * @brief Printer manager class - encapsulates printer hardware and synchronization
 * Thread-safe for multi-core ESP32-S3 operation using RAII locking
 *
 * Design pattern:
 * - Public methods acquire mutex using ManagerLock (RAII)
 * - Internal methods assume mutex is already held by caller
 * - This prevents double-locking while ensuring thread-safety
 */
// The paper as the printer last reported it. UNKNOWN: never asked, or no
// reply (printing goes on: a silent printer is never held).
enum class PaperState : uint8_t
{
    UNKNOWN = 0,
    IN = 1,
    OUT = 2
};

class PrinterManager
{
private:
    SemaphoreHandle_t mutex;
    alignas(4) std::atomic<bool> ready;  // 4-byte aligned for ESP32-S3 atomic operations
    std::atomic<unsigned long> powerOnMs; // millis() when the eFuse switched the printer on
    const int maxCharsPerLine = 32;
    HardwareSerial* uart;  // A pointer, created in initialize(), so no UART is set up by a global constructor

    // Private helper methods - MUST be called with mutex already held
    void configureInternal(); // ESC @, heating, rotation: before every job
    void powerOffInternal();  // eFuse LOW
    void sendRotationCommandInternal();
    void setInverseInternal(bool enable);
    void advancePaperInternal(int lines);
    void printWrappedInternal(const String& text);

    // GPIO 15 (DTR) probe: one reading with the pull-up and one with the
    // pull-down. Equal readings: the printer drives the line. Readings that
    // follow the pull: it floats.
    struct DtrProbe
    {
        bool taken = false;
        int pullUp = -1;
        int pullDown = -1;
    };
    DtrProbe dtrBeforePower;
    DtrProbe dtrAfterPower;
    static DtrProbe probeDtrPin();
    static void logDtrProbe(const char *when, const DtrProbe &probe);

    // Paper state: one atomic, read by any task without the lock. The low
    // two bits are the PaperState; the rest is millis() when the paper went
    // out (to 4 ms), meaningful only while OUT.
    std::atomic<uint32_t> paper;
    bool lastQueryAnswered = true; // Printer task only: "no reply" is logged once per silence

public:
    PrinterManager();
    ~PrinterManager();

    // Delete copy and move to prevent accidental copying
    PrinterManager(const PrinterManager&) = delete;
    PrinterManager& operator=(const PrinterManager&) = delete;
    PrinterManager(PrinterManager&&) = delete;
    PrinterManager& operator=(PrinterManager&&) = delete;

    // Switches the printer on (eFuse) and starts the UART. Sends nothing: the
    // printer task configures the printer at the start of every job. If
    // anything fails the eFuse goes back LOW and isReady() stays false.
    void initialize();
    bool isReady() const { return ready.load(std::memory_order_acquire); }
    unsigned long getPowerOnMs() const { return powerOnMs.load(std::memory_order_acquire); }

    // Reads GPIO 15 with each pull and keeps the result (logs nothing: the
    // first call runs before the log queue exists). Leaves the pin INPUT_PULLUP.
    void probeDtrBeforePower();
    // Same, once the printer has had printerSettleMs to power up; logs both probes
    void probeDtrAfterPower();
    // Asks the printer for its paper state (DLE EOT 4), keeps it and returns
    // it. No reply within printerStatusReplyMs is UNKNOWN, logged once until
    // the printer answers again. Printer task only; takes the mutex.
    PaperState queryPaper();
    PaperState paperState() const { return (PaperState)(paper.load(std::memory_order_acquire) & 3u); }
    // millis() when the paper went out; meaningful only while paperState() is OUT
    unsigned long paperOutSinceMs() const { return paper.load(std::memory_order_acquire) & ~3u; }
    static const char *paperStateName(PaperState state);

    // DTR level now (0 or 1), for the start and end of each job
    int dtrLevel() const;

    // eFuse LOW for printerPowerCycleOffMs, then HIGH; the power-on time
    // restarts, so the next job waits the settle time again. If the printer
    // never started, runs initialize() instead. Printer task only.
    void powerCycle();

    // Only the printer task (src/core/print_queue.cpp) calls this; everyone
    // else queues a job with enqueuePrint()
    void printWithHeader(const String& headerText, const String& bodyText);
};

// Global printer manager instance
extern PrinterManager printerManager;

#endif // PRINTER_H
