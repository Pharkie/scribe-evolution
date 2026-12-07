// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include <WiFi.h>
#include <ESPAsyncWebServer.h>
#include <ESPmDNS.h>
#include <esp_task_wdt.h>
#include <esp_log.h>
#include <esp_bt.h>
#include <ezTime.h>
#include <LittleFS.h>
#include "config/config.h"
#include "core/config_loader.h"
#include "core/config_utils.h"
#include "core/shared_types.h"
#include "web/web_server.h"
#include "core/network.h"
#include "hardware/printer.h"
#include "core/mqtt_handler.h"
#include "core/printer_discovery.h"
#include "utils/time_utils.h"
#include "core/logging.h"
#include "core/LogManager.h"
#include "hardware/hardware_buttons.h"
#include "content/content_generators.h"
#include "utils/api_client.h"
#include "content/unbidden_ink.h"
#if ENABLE_LEDS
#include "leds/LedEffects.h"
#if defined(BOARD_ESP32S3_CUSTOM_PCB)
#include "leds/StatusLed.h"
#endif
#endif

AsyncWebServer server(webServerPort);

// ISO time of this boot, read by time_utils for the diagnostics page
String deviceBootTime = "";

static const char *resetReasonName(esp_reset_reason_t reason)
{
  switch (reason)
  {
  case ESP_RST_POWERON:
    return "power-on";
  case ESP_RST_EXT:
    return "external pin";
  case ESP_RST_SW:
    return "software restart";
  case ESP_RST_PANIC:
    return "panic";
  case ESP_RST_INT_WDT:
    return "interrupt watchdog";
  case ESP_RST_TASK_WDT:
    return "task watchdog";
  case ESP_RST_WDT:
    return "other watchdog";
  case ESP_RST_DEEPSLEEP:
    return "deep sleep";
  case ESP_RST_BROWNOUT:
    return "brownout";
  case ESP_RST_SDIO:
    return "SDIO";
  default:
    return "unknown";
  }
}

static unsigned heapFreeK() { return ESP.getFreeHeap() / 1024; }
static unsigned heapLargestK() { return heap_caps_get_largest_free_block(MALLOC_CAP_8BIT) / 1024; }

