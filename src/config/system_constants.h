// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef SYSTEM_CONSTANTS_H
#define SYSTEM_CONSTANTS_H

#include <Arduino.h> // For String type
#include <cstddef>  // For size_t
#include <esp_log.h>

namespace ScribeTime
{
    constexpr unsigned long Seconds(unsigned long s) { return s * 1000UL; }
    constexpr unsigned long Minutes(unsigned long m) { return m * 60UL * 1000UL; }
    constexpr unsigned long Hours(unsigned long h) { return h * 60UL * 60UL * 1000UL; }
}

static const int serialTimeoutMs = 5000;                          // Serial connection timeout (5s)
static const int smallDelayMs = 50;                               // Small delay for CPU/power management
static const int maxRetries = 3;                                  // Max retries for API calls (runtime-only, not NVS)
static const int baseDelayMs = 1000;                              // Base delay for backoff (1s) (runtime-only, not NVS)

// Web request guard (same-origin access model, no login; see src/web/CLAUDE.md)
static const char *requestGuardHeaderName = "X-Scribe-Request"; // Custom header every /api request must carry
static const char *requestGuardHeaderValue = "1";               // Required value of that header

// MQTT connection and retry settings
// One esp-mqtt client is created per enable and reconnects by itself; it is
// only torn down (stop + destroy) when MQTT is switched off or reconfigured.
static const unsigned long mqttReconnectIntervalMs = ScribeTime::Seconds(5);    // Wait before (re)creating the client after a stop or failed start
static const int mqttAutoReconnectDelayMs = ScribeTime::Seconds(15);           // esp-mqtt's own delay between reconnect attempts
static const int mqttNetworkTimeoutMs = ScribeTime::Seconds(5);                // Bound on a TLS connect/read (< 8s watchdog)
static const int mqttKeepAliveSeconds = 30;                                    // MQTT keepalive
static const unsigned long mqttTestTimeoutMs = ScribeTime::Seconds(5);         // "Test MQTT" waits this long for CONNACK
static const int mqttBufferSize = 1024;                                        // esp-mqtt in/out buffer (larger messages arrive or leave in fragments)
static const int mqttMaxInboundPayloadBytes = 4096;                            // Reassembled inbound message limit (1000 UTF-8 chars as JSON fits)
static const int mqttMaxServerLength = 128;                                    // Broker host name limit (letters, digits, '.', '-')
static const size_t mqttMinFreeBlockForTls = 32 * 1024;                        // Largest free heap block needed before starting a TLS client
static const int mqttMaxInboundPrintsPerMinute = 10;                           // Inbound prints accepted per minute, the rest are dropped
static const uint32_t mqttLoopLockTimeoutMs = 50;                              // loop() skips an MQTT pass rather than wait longer for the lock
static const uint32_t mqttCallerLockTimeoutMs = 100;                           // startClient (setup) gives up on the lock after this

// Unbidden Ink prompt presets (autoprompts) - optimized for thermal printer output
static const char *unbiddenInkPromptCreative =
    "Generate creative content for a thermal printer receipt (max 40 chars/line).\n"
    "Format: Short title, then content.\n"
    "Style: Poetic, whimsical, or narrative.\n"
    "Length: 5-10 lines maximum.\n"
    "Avoid: Emojis, special characters, markdown.";

static const char *unbiddenInkPromptWisdom =
    "Share a philosophical insight or life wisdom for printing.\n"
    "Format: Quote or brief reflection.\n"
    "Style: Thoughtful, contemplative, meaningful.\n"
    "Length: 3-6 lines maximum.\n"
    "Avoid: Clichés, corporate speak, emojis.";

static const char *unbiddenInkPromptHumor =
    "Create funny content for a thermal printer receipt.\n"
    "Format: Joke, pun, or witty observation.\n"
    "Style: Light, clever, unexpected punchline.\n"
    "Length: 3-8 lines maximum.\n"
    "Avoid: Offensive content, emojis, complex formatting.";

static const char *unbiddenInkPromptDoctorWho =
    "Generate Doctor Who-inspired content for printing.\n"
    "Format: Time travel scenario or alien encounter.\n"
    "Style: Whimsical sci-fi, British humor, mysterious.\n"
    "Length: 6-10 lines maximum.\n"
    "Avoid: Episode spoilers, complex timey-wimey explanations.";

