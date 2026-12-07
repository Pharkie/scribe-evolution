// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "time_utils.h"
#include "retry_utils.h"
#include <core/logging.h>
#include <core/config_utils.h>
#include <config/config.h>
#include <core/config_loader.h>
#include <core/network.h>
#include <ezTime.h>
#include <esp_task_wdt.h>
#include <core/ManagerLock.h>
#include <core/worker.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>

// External reference to boot time from main.cpp
extern String deviceBootTime;

// The local time zone. Every call on localTZ is inside the helpers below,
// under tzMutex: the main loop, async_tcp, the printer task, the esp-mqtt task
// and the worker all read the time, and the worker applies a looked-up zone.
// The lock is held only around the ezTime call itself (pure arithmetic and
// string building), never across a lookup, and nothing logs inside it.
static Timezone localTZ;
static SemaphoreHandle_t tzMutex = nullptr;
static const uint32_t tzLockTimeoutMs = 100; // loop and async_tcp never wait longer

// Olson name of the zone applied to localTZ, empty while none is (UTC is used).
// Ours, because setPosix() clears ezTime's own. Under tzMutex.
static String appliedOlson;

bool timeUtilsBegin()
{
    if (tzMutex == nullptr)
    {
        tzMutex = xSemaphoreCreateMutex();
    }
    return tzMutex != nullptr;
}

// The local time in `format`, or UTC while no zone is applied
static String localDateTime(const String &format)
{
    ManagerLock lock(tzMutex, "TZ", tzLockTimeoutMs);
    if (lock.isLocked() && appliedOlson.length() > 0)
    {
        return localTZ.dateTime(format);
    }
    return UTC.dateTime(format);
}

// A UTC instant in the local zone, or in UTC while no zone is applied
static String localDateTimeOf(time_t utcTime, const String &format)
{
    ManagerLock lock(tzMutex, "TZ", tzLockTimeoutMs);
    if (lock.isLocked() && appliedOlson.length() > 0)
    {
        return localTZ.dateTime(utcTime, UTC_TIME, format);
    }
    return UTC.dateTime(utcTime, format);
}

// Hour (minute false) or minute (minute true) of the local time, UTC while none is applied
static int localHourOrMinute(bool minute)
{
    ManagerLock lock(tzMutex, "TZ", tzLockTimeoutMs);
    if (lock.isLocked() && appliedOlson.length() > 0)
    {
        return minute ? localTZ.minute() : localTZ.hour();
    }
    return minute ? UTC.minute() : UTC.hour();
}

static bool isZoneApplied(const String &zone)
{
    ManagerLock lock(tzMutex, "TZ", tzLockTimeoutMs);
    // The cache gives the Olson name back with its case restored on a best
    // effort only, so compare without case
    return lock.isLocked() && appliedOlson.length() > 0 && appliedOlson.equalsIgnoreCase(zone);
}

// Put a zone on localTZ; waits on nothing but the lock.
static bool applyZone(const String &olson, const String &posix)
{
    {
        ManagerLock lock(tzMutex, "TZ", tzLockTimeoutMs);
        if (lock.isLocked())
        {
            localTZ.setPosix(posix);
            appliedOlson = olson;
            return true;
        }
    }
    LOG_ERROR("TIME", "Time zone %s not applied: lock busy", olson.c_str());
    return false;
}

// The configured zone name
static String configuredZone()
{
    const RuntimeConfig &config = getRuntimeConfig();
    return config.timezone.length() > 0 ? config.timezone : String(defaultTimezone);
}

String getFormattedDateTime()
{
    // Format: "Tue 22 Jul 2025 14:30"
    return localDateTime("D d M Y H:i");
}

String formatCustomDate(String customDate)
{
    // Use ezTime's makeTime for robust date parsing with minimal custom logic
    customDate.trim();

    int year = 0, month = 0, day = 0;
    bool parsed = false;

    // Try different date formats in order of preference
    // Add bounds checking for year, month, day to prevent overflow
    if (sscanf(customDate.c_str(), "%4d-%2d-%2d", &year, &month, &day) == 3)
    {
        // ISO format: YYYY-MM-DD or DD-MM-YYYY
        // Validate parsed values are in reasonable ranges
        if (year >= 1900 && year <= 2100 && month >= 1 && month <= 12 && day >= 1 && day <= 31)
        {
            parsed = true;
        }
    }
    else if (sscanf(customDate.c_str(), "%2d/%2d/%4d", &day, &month, &year) == 3)
    {
        // European format: DD/MM/YYYY
        // Validate parsed values are in reasonable ranges
        if (year >= 1900 && year <= 2100 && month >= 1 && month <= 12 && day >= 1 && day <= 31)
        {
            parsed = true;
        }
    }

    if (parsed)
    {
        // Handle 2-digit years sensibly: 69 and below = 2069+, 70+ = 1970+
        if (year < 100)
        {
            year += (year <= 69) ? 2000 : 1900;
        }

        // Try the parsed format first
        time_t parsedTime = makeTime(0, 0, 0, day, month, year);
        if (parsedTime != 0) // makeTime returns 0 for invalid dates
        {
            String formatted = UTC.dateTime(parsedTime, "D d M Y H:i");
            // Parsed date successfully (from input)
            return formatted;
        }

        // If European format failed and day <= 12, try US format (MM/DD/YYYY)
        if (day <= 12 && month <= 31 && day != month)
        {
            parsedTime = makeTime(0, 0, 0, month, day, year);
            if (parsedTime != 0)
            {
                String formatted = UTC.dateTime(parsedTime, "D d M Y H:i");
                // Parsed date successfully (US format)
                return formatted;
            }
        }
    }

    // If all parsing failed, fall back to current time
    // Invalid date format, using current date
    // Supported formats: YYYY-MM-DD, DD/MM/YYYY, MM/DD/YYYY
    return getFormattedDateTime();
}