void setup()
{
  // Bluetooth is never used: give its memory back to the heap
  esp_bt_controller_mem_release(ESP_BT_MODE_BTDM);

  unsigned long bootStartTime = millis();

  // USB CDC: wait up to serialTimeoutMs for a host so the first lines are seen
  Serial.begin(115200);
  while (!Serial && (millis() - bootStartTime < serialTimeoutMs))
  {
    delay(smallDelayMs);
  }
  LogManager::instance().begin();

  // The boot and ready lines print in every build, release included: they
  // are what anyone reading the port looks for first
  LogManager::instance().log('I', "BOOT", "Scribe Evolution %s built %s %s for %s, reset: %s, heap %uK free, %uK largest",
                             FIRMWARE_VERSION, BUILD_DATE, BUILD_TIME, BOARD_NAME,
                             resetReasonName(esp_reset_reason()), heapFreeK(), heapLargestK());

  // CORE_DEBUG_LEVEL is set in platformio.ini (varies by build type)
  esp_log_level_set("WebServer", static_cast<esp_log_level_t>(CORE_DEBUG_LEVEL));
#ifdef RELEASE_BUILD
  // Suppress VFS errors in production (AsyncWebServer checks for uncompressed files before serving .gz)
  esp_log_level_set("vfs", ESP_LOG_NONE);
#endif

  // The partition is named "littlefs" (its subtype is spiffs, as on every ESP32)
  if (!LittleFS.begin(false, "/littlefs", 10, "littlefs"))
  {
    // Normal on first boot or after an erase. The device still works without
    // a filesystem, through the API only.
    LOG_WARNING("BOOT", "LittleFS mount failed, formatting");
    if (!LittleFS.format())
    {
      LOG_ERROR("BOOT", "LittleFS format failed, no web pages (try pio run -t erase)");
    }
    else if (!LittleFS.begin(false, "/littlefs", 10, "littlefs"))
    {
      LOG_ERROR("BOOT", "LittleFS mount failed after format, no web pages");
    }
    else
    {
      LOG_WARNING("BOOT", "LittleFS formatted and empty: no web pages until uploadfs");
    }
  }

  // Initialize ConfigManager first (required for loading NVS config)
  ConfigManager::instance().begin();

  // Validate configuration (loads from NVS - requires ConfigManager to be initialized)
  validateConfig();

  // Initialize printer configuration lookup functions
  initializePrinterConfig();

  // Initialize status LED
  initializeStatusLED();

#if defined(BOARD_ESP32S3_CUSTOM_PCB) && ENABLE_LEDS
  // Show purple blink during boot sequence
  StatusLed::setBlink(CRGB::Purple, 500, "Booting");
#endif

  // Connect to WiFi (uses config loaded from NVS above)
  currentWiFiMode = connectToWiFi();

  // Initialize mutex for currentMessage (protects against multi-core race conditions)
  currentMessageMutex = xSemaphoreCreateMutex();
  if (currentMessageMutex == nullptr)
  {
    LOG_ERROR("BOOT", "Failed to create currentMessage mutex");
  }

  esp_task_wdt_init(watchdogTimeoutSeconds, true);
  esp_task_wdt_add(NULL);

  // Set the clock before APIClient and MQTT start (NTP needs the internet)
  if (currentWiFiMode == WIFI_MODE_STA_CONNECTED)
  {
    setupTime();
  }

  APIClient::instance().begin();
  MQTTManager::instance().begin();

  deviceBootTime = getISOTimestamp();

  logGPIOUsageSummary();

  if (!initializeConfigSystem())
  {
    LOG_ERROR("BOOT", "Configuration system initialization failed");
  }

  // Initialize printer hardware (eFuse + UART only, no commands sent yet)
  printerManager.initialize();

  setupmDNS();

  // Start MQTT client (if enabled and not in AP mode)
  if (!isAPMode() && isMQTTEnabled())
  {
    startMQTTClient(true); // true = immediate connection on boot (WiFi is already stable)
  }

  setupWebServerRoutes(maxCharacters);
  server.begin();

  // Initialize Unbidden Ink (AI-generated content scheduler)
  initializeUnbiddenInk();

  // Initialize hardware buttons (GPIOs, mutex, state array)
  initializeHardwareButtons();

  // Configure printer (send reset, heating params, rotation)
  // Called here after other boot tasks to give printer time to wake up
  printerManager.configurePrinter();

#if ENABLE_LEDS
  if (!ledEffects().begin())
  {
    LOG_ERROR("BOOT", "LED effects initialization failed");
  }
#endif

  // Boot complete - show brief white flash before transitioning to WiFi status
#if defined(BOARD_ESP32S3_CUSTOM_PCB) && ENABLE_LEDS
  StatusLed::setSolid(CRGB::White, "Boot complete");
  delay(200);
  // Now updateStatusLED() in loop() will take over with WiFi status
#endif

  // One line an agent can grep for: "BOOT: ready"
  float bootSeconds = (millis() - bootStartTime) / 1000.0f;
  if (currentWiFiMode == WIFI_MODE_STA_CONNECTED)
  {
    const char *mdnsHostname = getMdnsHostname();
    String ip = WiFi.localIP().toString();
    if (mdnsHostname != nullptr && mdnsHostname[0] != '\0')
    {
      LogManager::instance().log('I', "BOOT", "ready in %.1f s: http://%s.local (%s), heap %uK free, %uK largest",
                                 bootSeconds, mdnsHostname, ip.c_str(), heapFreeK(), heapLargestK());
    }
    else
    {
      // setupmDNS() has already logged why
      LogManager::instance().log('I', "BOOT", "ready in %.1f s: http://%s (no mDNS), heap %uK free, %uK largest",
                                 bootSeconds, ip.c_str(), heapFreeK(), heapLargestK());
    }
  }
  else
  {
    LogManager::instance().log('I', "BOOT", "ready in %.1f s in setup mode: http://%s, heap %uK free, %uK largest",
                               bootSeconds, WiFi.softAPIP().toString().c_str(), heapFreeK(), heapLargestK());
  }
}

