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

    // Only the printer task (src/core/print_queue.cpp) calls this; everyone
    // else queues a job with enqueuePrint()
    void printWithHeader(const String& headerText, const String& bodyText);
};

// Global printer manager instance
extern PrinterManager printerManager;

#endif // PRINTER_H
