// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef PRINT_QUEUE_H
#define PRINT_QUEUE_H

#include <Arduino.h>

// Commissioning: no backlog. One pending slip, bound to a local confirmation.
// Fault, timeout or completed session closes admission until the next boot.
const char *printerBlockReason();
void confirmPrinterJob(const char *line);

// Where a job came from, for the log lines
enum class PrintSource : uint8_t
{
    WEB,     // /api/print-local, /api/print-ap-details
    CONTENT, // queueContentForPrinting (generated content)
    BUTTON,  // a hardware button printing locally
    MQTT     // inbound MQTT
};

const char *printSourceName(PrintSource source);

// Creates the queue. Call once in setup() before anything can enqueue.
bool printQueueBegin();

bool startPrinterTask();

// Queues text to print under the current date and time. Never blocks.
// Returns false (and logs why) if the queue is full or was never created.
bool enqueuePrint(const String &text, PrintSource source, int trackingSlot = 0);

unsigned printQueueWaiting();

// Passive indication only. Printing includes waiting for verified completion
// after transmission. Reading this never talks to the printer.
enum class PrintActivity : uint8_t { Idle, Sending, Printing, Failed };
PrintActivity printActivity();

#endif // PRINT_QUEUE_H
