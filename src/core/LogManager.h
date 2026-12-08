// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once

#include <Arduino.h>
#include <atomic>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/queue.h>
#include <esp_log.h>

/**
 * Single writer for the serial port. Every line, ours and ESP-IDF's, is copied
 * to the heap and queued; one task writes them, so lines never interleave and
 * a slow USB host never blocks the caller. A line is dropped when the queue is
 * full or before begin(); the next line that gets through says how many.
 *
 * Takes no application lock and reads no config, so it may be called from any
 * task at any point after begin(). Not from an ISR, and not inside a critical
 * section (it mallocs).
 */
class LogManager
{
public:
    static LogManager &instance();

    // Creates the queue and the writer task and takes over ESP-IDF's log
    // output. Call once, straight after Serial.begin().
    void begin();

    // Queues "<level> (<millis>) <tag>: <message>\n", the shape of ESP-IDF's
    // own lines. level is 'E', 'W' or 'I'.
    void log(char level, const char *tag, const char *fmt, ...) __attribute__((format(printf, 4, 5)));

private:
    static constexpr size_t queueDepth = 32;
    static constexpr size_t maxLineLength = 320; // Longer lines end in "..."
    static constexpr uint8_t maxIdleWrites = 20; // Writes taking nothing before a line is abandoned

    LogManager() = default;
    LogManager(const LogManager &) = delete;
    LogManager &operator=(const LogManager &) = delete;

    void send(char *line); // Takes ownership of a malloc'd line
    static void writerTask(void *param);
    static int espLogVprintf(const char *fmt, va_list args);

    QueueHandle_t logQueue = nullptr;
    std::atomic<uint32_t> droppedLines{0};
};