// Default prompt (use Creative as default)
static const char *defaultUnbiddenInkPrompt = unbiddenInkPromptCreative;

// Default button ACTION configuration (actions, MQTT topics, LED effects)
// Note: Button GPIO pins are defined in board config files (BOARD_BUTTON_PINS)
// This struct only contains user-configurable behavior, NOT hardware wiring
struct ButtonActionConfig
{
    const char *shortAction; // Direct content action type (JOKE, RIDDLE, etc.) - NOT HTTP endpoints
    const char *shortMqttTopic;
    const char *shortLedEffect;
    const char *longAction; // Direct content action type (JOKE, RIDDLE, etc.) - NOT HTTP endpoints
    const char *longMqttTopic;
    const char *longLedEffect;
};

// IMPORTANT: Hardware buttons call internal functions directly, NOT HTTP endpoints
// Actions are content types (JOKE, RIDDLE, QUOTE, etc.) that map to generateXXXContent() functions
// HTTP endpoints (/api/joke, etc.) are for web interface and MQTT only
//
// Note: Button GPIO pins come from board config (BOARD_BUTTON_PINS), actions can be changed in NVS
// Empty MQTT topic means use local printing (no network calls)
static const ButtonActionConfig defaultButtonActions[] = {
    {"JOKE", "", "chase_single", "CHARACTER_TEST", "", "pulse"}, // Button 0: Joke → Character Test
    {"RIDDLE", "", "chase_single", "", "", "pulse"},             // Button 1: Riddle → (no long action)
    {"QUOTE", "", "chase_single", "", "", "pulse"},              // Button 2: Quote → (no long action)
    {"QUIZ", "", "chase_single", "", "", "pulse"}                // Button 3: Quiz → (no long action)
};

// Unbidden Ink frequency validation limits
constexpr int minUnbiddenInkFrequencyMinutes = 15; // Minimum frequency: 15 minutes
constexpr int maxUnbiddenInkFrequencyMinutes = 480;

// Hardware button settings
static const int numHardwareButtons = sizeof(defaultButtonActions) / sizeof(defaultButtonActions[0]); // Automatically calculated
static const unsigned long buttonDebounceMs = 50;                                         // Debounce time in milliseconds
static const unsigned long buttonLongPressMs = 2000;                                      // Long press threshold in milliseconds
static const bool buttonActiveLow = true;                                                 // true = button pulls to ground, false = button pulls to VCC

// Button rate limiting (separate from debouncing)
static const unsigned long buttonMinInterval = 5000;      // 5 seconds minimum between button presses (increased from 3s)
static const unsigned long buttonMaxPerMinute = 10;       // 10 button presses per minute max (reduced from 20)
static const unsigned long buttonRateLimitWindow = 60000; // 1 minute rate limit window

// Network & Time Configuration
static const char *ntpServers[] = {
    "time.cloudflare.com", // Fastest - Cloudflare's global CDN
    "time.google.com",     // Very fast - Google's infrastructure
    "0.pool.ntp.org",      // Traditional reliable pool
    "1.pool.ntp.org"       // Backup pool server
};
static const int ntpServerCount = sizeof(ntpServers) / sizeof(ntpServers[0]);
static const int ntpSyncTimeoutSeconds = 30;    // Maximum wait time for initial NTP sync
static const int ntpSyncIntervalSeconds = 3600; // Re-sync interval (1 hour)

// External API endpoints
static const char *jokeAPI = "https://icanhazdadjoke.com/";
static const char *quoteAPI = "https://zenquotes.io/api/random";
static const char *triviaAPI = "https://the-trivia-api.com/api/questions?categories=general_knowledge&difficulty=medium&limit=1";
static const char *newsAPI = "https://feeds.bbci.co.uk/news/rss.xml";
static const char *chatgptApiEndpoint = "https://api.openai.com/v1/chat/completions"; // ChatGPT API URL (NEVER exposed to frontend)
static const char *chatgptApiTestEndpoint = "https://api.openai.com/v1/models";       // ChatGPT token test URL (NEVER exposed to frontend)
static const char *anthropicApiEndpoint = "https://api.anthropic.com/v1/messages";    // Anthropic API URL (NEVER exposed to frontend)
static const char *googleApiEndpoint = "https://generativelanguage.googleapis.com/v1beta/models/"; // Google Gemini API URL (NEVER exposed to frontend)

