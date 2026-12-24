// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef PRINT_QUEUE_H
#define PRINT_QUEUE_H

#include <Arduino.h>

// At most eight RAM-resident slips, including a slip being sent.
constexpr unsigned pairedQueueDepth = 8;
bool printQueuePaused();
const char *printerFaultName();
struct WaitingSlip { String text; const char *source; };
int snapshotPrintQueue(WaitingSlip (&jobs)[pairedQueueDepth]);
const char *printerBlockReason();
// Whether that reason is only a full queue
bool isQueueFull(const char *blockReason);
void confirmPrinterJob(const char *line);

// Where a job came from, for the log lines
enum class PrintSource : uint8_t
{
    WEB,     // /api/print-local
    AP_DETAILS, // Private credentials, never expose in queue snapshots
    CONTENT, // queueContentForPrinting (generated content)
    BUTTON,  // a hardware button printing locally
    MQTT     // inbound MQTT
};

const char *printSourceName(PrintSource source);

// Creates the queue. Call once in setup() before anything can enqueue.
bool printQueueBegin();

bool startPrinterTask();

// Queues text to print under the current date and time. Never blocks.
// Returns false if unavailable, full or the message cannot be admitted.
// queueFull (mqttReceiptsEnabled only): set to whether a full queue was why.
bool enqueuePrint(const String &text, PrintSource source, int trackingSlot = 0, bool *queueFull = nullptr);

unsigned printQueueWaiting();

// GET never triggers a check. Each print has its own preflight.
bool requestPaperCheck();
#ifndef RELEASE_BUILD
bool requestStatus4();
#endif
bool paperCheckAvailable();
bool paperCheckRunning();
uint32_t paperCheckedAtMs();

// Passive indication only. Sending describes UART activity only.
// Reading this never talks to the printer.
enum class PrintActivity : uint8_t { Idle, Sending, Printing, Failed, WaitingForReply };
PrintActivity printActivity();
#ifndef RELEASE_BUILD
int lastPrinterReply();
#endif

#endif // PRINT_QUEUE_H
