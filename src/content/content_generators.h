// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef CONTENT_GENERATORS_H
#define CONTENT_GENERATORS_H

#include <Arduino.h>

/**
 * @brief Content generation functions for entertainment endpoints
 *
 * This module handles the generation of content for riddles, jokes, quotes,
 * and quiz questions. Content is sourced from local files and external APIs.
 * Functions return raw content without headers - headers are added at print time.
 */

/**
 * @brief Generate riddle content from local NDJSON file
 * @return String containing raw riddle with answer (no header)
 */
String generateRiddleContent();

/**
 * @brief Read the character test sheet from LittleFS (/resources/character-test.txt)
 * @return Sheet text, or empty string on failure
 */
String generateCharacterTestContent();

/**
 * @brief Generate joke content from external API with fallback
 * @return String containing raw joke (no header)
 */
String generateJokeContent();

/**
 * @brief Generate quote content from external API with fallback
 * @return String containing raw quote with attribution (no header)
 */
String generateQuoteContent();

/**
 * @brief Generate quiz content from external API with fallback
 * @return String containing raw multiple choice question with answer (no header)
 */
String generateQuizContent();

/**
 * @brief Generate AI content from Unbidden Ink API
 * @return String containing raw Unbidden Ink content (no header)
 */
String generateUnbiddenInkContent(const String &customPrompt = "");

/**
 * @brief Generate poke content (empty content, just for notification)
 * @return Empty string (poke has no content, just the action header)
 */
String generatePokeContent();

/**
 * @brief Generate news content from BBC RSS feed
 * @return String containing raw news headlines with dates (no header)
 */
String generateNewsContent();

/**
 * @brief Generate AP (Access Point) connection details for startup printing
 * @return String containing formatted AP connection instructions (no header)
 */
String generateAPDetailsContent();

#endif // CONTENT_GENERATORS_H