// AI Provider Configuration Defaults
static const char *defaultAiProvider = "openai";    // Default AI provider (openai/anthropic/google)
static const char *defaultAiModel = "gpt-6-luna";    // Default AI model (must be in the provider's list)
static const float defaultAiTemperature = 0.7;      // Default temperature (0.0-2.0)
static const int defaultAiMaxTokens = 150;          // Default max tokens (50-500)

// Application Settings
static const int maxCharacters = 1000;      // Max characters per message (single source of truth)
static const int maxPromptCharacters = 500; // Max characters for Unbidden Ink prompts
static const char *apiUserAgent = "Scribe Evolution (https://github.com/Pharkie/scribe-evolution)";

// Hardware Configuration - GPIO Defaults (can be overridden in runtime config)
static const int defaultPrinterTxPin = BOARD_PRINTER_TX_PIN; // Board-specific printer TX pin
// ESC 7 n1 n2 n3, sent by configureInternal() before every job. The CSN
// default is 7 80 2. Dots and time are the printer's defaults: 10 and 150
// (88 dots for 1.5 ms) cooked one spot through six jobs in a jam on 8 Dec 2026
// and burnt out the printer, so prints may now be paler. The interval stays
// long: it is rest between heats, which cools the head and keeps the printer
// rail's average current down, where the default 2 (20 us) would not.
static const int heatingDots = 7;       // n1: dots heated at once, (n1 + 1) x 8 = 64
static const int heatingTime = 80;      // n2: heat per dot, x 10 us = 0.8 ms
static const int heatingInterval = 250; // n3: rest between heats, x 10 us = 2.5 ms

// Print queue and printer task (src/core/print_queue.*): every print is a job
// on one queue, printed by one task that owns the UART
static const uint32_t printerTaskStackBytes = 6144;   // Printer task stack
static const UBaseType_t printerTaskPriority = 2;     // Above loop (1), below async_tcp (3)
static const int printQueueDepth = 6;                 // Jobs waiting to print; a full queue is refused, not waited on
static const unsigned long printerSettleMs = 2000;    // After the eFuse switches the printer on, wait this long before its first byte
static const unsigned long printerPowerCycleOffMs = 1500; // A power-cycle holds the printer eFuse LOW this long, so the rail falls and a tripped eFuse re-arms
static const unsigned long printerStatusReplyMs = 200; // Status queries (DLE EOT 1, 2, 4, printer.cpp): no reply byte within this counts as fine (the printer answers in 1-2 ms)
static const unsigned long printerIdleCheckMs = 2000; // With no job waiting, the printer task asks the printer this often (once the settle time is over), so a lid opened or a roll out is seen within about 5 s with the page's 5 s poll
static const unsigned long paperCheckMs = 2000;       // While prints are held (paper out, lid open), the printer task asks again this often
static const unsigned long printerReadySettleMs = 3000; // After a hold, print only once ready has held this long over two checks or more (a roll goes in, then the lid closes)
static const char paperBackMessage[] = "Scribe Evolution is back. Thanks for the new paper."; // Printed when the paper comes back, before the held jobs
static const bool printerDtrFlowControl = false;      // DTR is only read and logged until the owner has read the probe lines (printer.cpp)

