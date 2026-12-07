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

// If the configured zone is not the one applied (boot found no cache, or a
// lookup failed), queue a lookup on the worker, at most every 10 minutes.
// Needs a synced clock. Never waits. Call from the main loop.
void maintainTimezone();

// Apply a zone name. UTC and GMT are applied at once; any other name is
// queued as a lookup on the worker (which logs a failure and keeps the old
// zone). Returns false only for a bad name or a full work queue.
bool updateTimezone(const String &newTimezone);

// The worker's half: look the zone up on the internet (blocks for seconds,
// never call from loop or async_tcp) and hand back its Olson name and POSIX
// rule, then apply them. Apply takes only the zone lock.
bool timezoneLookup(const String &zone, String &olson, String &posix);
bool timezoneApply(const String &olson, const String &posix);

// Additional functions for memo placeholder expansion
String getMemoDate();          // Format: "24Aug25"
String getMemoTime();          // Format: "12:30"
String getMemoWeekday();       // Format: "Sunday"
String getDeviceUptime();      // Format: "2h13m"

#endif // TIME_UTILS_H
