// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once

#include <ArduinoJson.h>
#include <functional>
#include "config/config.h"
#include "core/config_loader.h"

// Every field POST /api/config and /api/setup accept: its JSON path, its
// validation rule and where it lives in RuntimeConfig. A new setting also
// needs an NVS key, a loader line and a GET /api/config line: see
// src/core/CLAUDE.md.

enum class ValidationType {
    STRING,              // Any string value (including empty)
    NON_EMPTY_STRING,    // String that cannot be empty
    IANA_TIMEZONE,       // Valid IANA timezone string
    FIXED_PIN,           // A pin: always refused, every pin is fixed on this board
    RANGE_INT,           // Integer within min/max range
    BOOLEAN,             // Boolean true/false
    ENUM_STRING,         // String that must match one of provided options
    HOSTNAME,            // Empty, or a host name / IP: letters, digits, '.', '-'
    PRINTER_NAME,        // Device owner: letters, digits, '-' (used in mDNS name and MQTT topic)
    MQTT_TOPIC           // Empty, or a publish topic accepted by validateMQTTTopic
};

struct ConfigFieldDef {
    const char* jsonPath;           // JSON path like "device.owner" or "buttons.button1.gpio"
    ValidationType validator;       // Validation type to apply
    size_t configFieldOffset;      // Offset in RuntimeConfig struct (use offsetof macro)
    int minValue;                  // For RANGE_INT
    int maxValue;                  // For RANGE_INT
    const char* const* enumValues; // For ENUM_STRING validation
    int enumCount;                 // Number of enum values
    int maxLength;                 // Max string length for string types (matches the NVS loader limit)
};

// Valid button actions for ENUM_STRING validation
extern const char* const VALID_BUTTON_ACTIONS[];
extern const int VALID_BUTTON_ACTIONS_COUNT;

// Valid LED effects for ENUM_STRING validation  
extern const char* const VALID_LED_EFFECTS[];
extern const int VALID_LED_EFFECTS_COUNT;

// Main configuration field registry - single source of truth
extern const ConfigFieldDef CONFIG_FIELDS[];
extern const int CONFIG_FIELDS_COUNT;

/**
 * @brief Find field definition by JSON path
 * @param jsonPath Path like "device.owner" or "buttons.button1.gpio"
 * @return Pointer to field definition, or nullptr if not found
 */
const ConfigFieldDef* findConfigField(const char* jsonPath);

/**
 * @brief Validate and update a single field in the config
 * @param field Field definition to validate against
 * @param value JSON value to validate and apply
 * @param config Runtime configuration to update
 * @param errorMsg Output parameter for validation error message
 * @return true if validation succeeded and field was updated
 */
bool validateAndUpdateField(const ConfigFieldDef* field, JsonVariant value, RuntimeConfig& config, String& errorMsg);

/**
 * @brief Process a JSON path and value, updating config if valid
 * @param jsonPath Complete path like "device.owner"
 * @param value JSON value to process
 * @param config Runtime configuration to update  
 * @param errorMsg Output parameter for validation error message
 * @return true if field was found, validated, and updated
 */
bool processConfigField(const char* jsonPath, JsonVariant value, RuntimeConfig& config, String& errorMsg);

/**
 * @brief Name every setting in a request, in order: the one place a JSON shape
 * becomes a path, used both to apply a change and to check an access key's
 * @param visit Called with each full path; false stops the walk
 * @param errorMsg Set here for a refused name, or by visit for its own refusal
 * @return true if every name was valid and every visit returned true
 */
bool eachSetting(const String& pathPrefix, JsonObject jsonObj,
                 const std::function<bool(const String& path, JsonVariant value)>& visit, String& errorMsg);

/**
 * @brief Recursively process nested JSON objects, building dot-notation paths
 * @param pathPrefix Current path prefix (e.g., "device")
 * @param jsonObj JSON object to process
 * @param config Runtime configuration to update
 * @param errorMsg Output parameter for validation error message
 * @return true if all fields were successfully processed
 */
bool processJsonObject(const String& pathPrefix, JsonObject jsonObj, RuntimeConfig& config, String& errorMsg);