// Worker task (src/core/worker.*): the only task that generates content and
// calls APIClient. Web content runs as a job in a slot the page polls.
static const uint32_t workerStackBytes = 10240;       // Worker task stack (TLS handshakes run on it)
static const UBaseType_t workerPriority = 1;          // Same as loop; core 0, away from the LED animation on core 1
static const BaseType_t workerCore = 0;
static const int workQueueDepth = 4;                  // Jobs waiting for the worker; a full queue is refused, not waited on
static const int webJobSlots = 4;                     // Web jobs a page can poll at once
static const unsigned long webJobResultTtlMs = ScribeTime::Seconds(60);    // A finished web job is forgotten this long after it ends
static const unsigned long workerJobHardLimitMs = ScribeTime::Seconds(150); // A job running longer is a hang: restart, culprit "worker:<kind>"
static const unsigned long workerCheckIntervalMs = ScribeTime::Seconds(5);  // How often the supervision timer looks at the running job
// Content stock (worker.cpp): one finished joke, quote, quiz and news, fetched while idle
static const unsigned long newsStockMaxAgeMs = ScribeTime::Minutes(15);   // Stocked news older than this is dropped and fetched fresh
static const unsigned long contentStockRetryMs = ScribeTime::Minutes(5);  // After a failed refill, wait this long before trying that type again
static const unsigned long workerIdleCheckMs = ScribeTime::Seconds(10);   // With nothing to refill, the idle worker looks again this often (WiFi, clock, news age)

// APIClient bounds (src/utils/api_client.*). One attempt takes at most DNS +
// connect + handshake + read: 35 s ordinary, 45 s AI. No attempt starts that
// could end past apiRequestDeadlineMs, so a job ends well inside the
// worker's hard limit: worst AI job 45 + 1 (backoff) + 45 = 91 s.
static const int32_t apiConnectTimeoutMs = 5000;            // TCP connect
static const unsigned long apiHandshakeTimeoutSeconds = 10; // TLS handshake (the core's own default is 120 s)
static const uint16_t apiReadTimeoutMs = 5000;              // Wait for the reply: joke, quote, quiz, news
static const uint16_t aiReadTimeoutMs = 15000;              // Wait for the reply: AI providers and the key test
static const int aiMaxAttempts = 2;                         // AI calls are billed and slow; others get maxRetries
static const uint32_t apiDnsWorstMs = 15000;                // Not ours to set: WiFi.hostByName() waits up to 15 s
static const uint32_t apiRequestDeadlineMs = ScribeTime::Seconds(100);
static_assert(apiRequestDeadlineMs < workerJobHardLimitMs, "an API call must end before the worker's hard limit");
static const int newsMaxItems = 5;                          // News reads the feed up to its 5th item, then stops

// System Performance Settings
static const unsigned long memCheckIntervalMs = ScribeTime::Minutes(5);    // Gap between HEAP lines on serial
static const unsigned long reconnectIntervalMs = ScribeTime::Seconds(15);  // Gap between WiFi.begin() retries while disconnected (DHCP can take several seconds)
static const unsigned long wifiConnectTimeoutMs = ScribeTime::Seconds(15); // 15 seconds timeout for WiFi connection
static const char *fallbackAPSSID = "Scribe-setup";
// Fallback AP password: random per device, made on first use and kept in NVS
// (namespace "scribe-ap"), printed on the setup slip. Filled by network.cpp
// at the start of connectToWiFi(), before anything reads it.
static const int fallbackAPPasswordLength = 10;
extern char fallbackAPPassword[fallbackAPPasswordLength + 1];
static const unsigned long apStaRetryIntervalMs = ScribeTime::Minutes(2);  // In fallback AP mode, try the saved WiFi again this often
static const unsigned long apStaRetryTimeoutMs = ScribeTime::Seconds(20);  // How long each of those tries may take
static const int statusLEDPin = BOARD_STATUS_LED_PIN; // Board-specific status LED pin
static const int webServerPort = 80;                  // HTTP port for web server
const int watchdogTimeoutSeconds = 8; // Watchdog timeout in seconds

// Printer Discovery Heartbeat
static const unsigned long printerDiscoveryHeartbeatIntervalMs = ScribeTime::Minutes(1); // 1 minute heartbeat interval

