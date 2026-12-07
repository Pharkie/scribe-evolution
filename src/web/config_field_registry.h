#pragma once

#include <ArduinoJson.h>
#include "config/config.h"
#include "core/config_loader.h"

/**
 * @file config_field_registry.h
 * @brief Data-driven configuration field definitions and validation
 * 
 * This system provides a single source of truth for all configuration fields,
 * their validation rules, and automatic mapping to RuntimeConfig struct fields.
 * 
 * Adding a new config field requires only one entry in CONFIG_FIELDS array.
 */

enum class ValidationType {
    STRING,              // Any string value (including empty)
    NON_EMPTY_STRING,    // String that cannot be empty
    IANA_TIMEZONE,       // Valid IANA timezone string
    GPIO,                // GPIO pin number (validates safety)
    RANGE_INT,           // Integer within min/max range
    RANGE_FLOAT,         // Float within min/max range
    BOOLEAN,             // Boolean true/false
    ENUM_STRING,         // String that must match one of provided options
    GPIO_OR_DISABLED,    // GPIO pin number, or -1 for "not connected"
    HOSTNAME,            // Empty, or a host name / IP: letters, digits, '.', '-'
    PRINTER_NAME,        // Device owner: letters, digits, '-' (used in mDNS name and MQTT topic)
    MODEL_NAME,          // AI model id: letters, digits, '.', '_', '-' (goes into a URL path)
    MQTT_TOPIC,          // Empty, or a publish topic accepted by validateMQTTTopic
    API_KEY              // Empty, or printable ASCII with no spaces (goes into a header or URL)
};

struct ConfigFieldDef {
    const char* jsonPath;           // JSON path like "device.owner" or "buttons.button1.gpio"
    ValidationType validator;       // Validation type to apply
    size_t configFieldOffset;      // Offset in RuntimeConfig struct (use offsetof macro)
    int minValue;                  // For RANGE_INT/RANGE_FLOAT
    int maxValue;                  // For RANGE_INT/RANGE_FLOAT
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

// Valid AI providers for ENUM_STRING validation
extern const char* const VALID_AI_PROVIDERS[];
extern const int VALID_AI_PROVIDERS_COUNT;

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
 * @brief Recursively process nested JSON objects, building dot-notation paths
 * @param pathPrefix Current path prefix (e.g., "device")
 * @param jsonObj JSON object to process
 * @param config Runtime configuration to update
 * @param errorMsg Output parameter for validation error message
 * @return true if all fields were successfully processed
 */
bool processJsonObject(const String& pathPrefix, JsonObject jsonObj, RuntimeConfig& config, String& errorMsg);