// Runs once, on the first loop() pass, so that setup() has finished before
// the boot LED effect and the startup slip begin
void postSetup()
{
#if ENABLE_LEDS
  // Trigger boot LED chase effect (1 cycle)
  ledEffects().startEffectCycles("chase_single", 1);
#endif

  // Print startup message
  printerManager.printStartupMessage();
}

void loop()
{
  // Run post-setup tasks once on first loop iteration
  static bool firstRun = true;
  if (firstRun)
  {
    postSetup();
    firstRun = false;
  }

  // Feed the watchdog
  esp_task_wdt_reset();

  // Process ezTime events (for timezone updates)
  events();

  // Check WiFi connection and reconnect if needed
  handleWiFiReconnection();

  // Handle DNS server for captive portal in AP mode
  handleDNSServer();

  // Check hardware buttons (disabled in AP mode)
  if (!isAPMode())
  {
    checkHardwareButtons();
  }

#if ENABLE_LEDS
  // Update LED effects
  ledEffects().update();
#endif

  // Handle MQTT connection and messages (only in STA mode when MQTT enabled)
  if (currentWiFiMode == WIFI_MODE_STA_CONNECTED && isMQTTEnabled())
  {
    handleMQTTConnection();
    handlePrinterDiscovery();
  }

  // Check if we have a new message to print (protected by mutex for multi-core safety)
  bool shouldPrint = false;
  if (xSemaphoreTake(currentMessageMutex, pdMS_TO_TICKS(10)) == pdTRUE)
  {
    shouldPrint = currentMessage.shouldPrintLocally;
    xSemaphoreGive(currentMessageMutex);
  }

  if (shouldPrint)
  {
    printMessage(); // printMessage() will acquire mutex internally to read currentMessage

    // Clear the flag after printing
    if (xSemaphoreTake(currentMessageMutex, pdMS_TO_TICKS(100)) == pdTRUE)
    {
      currentMessage.shouldPrintLocally = false;
      xSemaphoreGive(currentMessageMutex);
    }
  }

  // Apply the stored time zone once the clock has synced (cheap check, once a minute)
  static unsigned long lastTimezoneCheck = 0;
  if (millis() - lastTimezoneCheck > 60000UL)
  {
    lastTimezoneCheck = millis();
    maintainTimezone();
  }

  // Heap trend for anyone watching the port: min free is the low-water mark
  // since boot, largest block shows fragmentation
  static unsigned long lastMemCheck = 0;
  if (millis() - lastMemCheck > memCheckIntervalMs)
  {
    lastMemCheck = millis();
    LOG_NOTICE("HEAP", "free %uK, min %uK, largest %uK",
               heapFreeK(), (unsigned)(ESP.getMinFreeHeap() / 1024), heapLargestK());
  }

  // Check Unbidden Ink schedule (only if WiFi connected for API calls)
  if (WiFi.status() == WL_CONNECTED)
  {
    checkUnbiddenInk();
  }

#if ENABLE_LEDS
  // Use shorter delay when LED effects active to allow 60 Hz updates
  // When LEDs OFF: 20 Hz loop (power efficient)
  // When LEDs ON: 100 Hz loop, LED update self-throttles to 60 Hz
  int loopDelay = ledEffects().isEffectRunning() ? 10 : smallDelayMs;
  delay(loopDelay);
#else
  delay(smallDelayMs); // Small delay to prevent excessive CPU usage
#endif
}