// LED output (src/leds/LedOutput.cpp, LedEffects.cpp)
static const unsigned long ledOutputLockTimeoutMs = 50; // A frame takes ~5 ms on the wire at 160 LEDs; a caller kept waiting longer skips its frame
// Strip current ceiling. The strip's 5 V comes from the one TPS5430 buck
// (3 A), which also feeds the 3V3 regulator, the 74AHCT125 and the status
// LED (allow ~0.5 A), through the TPS259230 eFuse U4. Its limit is
// IOL = 0.7 A + 3e-5 x RILIM (TI SLVSCV0B rev B, eq. 3): with R5 = 47 kOhm,
// 2.11 A typical, about 1.8 A minimum (the datasheet's 45.3 kOhm row is
// 1.79-2.42 A). Above IOL the eFuse holds the current, the strip browns out
// and the eFuse latches off on overheating. 1500 mA stays 0.3 A under the
// eFuse's minimum (room for estimate error and WS2812 PWM ripple) and 1 A
// under what the buck has spare. 160 LEDs at full white would want ~9.6 A.
static const int ledStripMaxCurrentMa = 1500;
static const int ledChannelFullCurrentMa = 20; // One WS2812 colour channel at 255 (white = 60 mA); lower it once measured
static const int ledIdleCurrentMa = 1;         // One WS2812 showing black still draws this
static const unsigned long ledPowerLimitLogIntervalMs = ScribeTime::Minutes(1); // At most one "power limit" line this often
// LedOutput keeps the strip's frame as RMT items, 4 bytes per bit, 24 bits
// per LED, in one block allocated when the strip is registered (plus 4 bytes)
static const int ledRmtBytesPerLed = 96;
// A frame takes ~9 ms at 300 LEDs. A flash write holds off the RMT interrupt
// for up to a sector erase (400 ms at worst), so only a stuck channel takes
// longer; LedOutput then restarts it
static const unsigned long ledRmtDoneTimeoutMs = 500;
static const unsigned long ledEfuseOffMs = 100;   // powerCycle(): EN low this long; also clears a latched TPS259230
static const unsigned long ledEfuseSettleMs = 20; // powerCycle(): after EN high, before the first frame

// Input Validation Limits
static const unsigned long minRequestIntervalMs = 100;                 // 100ms minimum between requests
static const unsigned long maxRequestsPerMinute = 60;                  // 60 requests per minute
static const unsigned long rateLimitWindowMs = ScribeTime::Minutes(1); // 1 minute rate limit window
static const int rateLimitClientSlots = 8;                             // Clients tracked by the per-IP rate limiter
// Time zone, printer list and Wi-Fi test (P2c)
static const unsigned long testWifiMinIntervalMs = ScribeTime::Seconds(10);  // POST /api/test-wifi: min gap after the last test ended (429 before it)
static const unsigned long paperPollIntervalMs = ScribeTime::Seconds(5);    // The home page polls GET /api/printer this often for the paper state; the page keeps its own constant (paperPollIntervalMs in stores/index.js), keep them equal
static const unsigned long printerPollIntervalMs = ScribeTime::Seconds(15);  // The home page polls GET /api/printers this often; the page keeps its own constant (printerPollIntervalMs in stores/index.js), keep them equal
static const unsigned long wifiScanMinIntervalMs = ScribeTime::Seconds(5); // Min gap between WiFi scans (scan blocks the web server)
static const int maxControlCharPercent = 10;                           // Max control characters as percentage of message length
static const int maxJsonPayloadSize = 8192;                            // 8KB max request body (all POSTs; larger gets 413)
static const int maxMqttTopicLength = 128;                             // Max MQTT topic length
static const int maxParameterLength = 1000;                            // Default max parameter length
static const int maxRemoteParameterLength = 100;                       // Max length for remote parameter
static const int maxUriDisplayLength = 200;                            // Max URI length for display (truncated after this)
static const int maxOtherPrinters = 10;                                // Max other printers to track (discovery list cap)
static const int discoveredPrinterFieldMaxLength = 64;                 // Longest string kept from a discovery status message
static const int discoveredPrinterExpiryHeartbeats = 5;                // Forget a printer not heard from for this many heartbeats
static const int stringBufferSize = 64;                                // Standard string buffer size
static const int minJokeLength = 10;                                   // Minimum joke length to be considered valid

