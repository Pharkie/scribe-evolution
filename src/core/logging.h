// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// Serial logging. One line per call, in ESP-IDF's own shape:
//
//   E (12345) MQTT: connect failed, error 5
//
// The level letter, milliseconds since boot, the tag, the message. No wall
// clock and no config are read, so a LOG_* call takes no application lock.
// The format is checked like printf's. No "\n" in the message, no secrets.
//
// APP_LOG_LEVEL comes from platformio.ini: dev builds log NOTICE and above,
// release builds WARNING and above. Calls above the level compile to nothing.

#ifndef LOGGING_H
#define LOGGING_H

#include <config/config.h>
#include "LogManager.h"

#define LOG_LEVEL_ERROR 1
#define LOG_LEVEL_WARNING 2
#define LOG_LEVEL_NOTICE 3
#define LOG_LEVEL_VERBOSE 4

#ifndef APP_LOG_LEVEL
#error "APP_LOG_LEVEL must be defined in platformio.ini build flags (e.g., -DAPP_LOG_LEVEL=LOG_LEVEL_NOTICE)"
#endif

String getLogLevelString(int level);

#define LOG_ERROR(tag, fmt, ...)                                         \
    do                                                                   \
    {                                                                    \
        if (LOG_LEVEL_ERROR <= APP_LOG_LEVEL)                            \
            LogManager::instance().log('E', tag, fmt, ##__VA_ARGS__);    \
    } while (0)

#define LOG_WARNING(tag, fmt, ...)                                       \
    do                                                                   \
    {                                                                    \
        if (LOG_LEVEL_WARNING <= APP_LOG_LEVEL)                          \
            LogManager::instance().log('W', tag, fmt, ##__VA_ARGS__);    \
    } while (0)

#define LOG_NOTICE(tag, fmt, ...)                                        \
    do                                                                   \
    {                                                                    \
        if (LOG_LEVEL_NOTICE <= APP_LOG_LEVEL)                           \
            LogManager::instance().log('I', tag, fmt, ##__VA_ARGS__);    \
    } while (0)

// No build has ever printed VERBOSE. It does nothing and goes once its last
// calls are deleted; the arguments are still evaluated in a dead branch so
// that variables used only here stay "used".
inline void logVerboseDiscard(const char *, ...) {}
#define LOG_VERBOSE(tag, fmt, ...)                                       \
    do                                                                   \
    {                                                                    \
        if (false)                                                       \
            logVerboseDiscard(tag, fmt, ##__VA_ARGS__);                  \
    } while (0)

#endif // LOGGING_H
