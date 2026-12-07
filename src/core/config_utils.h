// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef CONFIG_UTILS_H
#define CONFIG_UTILS_H

#include <config/config.h>
#include "config_loader.h"
#include <string.h>
#include <stdio.h>
#include <ctype.h>
#include <Arduino.h>
#include <web/validation.h>
#include "name_buf.h"
#include "network.h"

inline String buildMqttTopic(const char *key)
{
    // Returned by value: no fixed buffer, so a long name cannot be cut short
    return MqttTopics::buildPrintTopic(key);
}

// Unified string validation helper
inline bool isValidString(const char *str, int maxLen, const char *fieldName, String &error)
{
    if (!str || strlen(str) == 0)
    {
        error = String(fieldName) + " cannot be empty";
        return false;
    }
    if (strlen(str) > maxLen)
    {
        error = String(fieldName) + " too long (max " + String(maxLen) + " chars)";
        return false;
    }
    return true;
}

// Function declarations - defined first so they can be used by validation
// By value: the caller may keep the name past a save, after which the settings
// slot it came from can be reused
inline NameBuf getDeviceOwnerKey()
{
    // Check if config system is initialized first to avoid accessing uninitialized strings
    // Use the config loader's initialization status
    extern bool g_configLoaded; // Reference to the global from config_loader.cpp

    NameBuf owner;
    if (!g_configLoaded)
    {
        // If config not loaded yet, return default to avoid string access issues
        strlcpy(owner.text, defaultDeviceOwner, sizeof(owner.text));
        return owner;
    }

    const RuntimeConfig &config = getRuntimeConfig();
    strlcpy(owner.text, config.deviceOwner.isEmpty() ? defaultDeviceOwner : config.deviceOwner.c_str(), sizeof(owner.text));
    return owner;
}

// Main configuration validation function (includes GPIO validation)
void validateConfig();

// GPIO usage summary function
void logGPIOUsageSummary();

// Simple validation functions
inline ValidationResult validateDeviceConfig()
{
    String error;
    const RuntimeConfig &config = getRuntimeConfig();

    // For validation purposes, we need to check if required config exists
    // Since this is called during validation, use defaults if runtime not loaded yet
    NameBuf deviceOwnerName = getDeviceOwnerKey();
    const char *deviceOwner = deviceOwnerName.c_str();

    // Validate deviceOwner
    if (!isValidString(deviceOwner, cfgMaxOwnerLength, "Device owner", error))
    {
        return ValidationResult(false, error.c_str());
    }

    return ValidationResult(true);
}

inline NameBuf getLocalPrinterName()
{
    // Check if we have a registered mDNS hostname (handles conflict resolution)
    NameBuf registered = getRegisteredMdnsHostname();

    if (!registered.empty())
    {
        // Extract printer name from registered hostname (strip "scribe-" prefix)
        // e.g., "scribe-pharkie2" -> "pharkie2"
        NameBuf name;
        const char *start = strncmp(registered.text, "scribe-", 7) == 0 ? registered.text + 7 : registered.text;
        strlcpy(name.text, start, sizeof(name.text));
        return name;
    }

    // Fallback: Use deviceOwner (AP mode, early boot before mDNS setup)
    return getDeviceOwnerKey();
}

inline String getLocalPrinterTopic()
{
    // Use printer name (which includes mDNS conflict resolution suffix if present)
    // This ensures MQTT topics stay synchronized with mDNS hostnames
    return buildMqttTopic(getLocalPrinterName().c_str());
}

inline NameBuf getMdnsHostname()
{
    // First, check if we have a registered hostname from setupmDNS()
    NameBuf registered = getRegisteredMdnsHostname();

    if (!registered.empty())
    {
        // Return the actual registered hostname (may have conflict suffix like "scribe-pharkie2")
        return registered;
    }

    // Fallback: Build desired hostname from deviceOwner for pre-setup calls
    // This is used by setupmDNS() to determine what name to try first
    NameBuf derived;
    // The owner is at most cfgMaxOwnerLength: say so, or GCC warns of truncation
    snprintf(derived.text, sizeof(derived.text), "scribe-%.*s", cfgMaxOwnerLength, getDeviceOwnerKey().c_str());
    // Convert to lowercase for URL compatibility
    for (int i = 0; derived.text[i]; i++)
    {
        derived.text[i] = tolower(derived.text[i]);
    }
    return derived;
}

#endif
