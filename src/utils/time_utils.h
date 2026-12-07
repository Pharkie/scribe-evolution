// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef TIME_UTILS_H
#define TIME_UTILS_H

#include <Arduino.h>
#include <ezTime.h>
#include <config/config.h>

// Local timezone object for proper timezone handling
extern Timezone localTZ;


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
// Fall back to UTC (with a warning) while the zone lookup has not succeeded.
int getLocalHour();
int getLocalMinute();

// If NTP synced after boot but the zone lookup never succeeded, try again
// (at most every 10 minutes; the lookup blocks for a few seconds). Call from
// the main loop or a scheduler check.
void maintainTimezone();
bool updateTimezone(const String &newTimezone);

// Additional functions for memo placeholder expansion
String getMemoDate();          // Format: "24Aug25"
String getMemoTime();          // Format: "12:30"
String getMemoWeekday();       // Format: "Sunday"
String getDeviceUptime();      // Format: "2h13m"

#endif // TIME_UTILS_H
