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

    // Paper status PROBE: three queries, each answered by one byte on RX if
    // the printer knows it. The last raw reply of each is kept for
    // /api/diagnostics (-1 none, never asked: -2). To be replaced once the
    // owner's test shows which query works.
    static const int statusQueryCount = 3;
    std::atomic<int> lastStatusReply[statusQueryCount];
    std::atomic<unsigned long> lastStatusReplyMs[statusQueryCount];
    void probeStatusInternal(const char *when); // mutex held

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
    // Sends the three paper status queries and logs each result. Printer
    // task only; takes the mutex.
    void probeStatus(const char *when);
    // Names, and the last raw reply (-1 none, -2 not asked yet) and its wait in ms
    static const char *statusQueryName(int i);
    int statusReply(int i) const { return lastStatusReply[i].load(std::memory_order_acquire); }
    unsigned long statusReplyMs(int i) const { return lastStatusReplyMs[i].load(std::memory_order_acquire); }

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
