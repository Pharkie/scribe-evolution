// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "unbidden_ink.h"
#include <core/system_health.h>
#include <config/config.h>
#include <core/config_loader.h>
#include <utils/time_utils.h>
#include <core/logging.h>
#include <web/web_server.h>
#include "content_handlers.h"
#include <LittleFS.h>
#include <ArduinoJson.h>
#include <core/worker.h>
#include <hardware/printer.h>

// Unbidden Ink timing variables
static unsigned long nextUnbiddenInkTime = 0;

// Dynamic settings instance
static UnbiddenInkSettings currentSettings;

// Load settings from the runtime configuration system
void loadUnbiddenInkSettings()
{
    const RuntimeConfig &config = getRuntimeConfig();

    // Use configuration from the main config system
    currentSettings.enabled = config.unbiddenInkEnabled;
    currentSettings.prompt = config.unbiddenInkPrompt.c_str();
    currentSettings.startHour = config.unbiddenInkStartHour;
    currentSettings.endHour = config.unbiddenInkEndHour;
    currentSettings.frequencyMinutes = config.unbiddenInkFrequencyMinutes;
}

void initializeUnbiddenInk()
{
    // Use the new manager function for consistent behavior
    startUnbiddenInk(false); // false = don't schedule immediately, use normal timing
}

bool isInWorkingHours()
{
    if (!currentSettings.enabled)
    {
        return false;
    }

    // Working hours are local time. Without a synced clock there is no valid hour.
    if (!isTimeSynced())
    {
        return false;
    }
    int currentHour = getLocalHour();

    // Check if current hour is within working hours
    return (currentHour >= currentSettings.startHour && currentHour < currentSettings.endHour);
}

void scheduleNextUnbiddenInk()
{
    if (!currentSettings.enabled)
    {
        return;
    }

    // Calculate frequency in milliseconds
    unsigned long frequencyMs = currentSettings.frequencyMinutes * 60 * 1000;

    // Calculate ±20% range around the target frequency
    // For 15 mins: 12-18 mins (80%-120% of target)
    // For 60 mins: 48-72 mins (80%-120% of target)
    unsigned long minTime = (frequencyMs * 80) / 100;  // 80% of frequency
    unsigned long maxTime = (frequencyMs * 120) / 100; // 120% of frequency

    // Random time within the ±20% range
    unsigned long randomOffset = random(minTime, maxTime);

    // Check the proposed time against the working hours, in local minutes of the day
    if (isTimeSynced())
    {
        const int minutesPerDay = 24 * 60;
        int nowMinute = getLocalHour() * 60 + getLocalMinute();
        int proposedMinute = (int)((nowMinute + randomOffset / 60000UL) % minutesPerDay);
        int startMinute = currentSettings.startHour * 60;
        int endMinute = currentSettings.endHour * 60;

        // If proposed time is outside working hours, schedule for the start of the next window
        if (proposedMinute < startMinute || proposedMinute >= endMinute)
        {
            int minutesUntilStart = (startMinute - nowMinute + minutesPerDay) % minutesPerDay;

            // Add small random jitter (0-60 seconds)
            randomOffset = (unsigned long)minutesUntilStart * 60UL * 1000UL + random(0, 60000);
        }
    }

    nextUnbiddenInkTime = millis() + randomOffset;
    LOG_NOTICE("UNBIDDENINK", "next message in %lu min", randomOffset / 60000UL);
}

void checkUnbiddenInk()
{
    if (!currentSettings.enabled)
    {
        return;
    }

    unsigned long currentTime = millis();

    // Check if it's time for an Unbidden Ink message (rollover-safe comparison)
    if ((long)(currentTime - nextUnbiddenInkTime) >= 0)
    {
        // Check if we're within working hours
        if (!isInWorkingHours())
        {
            LOG_NOTICE("UNBIDDENINK", "skipped: outside working hours %02d:00-%02d:00",
                       currentSettings.startHour, currentSettings.endHour);
            scheduleNextUnbiddenInk();
            return;
        }

        if (printerLeftOff())
        {
            LOG_NOTICE("UNBIDDENINK", "skipped: printer left off, no AI call");
            scheduleNextUnbiddenInk();
            return;
        }

        // Out of paper or in error: no AI call, so no credit is spent and no
        // job joins the ones waiting for the printer
        PaperState paper = printerManager.paperState();
        if (paperStateHolds(paper))
        {
            LOG_NOTICE("UNBIDDENINK", "skipped: %s, no AI call",
                       paper == PaperState::OUT ? "out of paper" : "printer error");
            scheduleNextUnbiddenInk();
            return;
        }

        // The worker writes and prints it; loop never waits on the AI. A full
        // work queue (logged by submitPrintJob) skips this one: the next is
        // scheduled either way.
        if (submitPrintJob(ContentActionType::UNBIDDEN_INK, PrintSource::CONTENT))
        {
            LOG_NOTICE("UNBIDDENINK", "message queued for the worker");
        }

        scheduleNextUnbiddenInk();
    }
}

String getUnbiddenInkPrompt()
{
    // Read live, so a prompt saved while the feature is disabled is not stale
    return getRuntimeConfig().unbiddenInkPrompt;
}

unsigned long getNextUnbiddenInkTime()
{
    return nextUnbiddenInkTime;
}

void startUnbiddenInk(bool immediate)
{
    // Safe mode switches Unbidden Ink off, at boot and after a settings save
    if (isSafeMode())
    {
        LOG_WARNING("UNBIDDENINK", "Safe mode: not started");
        return;
    }

    // Load current settings from runtime config
    loadUnbiddenInkSettings();

    if (!currentSettings.enabled)
    {
        return;
    }

    // Schedule the first/next print
    if (immediate)
    {
        // Schedule very soon (within 1-2 minutes) for immediate feedback
        unsigned long shortDelay = random(60000, 120000); // 1-2 minutes
        nextUnbiddenInkTime = millis() + shortDelay;
        LOG_NOTICE("UNBIDDENINK", "started, first message in %lu s", shortDelay / 1000);
    }
    else
    {
        // Schedule normally
        scheduleNextUnbiddenInk();
    }
}

void stopUnbiddenInk()
{
    // Clear the schedule
    nextUnbiddenInkTime = 0;

    // Update settings to reflect disabled state
    currentSettings.enabled = false;

    LOG_NOTICE("UNBIDDENINK", "stopped");
}

void restartUnbiddenInk()
{
    // Stop current scheduling
    stopUnbiddenInk();

    // Brief delay for clean state transition
    delay(10);

    // Start with new settings
    startUnbiddenInk(true); // Immediate scheduling for quick feedback
}
