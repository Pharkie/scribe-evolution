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
#include <firmware_version.h>
#include "core/config_loader.h"
#include "core/config_utils.h"
#include "core/shared_types.h"
#include "web/web_server.h"
#include "core/network.h"
#include "core/system_health.h"
#include "hardware/printer.h"
#include "core/mqtt_handler.h"
#include "core/printer_discovery.h"
#include "utils/time_utils.h"
#include "core/logging.h"
#include "core/LogManager.h"
#include "core/print_queue.h"
#include "core/worker.h"
#include "hardware/hardware_buttons.h"
#include "content/content_generators.h"
#include "utils/api_client.h"
#include "leds/LedEffects.h"
#include "leds/LedOutput.h"
#include "leds/StatusLed.h"

AsyncWebServer server(webServerPort);

// ISO time of this boot, read by time_utils for the diagnostics page
String deviceBootTime = "";

static unsigned heapFreeK() { return ESP.getFreeHeap() / 1024; }
static unsigned heapLargestK() { return heap_caps_get_largest_free_block(MALLOC_CAP_8BIT) / 1024; }

// The startup slip (STA) or the setup slip with the AP details (setup mode),
// queued at the end of setup(); the printer task prints it once the printer
// has settled
static void enqueueStartupSlip()
{
  String slip;
  if (isAPMode())
  {
    slip = generateAPDetailsContent();
    if (slip.length() == 0)
    {
      LOG_ERROR("BOOT", "Setup slip has no content, not printed");
      return;
    }
  }
  else
  {
    NameBuf mdnsName = getMdnsHostname();
    const char *mdnsHostname = mdnsName.c_str();
    String serverInfo = "Web interface: ";
    if (mdnsHostname != nullptr && mdnsHostname[0] != '\0')
    {
      serverInfo += String(mdnsHostname) + ".local or ";
    }
    serverInfo += WiFi.localIP().toString();
    slip = "SCRIBE READY\n\n" + serverInfo;
  }

  if (!enqueuePrint(slip, PrintSource::STARTUP))
  {
    LOG_ERROR("BOOT", "Startup slip not queued");
  }
}

