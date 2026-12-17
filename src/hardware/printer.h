// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef PRINTER_H
#define PRINTER_H

#include <Arduino.h>
#include <HardwareSerial.h>
#include <esp_timer.h>
#include <vector>
#include <atomic>
#include <config/config.h>
#include <utils/character_mapping.h>
#include <core/ManagerLock.h>

#include "PrinterSafety.h"

// OUT and ERROR hold prints
inline bool paperStateHolds(PaperState state)
{
    return state == PaperState::OUT || state == PaperState::ERROR;
}

class PrinterManager
{
private:
    SemaphoreHandle_t mutex;
    alignas(4) std::atomic<bool> ready;  // 4-byte aligned for ESP32-S3 atomic operations
    std::atomic<unsigned long> powerOnMs; // millis() when the eFuse switched the printer on
    const int maxCharsPerLine = 32;
    HardwareSerial* uart;  // A pointer, created in initialize(), so no UART is set up by a global constructor

    // Private helper methods - MUST be called with mutex already held
    void configureInternal(); // ESC @, rotation: before every job
    void powerOffInternal();  // eFuse LOW
    void sendRotationCommandInternal();
    void setInverseInternal(bool enable);
    void advancePaperInternal(int lines);
    int printWrappedInternal(const String& text); // Returns the lines sent

    // Printer state: one atomic, read by any task without the lock. The low
    // two bits are the PaperState; the rest is millis() when it stopped
    // being ready (to 4 ms), meaningful only while it holds prints.
    std::atomic<uint32_t> paper;
    std::atomic<bool> expired{false};
    bool failedWrite = false;
    void writeByte(uint8_t value);
    esp_timer_handle_t exchangeTimer = nullptr;
    bool beginPaired();
    bool openExchange();
    int readStatusByte(uint8_t n);
#ifndef RELEASE_BUILD
    PaperState readStatus4(PrinterSafety::Fault &fault);
#endif
    bool endExchange(PaperState result, bool attempted);
    void initialize();
    PaperState queryStatus();
    int printWithHeader(const String& headerText, const String& bodyText);
    friend class PrinterSession;

public:
    static bool prepareBody(const String &text, String &body);
    PrinterManager();
    ~PrinterManager();

    // Delete copy and move to prevent accidental copying
    PrinterManager(const PrinterManager&) = delete;
    PrinterManager& operator=(const PrinterManager&) = delete;
    PrinterManager(PrinterManager&&) = delete;
    PrinterManager& operator=(PrinterManager&&) = delete;

    bool canCheckAgain() const { return !expired.load(); }
    bool isReady() const { return ready.load(std::memory_order_acquire) && !expired.load(); }
    unsigned long getPowerOnMs() const { return powerOnMs.load(std::memory_order_acquire); }

    PaperState paperState() const { return (PaperState)(paper.load(std::memory_order_acquire) & 3u); }
    // millis() when it stopped being ready; meaningful only while paperStateHolds()
    unsigned long paperOutSinceMs() const { return paper.load(std::memory_order_acquire) & ~3u; }
    static const char *paperStateName(PaperState state);

};

// Global printer manager instance
extern PrinterManager printerManager;

#endif // PRINTER_H