String formatRFC2822Date(const String &rfc2822Date)
{
    // Parse RFC 2822 format: "Mon, 16 Aug 2025 23:00:00 GMT"
    // Extract components for makeTime
    int commaPos = rfc2822Date.indexOf(", ");
    if (commaPos == -1)
        return "";

    String dateTimePart = rfc2822Date.substring(commaPos + 2);

    // Parse "16 Aug 2025 23:00:00 GMT"
    int spacePos1 = dateTimePart.indexOf(' ');                // After day
    int spacePos2 = dateTimePart.indexOf(' ', spacePos1 + 1); // After month
    int spacePos3 = dateTimePart.indexOf(' ', spacePos2 + 1); // After year

    if (spacePos1 <= 0 || spacePos2 <= spacePos1 || spacePos3 <= spacePos2)
        return "";

    int day = dateTimePart.substring(0, spacePos1).toInt();
    String monthStr = dateTimePart.substring(spacePos1 + 1, spacePos2);
    int year = dateTimePart.substring(spacePos2 + 1, spacePos3).toInt();
    String timeStr = dateTimePart.substring(spacePos3 + 1, spacePos3 + 9); // "HH:MM:SS"

    // Convert month name to number
    int month = 0;
    if (monthStr == "Jan")
        month = 1;
    else if (monthStr == "Feb")
        month = 2;
    else if (monthStr == "Mar")
        month = 3;
    else if (monthStr == "Apr")
        month = 4;
    else if (monthStr == "May")
        month = 5;
    else if (monthStr == "Jun")
        month = 6;
    else if (monthStr == "Jul")
        month = 7;
    else if (monthStr == "Aug")
        month = 8;
    else if (monthStr == "Sep")
        month = 9;
    else if (monthStr == "Oct")
        month = 10;
    else if (monthStr == "Nov")
        month = 11;
    else if (monthStr == "Dec")
        month = 12;

    if (month == 0)
        return "";

    // Parse time
    if (timeStr.length() < 8)
        return "";
    int hour = timeStr.substring(0, 2).toInt();
    int minute = timeStr.substring(3, 5).toInt();
    int second = timeStr.substring(6, 8).toInt();

    // Create time_t using ezTime's makeTime
    time_t parsedTime = makeTime(hour, minute, second, day, month, year);
    if (parsedTime <= 0)
        return "";

    // The feed gives GMT. Show it in local time, like every other timestamp.
    // Format to match other quick actions: "Mon 16 Aug 23:00"
    return localDateTimeOf(parsedTime, "D d M H:i");
}

String getISOTimestamp()
{
    // Return ISO 8601 timestamp in UTC: 2025-01-01T12:00:00Z
    return UTC.dateTime("Y-m-d\\TH:i:s\\Z");
}

