// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "dtr_trace.h"
#ifndef RELEASE_BUILD
#include <Arduino.h>
#include <config/config.h>

namespace {
struct Event { uint32_t us; int level; const char *label; };
constexpr size_t capacity = 256;
Event samples[capacity];
size_t used = 0;
bool recording = false, overflow = false;
uint32_t origin = 0;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;

void IRAM_ATTR capture(const char *label)
{
    portENTER_CRITICAL_ISR(&mux);
    if (recording)
    {
        if (used == capacity) overflow = true;
        else samples[used++] = {uint32_t(micros() - origin), digitalRead(BOARD_PRINTER_DTR_PIN), label};
    }
    portEXIT_CRITICAL_ISR(&mux);
}
void IRAM_ATTR edge() { capture(nullptr); }
}

void markDtrTrace(const char *event) { capture(event); }

void startDtrTrace()
{
    if (recording) return;
    attachInterrupt(digitalPinToInterrupt(BOARD_PRINTER_DTR_PIN), edge, CHANGE);
    portENTER_CRITICAL(&mux);
    used = 0;
    overflow = false;
    origin = micros();
    samples[used++] = {0, digitalRead(BOARD_PRINTER_DTR_PIN), "start"};
    recording = true;
    portEXIT_CRITICAL(&mux);
    Serial.println("DTRTRACE recording for 30 s");
}

void pollDtrTrace()
{
    if (!recording || uint32_t(micros() - origin) < 30000000u) return;
    markDtrTrace("end");
    portENTER_CRITICAL(&mux);
    recording = false;
    portEXIT_CRITICAL(&mux);
    detachInterrupt(digitalPinToInterrupt(BOARD_PRINTER_DTR_PIN));
    for (size_t i = 0; i < used; ++i)
    {
        const auto &e = samples[i];
        Serial.printf("DTR,%lu,%d,%s\n", (unsigned long)e.us, e.level, e.label ? e.label : "edge");
    }
    Serial.println(overflow ? "DTRTRACE INVALID overflow" : "DTRTRACE complete");
}
#endif
