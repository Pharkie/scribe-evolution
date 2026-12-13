// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef PRINT_QUEUE_H
#define PRINT_QUEUE_H

#include <Arduino.h>

// Every print is a job on one FreeRTOS queue (printQueueDepth deep), printed
// in order by one printer task, the only code that writes to the printer's
// UART. Producers never wait: a full queue is refused at once, and the caller
// reports it (503 on the web, a log line elsewhere).
//
// Jobs print in order, each paced: the next job's bytes go only once the
// last job has had its estimated print time (printerLineMs a line, at least
// printerJobGapMs). The task asks the printer's state only while it is idle
// and quiet (printerQuietBeforeAskMs since the last byte), never around a
// job. While that state is paper out or error, jobs wait in the queue; when
// it is ready again the back message prints first (if the paper was out),
// then the waiting jobs one at a time, paced.

// Where a job came from, for the log lines
enum class PrintSource : uint8_t
{
    WEB,     // /api/print-local, /api/print-ap-details
    CONTENT, // queueContentForPrinting (generated content)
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
bool enqueuePrint(const String &text, PrintSource source, int trackingSlot = 0);

// Queues a printer power-cycle (eFuse off, then on), run by the printer task
// in order with the prints. Never blocks; false (and a log line) if the queue
// is full or was never created.
bool enqueuePowerCycle();

// Jobs waiting in the queue, held ones included (not counting one being
// printed). Any task.
unsigned printQueueWaiting();

// Passive indication only. Printing includes the estimated paper travel
// after transmission. Reading this never talks to the printer.
enum class PrintActivity : uint8_t { Idle, Sending, Printing, Failed };
PrintActivity printActivity();

#endif // PRINT_QUEUE_H
