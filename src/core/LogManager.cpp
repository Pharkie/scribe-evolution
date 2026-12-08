// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "LogManager.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

LogManager &LogManager::instance()
{
    static LogManager instance;
    return instance;
}

void LogManager::begin()
{
    if (logQueue)
        return;

    // The queue holds pointers to heap copies of each line
    QueueHandle_t queue = xQueueCreate(queueDepth, sizeof(char *));
    if (!queue)
    {
        Serial.println("FATAL: LogManager queue creation failed");
        return;
    }

    // Core 0, away from loop() and the web server on core 1
    if (xTaskCreatePinnedToCore(writerTask, "LogWriter", 4096, queue,
                                configMAX_PRIORITIES - 2, nullptr, 0) != pdPASS)
    {
        Serial.println("FATAL: LogManager task creation failed");
        vQueueDelete(queue);
        return;
    }

    logQueue = queue;
    esp_log_set_vprintf(espLogVprintf);
}

void LogManager::log(char level, const char *tag, const char *fmt, ...)
{
    if (!logQueue)
        return; // Before begin(): nowhere to put it

    char line[maxLineLength];
    int prefixLen = snprintf(line, sizeof(line), "%c (%lu) %s: ", level, millis(), tag);
    if (prefixLen < 0 || prefixLen >= (int)sizeof(line) - 2)
        return; // Only a tag of ~300 characters could do this

    // Leave room for the newline
    size_t room = sizeof(line) - prefixLen - 1;
    va_list args;
    va_start(args, fmt);
    int msgLen = vsnprintf(line + prefixLen, room, fmt, args);
    va_end(args);
    if (msgLen < 0)
        return;

    size_t len = prefixLen + msgLen;
    if ((size_t)msgLen >= room)
    {
        len = sizeof(line) - 2;
        memcpy(line + len - 3, "...", 3);
    }
    line[len++] = '\n';

    char *copy = (char *)malloc(len + 1);
    if (!copy)
    {
        droppedLines++;
        return;
    }
    memcpy(copy, line, len);
    copy[len] = '\0';
    send(copy);
}

void LogManager::send(char *line)
{
    // Lines were lost since the last one got through: say so first. Rare, so
    // the second allocation does not matter.
    uint32_t dropped = droppedLines.exchange(0);
    if (dropped)
    {
        char notice[48];
        int noticeLen = snprintf(notice, sizeof(notice), "W (%lu) LOG: %lu lines dropped\n",
                                 millis(), (unsigned long)dropped);
        size_t len = strlen(line);
        char *joined = (char *)malloc(noticeLen + len + 1);
        if (!joined)
        {
            free(line);
            droppedLines += dropped + 1;
            return;
        }
        memcpy(joined, notice, noticeLen);
        memcpy(joined + noticeLen, line, len + 1);
        free(line);
        line = joined;
    }

    if (xQueueSend(logQueue, &line, 0) != pdTRUE)
    {
        free(line);
        droppedLines += dropped + 1;
    }
}

void LogManager::writerTask(void *param)
{
    QueueHandle_t queue = (QueueHandle_t)param;
    char *line = nullptr;
    bool cutShort = false; // The last line did not go out whole
    bool stalled = false;  // The last line was given up on: try each line once until a write takes bytes
    while (true)
    {
        if (xQueueReceive(queue, &line, portMAX_DELAY) == pdTRUE)
        {
            // HWCDC::write() can take only part of a line (its ring buffer is
            // full while the host is slow) or none (its lock timed out), and
            // it says so only through its return value. Send the rest, or
            // the next line would be glued onto a stump.
            if (cutShort)
            {
                Serial.write('\n');
                cutShort = false;
            }
            size_t len = strlen(line);
            size_t done = 0;
            uint8_t idle = 0;
            while (done < len)
            {
                size_t n = Serial.write((const uint8_t *)line + done, len - done);
                done += n;
                if (n > 0)
                    idle = 0;
                else if (stalled || ++idle >= maxIdleWrites)
                    break; // Give up on this line
                else
                    vTaskDelay(1);
            }
            cutShort = done < len;
            stalled = cutShort || (stalled && done == 0);
            free(line);
        }
    }
}

// ESP-IDF's lines arrive already formatted ("W (1234) wifi: ..."). Measure
// first so the copy is exact and nothing large lands on the caller's stack:
// these come from system tasks (WiFi, esp-mqtt) with small stacks.
int LogManager::espLogVprintf(const char *fmt, va_list args)
{
    LogManager &mgr = instance();
    if (!mgr.logQueue)
        return 0;

    va_list measure;
    va_copy(measure, args);
    int len = vsnprintf(nullptr, 0, fmt, measure);
    va_end(measure);
    if (len <= 0)
        return 0;

    bool cut = len >= (int)maxLineLength;
    if (cut)
        len = maxLineLength - 1;

    char *line = (char *)malloc(len + 1);
    if (!line)
    {
        mgr.droppedLines++;
        return 0;
    }
    vsnprintf(line, len + 1, fmt, args);
    if (cut)
        line[len - 1] = '\n';
    mgr.send(line);
    return len;
}