// Config string limits: the longest value the settings API accepts and the
// NVS loader expects. The registry and config_loader.cpp use only these names
// (with mqttMaxServerLength, maxMqttTopicLength, maxPromptCharacters and
// MEMO_MAX_LENGTH), so the two cannot drift apart.
static const int cfgMaxOwnerLength = 32;         // "scribe-" + owner is the mDNS name; also in the MQTT topic
static const int cfgMaxTimezoneLength = 50;      // IANA name
static const int cfgMaxSsidLength = 32;          // 802.11 limit
static const int cfgMaxWifiPasswordLength = 63;  // WPA2 passphrase limit
static const int cfgMaxMqttUserLength = 100;
static const int cfgMaxMqttPasswordLength = 100;
static const int cfgMaxApiKeyLength = 300;
static const int cfgMaxAiProviderLength = 50;
static const int cfgMaxAiModelLength = 100;
static const int cfgMaxButtonActionLength = 20;
static const int cfgMaxLedEffectLength = 20;
static const uint32_t configWriterLockTimeoutMs = 2000; // A save waits this long for another, then 503 "busy"
static const unsigned long configSlotReuseGraceMs = 2000; // A settings slot is reused only this long after it stopped being current

// Restarts and safe mode (src/core/system_health.*)
static const uint32_t restartPrepareMs = 500;          // eFuse rails off this long before esp_restart()
static const uint32_t restartTaskStackBytes = 4096;    // scheduleRestart's one-shot task
static const int bootLoopResetLimit = 3;               // Quick crashes in a row that start safe mode
static const unsigned long bootLoopWindowMs = ScribeTime::Seconds(60); // A crash sooner than this after boot is "quick"
static const unsigned long safeModeExitMs = ScribeTime::Minutes(10);   // Safe mode restarts normally after this long
static const uint32_t wifiChangeRestartDelayMs = 2000;  // Settings page shows its restart overlay meanwhile
static const uint32_t setupSavedRestartDelayMs = 1000;  // Lets the setup page's response go out

// MQTT topics: scribe-evolution/print/<printer> and scribe-evolution/status/<id>
namespace MqttTopics {
    // Base namespace
    static const char* NAMESPACE = "scribe-evolution";

    // Resource types
    static const char* PRINT_RESOURCE = "print";
    static const char* STATUS_RESOURCE = "status";

    // Helper functions
    inline String buildPrintTopic(const String& printerName) {
        return String(NAMESPACE) + "/" + PRINT_RESOURCE + "/" + printerName;
    }

    inline String buildStatusTopic(const String& printerId) {
        return String(NAMESPACE) + "/" + STATUS_RESOURCE + "/" + printerId;
    }

    inline String buildStatusSubscription() {
        return String(NAMESPACE) + "/" + STATUS_RESOURCE + "/+";
    }

    inline String getStatusPrefix() {
        return String(NAMESPACE) + "/" + STATUS_RESOURCE + "/";
    }

    inline bool isStatusTopic(const String& topic) {
        return topic.startsWith(getStatusPrefix());
    }
}

// Memo Configuration
static const int MEMO_COUNT = 4;        // Number of configurable memos
static const int MEMO_MAX_LENGTH = 500; // Maximum length per memo

// Default memo content for first boot
static const char *defaultMemo1 =
    "Salutations! Today is [weekday], [date].\n\nIt's [time]. But what is time, really?";
static const char *defaultMemo2 =
    "Magic 8-Ball says → [pick:It is certain|Yes definitely|Outlook good|Signs point to yes|Ask again later|Cannot predict now|Don't count on it|My sources say no|Outlook not so good|Very doubtful]\n\nToday's dare → [pick:Write a love note to your toaster|Sort socks by mood|Teach goldfish algebra|Whisper to lampposts|Polish the moon with a spoon|Expose the pigeon cabal]";
static const char *defaultMemo3 =
    "Next week's lotto numbers: [dice:59], [dice:59], [dice:59], [dice:59], [dice:59], [dice:59]\n\nToss a coin: [coin].\n\nWill you defeat the [pick:Beholder|Mind Flayer|Gelatinous Cube|Displacer Beast|Mimic|Tarrasque|Owlbear|Lich|Dragon|Rust Monster|Hydra|Chimera]? Your roll: [dice:20]";
static const char *defaultMemo4 =
    "Guest WiFi: YOUR_NETWORK_NAME\nPassword: YOUR_PASSWORD\n\nScribe uptime: [uptime]\nScribe Evolution at: [mdns]\nIP: [ip]";

#endif