void setupTime()
{
    // Use the cached zone when it is the configured one. Read before the clock
    // is set: ezTime refreshes a stale cache with a blocking lookup, but only
    // when the clock says the cache is old, and an unset clock never does.
    // Otherwise the device runs on UTC until the worker's lookup lands.
    {
        Timezone cacheReader;
        String zone = configuredZone();
        if (cacheReader.setCache(0) && cacheReader.getOlson().equalsIgnoreCase(zone))
        {
            applyZone(zone, cacheReader.getPosix());
            LOG_NOTICE("TIME", "Time zone %s from the cache", zone.c_str());
        }
        else
        {
            LOG_NOTICE("TIME", "Time zone %s not cached, using UTC until it is looked up", zone.c_str());
        }
    }

    // Configure NTP servers from config
    for (int i = 0; i < ntpServerCount; i++)
    {
        setServer(ntpServers[i]);
    }

    // Set timeout for initial sync
    setInterval(ntpSyncTimeoutSeconds);

    unsigned long startTime = millis();

    // Use ezTime's built-in timeout but with watchdog resets
    unsigned long lastWatchdogReset = millis();
    bool syncStarted = false;

    while (timeStatus() == timeNotSet && (millis() - startTime) < (ntpSyncTimeoutSeconds * 1000))
    {
        // Start sync process once
        if (!syncStarted)
        {
            updateNTP(); // Trigger NTP update
            syncStarted = true;
        }

        // Process ezTime events
        events();

        // Reset watchdog every 5 seconds during NTP sync wait
        if (millis() - lastWatchdogReset > 5000)
        {
            esp_task_wdt_reset();
            lastWatchdogReset = millis();
        }
        delay(100); // Small delay to prevent tight polling
    }
    if (timeStatus() != timeSet)
    {
        LOG_WARNING("TIME", "NTP sync failed within %d seconds", ntpSyncTimeoutSeconds);
    }
    else
    {
        // The one wall-clock reading in the log: maps the millis prefix to UTC
        LOG_NOTICE("TIME", "NTP synced in %lu ms: %s", millis() - startTime, getISOTimestamp().c_str());
    }

    // Set ongoing sync interval
    setInterval(ntpSyncIntervalSeconds);

    // The zone is not looked up here: a lookup waits on the internet for
    // seconds. maintainTimezone() queues it on the worker once that runs.
}

String getDeviceBootTime()
{
    return deviceBootTime;
}

String getMemoDate()
{
    // Format: "24Aug25" (ddMmmyy)
    return localDateTime("dMy");
}

String getMemoTime()
{
    // Format: "12:30" (HH:MM)
    return localDateTime("H:i");
}

String getMemoWeekday()
{
    // Format: "Sunday" (full day name)
    return localDateTime("l");
}

String getDeviceUptime()
{
    // Format: "2h13m" (hours and minutes)
    unsigned long uptimeMs = millis();
    unsigned long hours = uptimeMs / 3600000;
    unsigned long minutes = (uptimeMs % 3600000) / 60000;

    return String(hours) + "h" + String(minutes) + "m";
}

bool updateTimezone(const String &newTimezone)
{
    if (newTimezone.length() == 0 || newTimezone.length() > cfgMaxTimezoneLength || newTimezone.indexOf(' ') != -1)
    {
        LOG_WARNING("TIME", "Time zone name '%s' refused: empty, too long or has a space", newTimezone.c_str());
        return false;
    }
    if (newTimezone == "UTC" || newTimezone == "GMT")
    {
        // No lookup: the rule is the name
        return applyZone(newTimezone, newTimezone + "0");
    }
    // The lookup waits on the internet: the worker does it. A failure is
    // logged there and the old zone stays; maintainTimezone() tries again.
    return submitTimezoneJob(newTimezone);
}

bool timezoneLookup(const String &zone, String &olson, String &posix)
{
    // A scratch object, not localTZ: the lookup blocks for seconds and must
    // not hold tzMutex. setCache(0) before setLocation(), so the lookup writes
    // the cache (EEPROM address 0, 50 bytes) that the next boot reads. Each
    // lookup opens its own UDP socket, so no network lock is needed.
    Timezone scratch;
    scratch.setCache(0);
    bool found = retryWithBackoff([&]() -> bool {
        return scratch.setLocation(zone);
    }, 3, 1000); // 3 tries, 1 s base delay: the worker is not on the watchdog
    if (!found)
    {
        LOG_WARNING("TIME", "Lookup of time zone %s failed after 3 tries, keeping the current zone", zone.c_str());
        return false;
    }
    olson = scratch.getOlson();
    posix = scratch.getPosix();
    return true;
}

bool timezoneApply(const String &olson, const String &posix)
{
    if (!applyZone(olson, posix))
    {
        return false;
    }
    LOG_NOTICE("TIME", "Time zone now %s (%s)", olson.c_str(), posix.c_str());
    return true;
}

bool isTimeSynced()
{
    return timeStatus() == timeSet;
}

int getLocalHour()
{
    return localHourOrMinute(false);
}

int getLocalMinute()
{
    return localHourOrMinute(true);
}

void maintainTimezone()
{
    static unsigned long lastTryMs = 0;
    if (timeStatus() != timeSet)
    {
        return;
    }
    String zone = configuredZone();
    if (isZoneApplied(zone))
    {
        return;
    }
    if (lastTryMs != 0 && (millis() - lastTryMs) < 600000UL)
    {
        return;
    }
    lastTryMs = millis();
    if (lastTryMs == 0)
    {
        lastTryMs = 1; // 0 means "never tried"
    }

    LOG_NOTICE("TIME", "Time zone %s not applied, queueing a lookup", zone.c_str());
    updateTimezone(zone); // logs why when it cannot queue; tried again in 10 minutes
}
