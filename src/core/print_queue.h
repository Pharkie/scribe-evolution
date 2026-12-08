// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef PRINT_QUEUE_H
#define PRINT_QUEUE_H

#include <Arduino.h>

// Every print is a job on one FreeRTOS queue (printQueueDepth deep), printed
// in order by one printer task, the only code that writes to the printer's
// UART. Producers never wait: a full queue is refused at once, and the caller
// reports it (503 on the web, a log line elsewhere).
//
// The printer task asks for its state (DLE EOT 1, 2, 4) before and after
// every job. While it is not ready (paper out, lid open, offline) the job at
// the head is held, the rest wait in the queue, and the task asks again every
// paperCheckMs. Once ready has held for printerReadySettleMs it prints
// paperBackMessage (only if the paper was out), then the held jobs in order.

// Where a job came from, for the log lines
enum class PrintSource : uint8_t
{
    WEB,     // /api/print-local, /api/print-ap-details
    CONTENT, // queueContentForPrinting (Unbidden Ink and other generated content)
    BUTTON,  // a hardware button printing locally
    MQTT,    // an inbound MQTT message
    STARTUP  // the startup or setup-mode slip
};

const char *printSourceName(PrintSource source);

// Creates the queue. Call once in setup() before anything can enqueue.
bool printQueueBegin();

// Starts the printer task. Call once in setup(), after printerManager.initialize()
// and the watchdog init. The task waits printerSettleMs after the printer's
// power came on before it sends the first byte.
bool startPrinterTask();

// Queues text to print under the current date and time. Never blocks.
// Returns false (and logs why) if the queue is full or was never created.
bool enqueuePrint(const String &text, PrintSource source);

// Queues a printer power-cycle (eFuse off, then on), run by the printer task
// in order with the prints. Never blocks; false (and a log line) if the queue
// is full or was never created.
bool enqueuePowerCycle();

// Jobs waiting: the queue plus the job held while the paper is out (not
// counting one being printed). Any task.
unsigned printQueueWaiting();

#endif // PRINT_QUEUE_H
