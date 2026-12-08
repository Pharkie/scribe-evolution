// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef TIME_UTILS_H
#define TIME_UTILS_H

#include <Arduino.h>
#include <ezTime.h>
#include <config/config.h>

/**
 * @brief Create the lock that guards the local time zone. Call once in
 * setup(), before anything reads the time.
 */
bool timeUtilsBegin();

// Function declarations
String getFormattedDateTime();
String formatCustomDate(String customDate);
String formatRFC2822Date(const String &rfc2822Date);
String getISOTimestamp();
String getDeviceBootTime();
void setupTime();

// True once the clock has been set from NTP
bool isTimeSynced();

// Hour (0-23) and minute (0-59) in the configured local time zone.
// UTC while no zone has been applied.
int getLocalHour();
int getLocalMinute();

// True when the name is one of the time zones built into the firmware
// (src/config/tz_rules.h). Exact match, case included.
bool isKnownTimezone(const String &name);

// Apply a built-in zone's rule at once, with no network. Returns false (and
// logs) for an empty or unknown name, or when the zone lock is busy; the zone
// applied before stays.
bool updateTimezone(const String &name);

// Apply the configured zone. Call once in setup(), before WiFi. An empty or
// unknown name is logged as an error and the device runs on UTC.
void applyConfiguredTimezone();

// Additional functions for memo placeholder expansion
String getMemoDate();          // Format: "24Aug25"
String getMemoTime();          // Format: "12:30"
String getMemoWeekday();       // Format: "Sunday"
String getDeviceUptime();      // Format: "2h13m"

#endif // TIME_UTILS_H
