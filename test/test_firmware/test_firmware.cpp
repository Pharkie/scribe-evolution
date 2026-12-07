/**
 * @file test_runner.cpp
 * @brief Unified test runner for the firmware suite (the only setup()/loop()
 *        in this folder: PlatformIO links every .cpp here into one program).
 *
 * Network tests are off in the test envs (TEST_SKIP_NETWORK_TESTS), so the run
 * never connects to WiFi with real credentials.
 */

#include <unity.h>
#include <Arduino.h>
#include <WiFi.h>
#include <ESPAsyncWebServer.h>
#include <LittleFS.h>

// Include core modules for global test setup
#include "../../src/config/config.h"
#include "../../src/core/config_utils.h"
#include "../../src/core/network.h"
#include "../../src/web/web_server.h"
#include "../../src/core/logging.h"

// Include all test headers - external function declarations
extern void run_character_mapping_tests();
extern void run_config_validation_tests();
extern void run_web_validation_tests();
extern void run_time_utils_tests();
extern void run_endpoint_integration_tests();
extern void run_nvs_config_tests();
extern void run_memo_handler_tests();
extern void run_button_gpio_safety_tests();

// Test stubs for variables normally defined in main.cpp
String deviceBootTime = "2025-08-17T12:00:00Z"; // Test stub

// Web server instance for all tests (must match Async type used by app)
AsyncWebServer server(webServerPort);

// Global test state
bool globalTestEnvironmentInitialized = false;

/**
 * @brief Initialize global test environment once for all test suites
 */
void initializeGlobalTestEnvironment()
{
    if (globalTestEnvironmentInitialized)
    {
        return;
    }

    Serial.println("=== Initializing Global Test Environment ===");

    // Initialize configuration
    validateConfig();
    initializePrinterConfig();

#ifndef TEST_SKIP_NETWORK_TESTS
    // Connect to WiFi
    connectToWiFi();

    // Initialize logging
    setupLogging();
    LOG_NOTICE("TEST", "Global test environment WiFi connected");
#else
    // Initialize logging without network emphasis
    setupLogging();
    LOG_NOTICE("TEST", "Global test environment (no network)");
#endif

    // Initialize LittleFS (explicit partition label matches the partition tables)
    if (!LittleFS.begin(true, "/littlefs", 10, "littlefs"))
    {
        LOG_ERROR("TEST", "LittleFS Mount Failed");
        Serial.println("Warning: LittleFS mount failed - content tests may fail");
    }
    else
    {
        LOG_VERBOSE("TEST", "LittleFS mounted successfully for all tests");
    }

    // Setup web server routes (skip for no-network mode)
#ifndef TEST_SKIP_NETWORK_TESTS
    setupWebServerRoutes(maxCharacters);
    server.begin();
    LOG_NOTICE("TEST", "Web server initialized for all tests");
#endif

    globalTestEnvironmentInitialized = true;
    Serial.println("=== Global Test Environment Ready ===");
    delay(1000); // Give system time to stabilize
}


void setup()
{
    delay(2000); // Wait for serial monitor

    UNITY_BEGIN();

    // Initialize WiFi, LittleFS, and WebServer ONCE for all tests
    initializeGlobalTestEnvironment();

    // Run all test suites - all now have access to WiFi/LittleFS/WebServer
    Serial.println("=== Running Character Mapping Tests ===");
    run_character_mapping_tests();

    Serial.println("=== Running Config Validation Tests ===");
    run_config_validation_tests();

    Serial.println("=== Running Web Validation Tests ===");
    run_web_validation_tests();

    Serial.println("=== Running Time Utils Tests ===");
    run_time_utils_tests();

    Serial.println("=== Running NVS Config Tests ===");
    run_nvs_config_tests();

    Serial.println("=== Running Memo Handler Tests ===");
    run_memo_handler_tests();

    Serial.println("=== Running Button GPIO Safety Tests ===");
    run_button_gpio_safety_tests();

#ifndef TEST_SKIP_NETWORK_TESTS
    Serial.println("=== Running Endpoint Integration Tests ===");
    run_endpoint_integration_tests();
#else
    Serial.println("=== Skipping Network-Dependent Endpoint Tests (TEST_SKIP_NETWORK_TESTS) ===");
#endif

    UNITY_END();
}

void loop()
{
    // Unity handles everything in setup()
}