void setup()
{
  // 1. Rails and inputs, before anything can take long. Both eFuse enables and
  // the two LED data lines (behind buffers whose inputs would float) are
  // driven LOW at once: this ends the period in which a pad held HIGH across
  // a reset keeps a rail on. Pins come from the board header only.
  const int lowAtBoot[] = {BOARD_EFUSE_PRINTER_PIN, BOARD_EFUSE_LED_PIN, BOARD_LED_STRIP_PIN, BOARD_STATUS_LED_PIN};
  for (int pin : lowAtBoot)
  {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
  // DTR (GPIO 15) probe before the printer's rail comes on; logged below
  printerManager.probeDtrBeforePower();
  // Reset reason and the crash-loop record (logs nothing yet); safe mode is known from here
  systemHealthBegin();

  // Bluetooth is never used: give its memory back to the heap
  esp_bt_controller_mem_release(ESP_BT_MODE_BTDM);

  unsigned long bootStartTime = millis();

  // 2. Every lock and queue that a log line or a later step can touch. A log
  // line takes no lock (LogManager has its own queue, made in begin()); the
  // others are made by their owners' begin() calls, each before its first
  // use (see the report). The print queue is the one that needs to exist
  // before anything can enqueue, so it is made here.
  bool printQueueCreated = printQueueBegin();
  bool timeLockCreated = timeUtilsBegin(); // before anything reads the time

  // One settings snapshot for the whole of setup(); a save during boot moves
  // it to the new settings (ConfigManager::update). loop() opens its own.
  ConfigScope bootScope;

  // 3. USB CDC: wait up to serialTimeoutMs for a host so the first lines are seen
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
                             getResetReasonName(), heapFreeK(), heapLargestK());
  systemHealthReport();
  if (!printQueueCreated)
  {
    LOG_ERROR("BOOT", "Print queue not created: nothing can print");
  }
  if (!timeLockCreated)
  {
    LOG_ERROR("BOOT", "Time zone lock not created: times show in UTC");
  }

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

  // Initialize status LED
  initializeStatusLED();

  // Show purple blink during boot sequence
  StatusLed::setBlink(CRGB::Purple, 500, "Booting");

  // The time zone is a rule built into the firmware: it needs no network
  applyConfiguredTimezone();

  // Connect to WiFi (uses config loaded from NVS above)
  currentWiFiMode = connectToWiFi();

  esp_task_wdt_init(watchdogTimeoutSeconds, true);
  esp_task_wdt_add(NULL);

  // Set the clock before APIClient and MQTT start (NTP needs the internet)
  // (skipped in safe mode: it waits on the network)
  if (currentWiFiMode == WIFI_MODE_STA_CONNECTED && !isSafeMode())
  {
    setupTime();
  }

  APIClient::instance().begin();
  MQTTManager::instance().begin(); // Makes the lock only; the client is not started in safe mode

  deviceBootTime = getISOTimestamp();

  logGPIOUsageSummary();

  if (!initializeConfigSystem())
  {
    LOG_ERROR("BOOT", "Configuration system initialization failed");
  }

  // Initialize printer hardware (eFuse + UART only, no commands sent yet).
  // In safe mode the eFuse stays LOW: the printer task switches it on for the
  // first print job, then waits the settle time.
  if (isSafeMode())
  {
    LOG_WARNING("BOOT", "Safe mode: printer stays off until the first print job");
  }
  else if (printerLeftOff())
  {
    // systemHealthReport() logged why: the last boot restarted at switch-on
    LOG_NOTICE("BOOT", "Printer stays off: left off after a restart at switch-on");
  }
  else
  {
    printerManager.initialize();
  }

  // The printer task prints every job; before each job it waits until
  // printerSettleMs after the eFuse came on, and it configures the printer per job
  startPrinterTask();

  if (!isSafeMode())
  {
    setupmDNS();
  }

  // Start MQTT client (if enabled and not in AP mode; never in safe mode)
  if (!isSafeMode() && !isAPMode() && isMQTTEnabled())
  {
    startMQTTClient(true); // true = immediate connection on boot (WiFi is already stable)
  }

  // The worker generates content and runs every APIClient call; web content
  // jobs and online buttons queue to it. Started in safe mode
  // too, so web content still works.
  if (!workerBegin())
  {
    LOG_ERROR("BOOT", "Worker not started: no online content");
  }

  setupWebServerRoutes(maxCharacters);
  server.begin();

  // Initialize hardware buttons (GPIOs, mutex, state array)
  initializeHardwareButtons();

  if (!isSafeMode() && !ledEffects().begin())
  {
    LOG_ERROR("BOOT", "LED effects initialization failed");
  }

  // Boot complete - show brief white flash before transitioning to WiFi status
  StatusLed::setSolid(CRGB::White, "Boot complete");
  delay(200);
  // Now updateStatusLED() in loop() will take over with WiFi status

  // No startup slip in safe mode: the printer is off until something asks for a print
  if (!isSafeMode() && !printerLeftOff())
  {
    enqueueStartupSlip();
  }

  // One line an agent can grep for: "BOOT: ready"
  float bootSeconds = (millis() - bootStartTime) / 1000.0f;
  if (currentWiFiMode == WIFI_MODE_STA_CONNECTED)
  {
    NameBuf mdnsName = getMdnsHostname();
    const char *mdnsHostname = mdnsName.c_str();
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
// the boot LED effect begins
void postSetup()
{
  // Trigger boot LED chase effect (1 cycle); the strip is not started in safe mode
  if (!isSafeMode())
  {
    ledEffects().startEffectCycles("chase_single", 1);
  }
}

#ifndef RELEASE_BUILD
// USB bench demo. The ordinary boot animation and saved settings stay intact.
// One line starts a single pass. Wait for each finite effect to finish.
static void pollRegionDemo()
{
  static constexpr char command[] = "LEDDEMO";
  static size_t matched = 0;
  using LedRegions::Region;
  struct Step { Region region; const char *label; uint32_t colour; };
  static constexpr Step steps[] = {
    {Region::Button1, "A hot pink", LedRegions::palette[0]}, {Region::Button2, "B turquoise", LedRegions::palette[1]},
    {Region::Button3, "C violet", LedRegions::palette[2]}, {Region::Button4, "D peach", LedRegions::palette[3]},
    {Region::Stem, "stem cyan", 0x00ffff}, {Region::Head, "head purple", 0xb000ff}
  };
  constexpr size_t total = sizeof(steps) / sizeof(steps[0]);
  static size_t next = total;
  static bool running = false;
  for (int budget = 32; budget && Serial.available(); --budget)
  {
    int c = Serial.read();
    if (c == '\n')
    {
      if (matched == sizeof(command)-1)
      {
        next = 0;
        running = true;
      }
      matched = 0;
    }
    else if (c != '\r')
    {
      if (matched < sizeof(command)-1 && c == command[matched]) ++matched;
      else matched = sizeof(command);
    }
  }
  if (!running || (next && ledEffects().isEffectRunning())) return;
  if (next == total)
  {
    running = false;
    LOG_NOTICE("LEDS", "LEDDEMO complete");
    return;
  }
  const auto &step = steps[next];
  LedRegions::Map map;
  const auto &cfg = getRuntimeConfig();
  if (!map.parse(cfg.ledMap.c_str(),cfg.ledCount) || cfg.ledCount != ledEffects().activeCount())
  {
    LOG_WARNING("LEDS", "LEDDEMO could not start until restart");
    running = false;
    return;
  }
  const auto span = map.get(step.region);
  if (!ledEffects().startEffectCycles(next < 4 ? "pulse" : "chase_single", 1,
                                     CRGB(step.colour), CRGB::Black, CRGB::Black, step.region))
  {
    LOG_WARNING("LEDS", "LEDDEMO could not start %s", step.label);
    running = false;
    return;
  }
  LOG_NOTICE("LEDS", "LEDDEMO %s pixels %d to %d", step.label, span.first, span.first+span.count-1);
  ++next;
}
#endif


static LedFeedback::State stripState()
{
  using LedFeedback::State;
  const auto activity = printActivity();
  const auto paper = printerManager.paperState();
  if (printerLeftOff() || paper == PaperState::ERROR || activity == PrintActivity::Failed)
    return State::Fault;
  if (paper == PaperState::OUT) return State::Paper;
  return activity == PrintActivity::Idle ? State::Idle : State::Printing;
}

void loop()
{
  // One settings snapshot for this whole pass
  ConfigScope configScope;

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

  // Check hardware buttons. In setup mode and offline only the actions that
  // need no internet (memos, riddle, poke, character test) run
  checkHardwareButtons();

  // Update LED effects
  if (!isSafeMode()) ledOutputTick(stripState());
  ledEffects().update();
#ifndef RELEASE_BUILD
  if (!isSafeMode()) pollRegionDemo();
#endif

  // Handle MQTT connection and messages (only in STA mode when MQTT enabled)
  if (!isSafeMode() && currentWiFiMode == WIFI_MODE_STA_CONNECTED && isMQTTEnabled())
  {
    handleMQTTConnection();
    handlePrinterDiscovery();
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

  // Use shorter delay when LED effects active to allow 60 Hz updates
  // When LEDs OFF: 20 Hz loop (power efficient)
  // When LEDs ON: 100 Hz loop, LED update self-throttles to 60 Hz
  int loopDelay = ledEffects().isEffectRunning() ? 10 : smallDelayMs;
  delay(loopDelay);
}
