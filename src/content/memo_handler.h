// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef MEMO_HANDLER_H
#define MEMO_HANDLER_H

#include <Arduino.h>

/**
 * @brief Process memo text with placeholder expansion
 * @param memoText The raw memo text with placeholders
 * @return String with all placeholders expanded, or an invalid String
 * ("!result") if memory ran out: check it, and construct from the result,
 * never assign it (moving an invalid String into a valid one reads nullptr)
 */
String processMemoPlaceholders(const String &memoText);

/**
 * @brief Expand a specific placeholder type
 * @param placeholder The placeholder string to expand (e.g., "[date]", "[pick:a|b|c]")
 * @return Expanded string value, invalid ("!result") if memory ran out
 */
String expandPlaceholder(const String &placeholder);

/**
 * @brief Process pick placeholder (random selection from options)
 * @param options The options string (e.g., "opt1|opt2|opt3")
 * @return Random selected option
 */
String processPickPlaceholder(const String &options);

/**
 * @brief Process dice placeholder (random number)
 * @param sides Number of sides (default 6)
 * @return Random number as string
 */
String processDicePlaceholder(int sides = 6);

/**
 * @brief Process coin placeholder
 * @return "Heads" or "Tails"
 */
String processCoinPlaceholder();

/**
 * @brief Get device IP address for memo placeholders
 * @return IP address as string
 */
String getDeviceIP();

/**
 * @brief Get device mDNS hostname for memo placeholders
 * @return mDNS hostname as string
 */
String getDeviceMDNS();

#endif // MEMO_HANDLER_H