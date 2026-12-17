// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "time_utils.h"
#include <core/logging.h>
#include <core/config_utils.h>
#include <config/config.h>
#include <core/config_loader.h>
#include <core/network.h>
#include <ezTime.h>
#include <esp_task_wdt.h>
#include <core/ManagerLock.h>
#include <config/tz_rules.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>

// External reference to boot time from main.cpp
extern String deviceBootTime;

// The local time zone. Every call on localTZ is inside the helpers below,
// under tzMutex: the main loop, async_tcp, the printer task, the esp-mqtt task
// and the worker all read the time, and a settings save on async_tcp applies a
// new zone. The lock is held only around the ezTime call itself (pure
// arithmetic and string building), and nothing logs inside it.
static Timezone localTZ;
static SemaphoreHandle_t tzMutex = nullptr;
static const uint32_t tzLockTimeoutMs = 100; // loop and async_tcp never wait longer

// True once a zone's rule is on localTZ; until then UTC is used. Under tzMutex.
static bool zoneApplied = false;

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
    if (lock.isLocked() && zoneApplied)
    {
        return localTZ.dateTime(format);
    }
    return UTC.dateTime(format);
}

// A UTC instant in the local zone, or in UTC while no zone is applied
static String localDateTimeOf(time_t utcTime, const String &format)
{
    ManagerLock lock(tzMutex, "TZ", tzLockTimeoutMs);
    if (lock.isLocked() && zoneApplied)
    {
        return localTZ.dateTime(utcTime, UTC_TIME, format);
    }
    return UTC.dateTime(utcTime, format);
}

// Hour (minute false) or minute (minute true) of the local time, UTC while none is applied
static int localHourOrMinute(bool minute)
{
    ManagerLock lock(tzMutex, "TZ", tzLockTimeoutMs);
    if (lock.isLocked() && zoneApplied)
    {
        return minute ? localTZ.minute() : localTZ.hour();
    }
    return minute ? UTC.minute() : UTC.hour();
}

// The rule of a built-in zone name (exact match), or nullptr
static const char *findZoneRule(const String &name)
{
    size_t low = 0;
    size_t high = tzZoneCount;
    while (low < high)
    {
        size_t mid = low + (high - low) / 2;
        int order = strcmp(name.c_str(), tzZoneTable[mid].name);
        if (order == 0)
        {
            return tzRuleTable[tzZoneTable[mid].rule];
        }
        if (order < 0)
        {
            high = mid;
        }
        else
        {
            low = mid + 1;
        }
    }
    return nullptr;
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
        if (timeStatus() == timeNotSet) delay(100); // Yield only while waiting for NTP.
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

bool isKnownTimezone(const String &name)
{
    return findZoneRule(name) != nullptr;
}

bool updateTimezone(const String &name)
{
    const char *rule = findZoneRule(name);
    if (rule == nullptr)
    {
        LOG_ERROR("TIME", "Unknown time zone '%s'", name.c_str());
        return false;
    }
    bool applied = false;
    {
        ManagerLock lock(tzMutex, "TZ", tzLockTimeoutMs);
        if (lock.isLocked())
        {
            localTZ.setPosix(rule);
            zoneApplied = true;
            applied = true;
        }
    }
    if (applied)
    {
        LOG_NOTICE("TIME", "Time zone now %s (%s)", name.c_str(), rule);
    }
    else
    {
        LOG_ERROR("TIME", "Time zone %s not applied: lock busy", name.c_str());
    }
    return applied;
}

void applyConfiguredTimezone()
{
    const String &zone = getRuntimeConfig().timezone;
    if (!updateTimezone(zone))
    {
        LOG_ERROR("TIME", "Configured time zone '%s' not applied, running on UTC", zone.c_str());
    }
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
