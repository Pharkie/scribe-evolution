/**
 * @file test_nvs_config.cpp
 * @brief Tests for NVS-based configuration system
 */

#include <Arduino.h>
#include <unity.h>
#include <Preferences.h>
#include "../../src/core/config_loader.h"
#include "../../src/config/config.h"

void clearNVSTestData(void) {
    // Clear NVS before tests
    Preferences prefs;
    if (prefs.begin("scribe-app", false)) {
        prefs.clear();
        prefs.end();
    }
}

// Schema versioning removed; initialization simply inits NVS now.
void test_nvs_initialization()
{
    clearNVSTestData();
    TEST_ASSERT_TRUE(initializeNVSConfig());
}

void test_nvs_load_defaults()
{
    // Clear NVS first
    clearNVSTestData();
    
    // Initialize with defaults
    TEST_ASSERT_TRUE(initializeNVSConfig());
    
    // Load configuration and verify defaults are loaded
    TEST_ASSERT_TRUE(loadRuntimeConfig());
    
    const RuntimeConfig &config = getRuntimeConfig();
    TEST_ASSERT_EQUAL_STRING(defaultDeviceOwner, config.deviceOwner.c_str());
    TEST_ASSERT_EQUAL_STRING(defaultTimezone, config.timezone.c_str());
    TEST_ASSERT_EQUAL_STRING(defaultMqttServer, config.mqttServer.c_str());
    TEST_ASSERT_EQUAL_INT(defaultMqttPort, config.mqttPort);
}

void test_nvs_save_and_load()
{
    // Clear NVS first
    clearNVSTestData();
    
    // Initialize with defaults
    TEST_ASSERT_TRUE(initializeNVSConfig());
    
    // Create a modified configuration
    RuntimeConfig testConfig{};
    testConfig.deviceOwner = "TestDevice";
    testConfig.timezone = "America/New_York"; 
    testConfig.wifiSSID = "TestNetwork";
    testConfig.wifiPassword = "TestPassword";
    testConfig.mqttServer = "test.mqtt.server";
    testConfig.mqttPort = 8883;
    testConfig.mqttUsername = "testuser";
    testConfig.mqttPassword = "testpass";
    
    // Set button configurations
    for (int i = 0; i < 4; i++) {
        testConfig.buttonShortActions[i] = "/api/test" + String(i);
        testConfig.buttonLongActions[i] = "/api/test-long" + String(i);
        testConfig.buttonShortMqttTopics[i] = "test/short" + String(i);
        testConfig.buttonLongMqttTopics[i] = "test/long" + String(i);
    }
    
    // Save configuration
    TEST_ASSERT_TRUE(saveNVSConfig(testConfig));
    
    // The read slots from earlier in the suite still have their reuse grace.
    delay(configSlotReuseGraceMs);
    TEST_ASSERT_TRUE(loadRuntimeConfig());
    const RuntimeConfig &loadedConfig = getRuntimeConfig();
    
    TEST_ASSERT_EQUAL_STRING("TestDevice", loadedConfig.deviceOwner.c_str());
    TEST_ASSERT_EQUAL_STRING("America/New_York", loadedConfig.timezone.c_str());
    TEST_ASSERT_EQUAL_STRING("TestNetwork", loadedConfig.wifiSSID.c_str());
    TEST_ASSERT_EQUAL_STRING("TestPassword", loadedConfig.wifiPassword.c_str());
    TEST_ASSERT_EQUAL_STRING("test.mqtt.server", loadedConfig.mqttServer.c_str());
    TEST_ASSERT_EQUAL_INT(8883, loadedConfig.mqttPort);
    TEST_ASSERT_EQUAL_STRING("testuser", loadedConfig.mqttUsername.c_str());
    TEST_ASSERT_EQUAL_STRING("testpass", loadedConfig.mqttPassword.c_str());
    TEST_ASSERT_EQUAL_INT(maxCharacters, loadedConfig.maxCharacters);
}

void test_nvs_validation_fallbacks()
{
    // Clear NVS first
    clearNVSTestData();
    
    // Initialize NVS with some invalid values
    Preferences prefs;
    TEST_ASSERT_TRUE(prefs.begin("scribe-app", false));
    prefs.putInt("prefs_version", 1);
    prefs.putInt("mqtt_port", 99999); // Invalid port
    prefs.end();
    
    // Load configuration - should fall back to defaults for invalid values
    TEST_ASSERT_TRUE(loadRuntimeConfig());
    const RuntimeConfig &config = getRuntimeConfig();
    
    TEST_ASSERT_EQUAL_INT(defaultMqttPort, config.mqttPort); // Should use default
}

void test_nvs_retired_button_actions()
{
    clearNVSTestData();
    Preferences prefs;
    TEST_ASSERT_TRUE(prefs.begin("scribe-app", false));
    prefs.putString("btn1_short_act", "UNBIDDEN_INK");
    prefs.putString("btn1_long_act", " unbidden ink ");
    prefs.putString("btn1_short_mq", "test/short");
    prefs.putString("btn1_short_led", "rainbow");
    prefs.putBool("unbid_enabled", true);
    prefs.putString("chatgpt_token", "retired-test-token");
    prefs.end();

    TEST_ASSERT_TRUE(loadRuntimeConfig());
    ConfigScope scope;
    const RuntimeConfig &config = getRuntimeConfig();
    TEST_ASSERT_TRUE(config.buttonShortActions[0].isEmpty());
    TEST_ASSERT_TRUE(config.buttonLongActions[0].isEmpty());
    TEST_ASSERT_EQUAL_STRING("test/short", config.buttonShortMqttTopics[0].c_str());
    TEST_ASSERT_EQUAL_STRING("rainbow", config.buttonShortLedEffects[0].c_str());

    delay(configSlotReuseGraceMs);
    JsonDocument change;
    change["leds"]["brightness"] = 100;
    String error;
    TEST_ASSERT_EQUAL_INT(200, ConfigManager::instance().applyConfigChanges(change.as<JsonObject>(), error));

    TEST_ASSERT_TRUE(prefs.begin("scribe-app", true));
    TEST_ASSERT_TRUE(prefs.getBool("unbid_enabled"));
    TEST_ASSERT_EQUAL_STRING("retired-test-token", prefs.getString("chatgpt_token").c_str());
    prefs.end();
}

void run_nvs_config_tests()
{
    ConfigManager::instance().begin();
    RUN_TEST(test_nvs_initialization);
    RUN_TEST(test_nvs_load_defaults);
    delay(configSlotReuseGraceMs);
    RUN_TEST(test_nvs_save_and_load);
    delay(configSlotReuseGraceMs);
    RUN_TEST(test_nvs_validation_fallbacks);
    delay(configSlotReuseGraceMs);
    RUN_TEST(test_nvs_retired_button_actions);
}
