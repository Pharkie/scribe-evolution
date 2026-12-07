#include "network.h"
#include "logging.h"
#include "config_utils.h"
#include "config_loader.h"
#include <content/content_generators.h>
#include <utils/content_actions.h>
#include <esp_task_wdt.h>
#include <ESP32Ping.h>
#include <Preferences.h>
#include <esp_random.h>

#if defined(BOARD_ESP32S3_CUSTOM_PCB) && ENABLE_LEDS
#include "leds/StatusLed.h"
#endif

// Network status variables
unsigned long lastReconnectAttempt = 0;
WiFiConnectionMode currentWiFiMode = WIFI_MODE_DISCONNECTED;
DNSServer dnsServer;

// Per-device fallback AP password (declared in system_constants.h)
char fallbackAPPassword[fallbackAPPasswordLength + 1] = "";

// Fallback-AP STA retry state (loop() only)
static unsigned long lastApStaRetry = 0;
static unsigned long apStaRetryStarted = 0;
static bool apStaRetryActive = false;

// === Fallback AP password ===
// Random, made once per device and kept in its own NVS namespace, so it is
// not the same on every unit or in the public repo. The owner learns it from
// the setup slip the printer prints in AP mode (and the serial log).
static void initFallbackAPPassword()
{
    if (fallbackAPPassword[0] != '\0')
    {
        return;
    }

    Preferences prefs;
    if (!prefs.begin("scribe-ap", false))
    {
        // Fail fast: never fall back to a shared password
        Serial.println("[BOOT] Network: ERROR could not open NVS for the setup AP password");
        return;
    }

    String stored = prefs.getString("ap_pass", "");
    if (stored.length() == (unsigned int)fallbackAPPasswordLength)
    {
        strncpy(fallbackAPPassword, stored.c_str(), sizeof(fallbackAPPassword));
        fallbackAPPassword[fallbackAPPasswordLength] = '\0';
    }
    else
    {
        // No look-alike characters (0/O, 1/l/I): it is read off paper
        static const char alphabet[] = "abcdefghjkmnpqrstuvwxyz23456789";
        const uint32_t alphabetSize = sizeof(alphabet) - 1;
        for (int i = 0; i < fallbackAPPasswordLength; i++)
        {
            fallbackAPPassword[i] = alphabet[esp_random() % alphabetSize];
        }
        fallbackAPPassword[fallbackAPPasswordLength] = '\0';
        prefs.putString("ap_pass", fallbackAPPassword);
    }
    prefs.end();
}

// mDNS status - stores actual registered hostname (may differ from desired if conflict)
static char g_registeredMdnsHostname[64] = "";

// LED status variables
unsigned long lastLEDBlink = 0;
bool ledState = false;

// === LED Status Management ===
void initializeStatusLED()
{
#if defined(BOARD_ESP32S3_CUSTOM_PCB) && ENABLE_LEDS
    // WS2812 RGB LED on custom PCB - initialized via StatusLed class
    StatusLed::begin();
#else
    // Simple digital output LED on mini boards
    pinMode(statusLEDPin, OUTPUT);
    digitalWrite(statusLEDPin, LOW);
#endif
}

void updateStatusLED()
{
#if defined(BOARD_ESP32S3_CUSTOM_PCB) && ENABLE_LEDS
    // WS2812 RGB LED on custom PCB - color-coded status
    switch (currentWiFiMode)
    {
    case WIFI_MODE_CONNECTING:
        // Blue fast blink when trying to connect
        StatusLed::setBlink(CRGB::Blue, 250, "WiFi connecting");
        StatusLed::update();
        break;

    case WIFI_MODE_STA_CONNECTED:
        // Green heartbeat when connected to WiFi (100ms flash every 3s)
        StatusLed::setHeartbeat(CRGB::Green, 100, 3000, "WiFi connected (heartbeat)");
        StatusLed::update();
        break;

    case WIFI_MODE_AP_FALLBACK:
        // Orange blink when in AP mode (fallback/warning state)
        StatusLed::setBlink(CRGB::Orange, 1000, "AP mode fallback");
        StatusLed::update();
        break;

    case WIFI_MODE_DISCONNECTED:
    default:
        // LED off when disconnected
        StatusLed::off("WiFi disconnected");
        break;
    }
#else
    // Simple digital output LED on mini boards
    unsigned long now = millis();

    switch (currentWiFiMode)
    {
    case WIFI_MODE_CONNECTING:
        // Fast blink (250ms on/off) when trying to connect
        if (now - lastLEDBlink > 250)
        {
            ledState = !ledState;
            digitalWrite(statusLEDPin, ledState);
            lastLEDBlink = now;
        }
        break;

    case WIFI_MODE_STA_CONNECTED:
        // Solid on when connected to WiFi
        digitalWrite(statusLEDPin, HIGH);
        break;

    case WIFI_MODE_AP_FALLBACK:
        // Slow blink (1000ms on/off) when in AP mode
        if (now - lastLEDBlink > 1000)
        {
            ledState = !ledState;
            digitalWrite(statusLEDPin, ledState);
            lastLEDBlink = now;
        }
        break;

    case WIFI_MODE_DISCONNECTED:
    default:
        // LED off when disconnected
        digitalWrite(statusLEDPin, LOW);
        break;
    }
#endif
}

// === Configuration Validation ===
// === WiFi Connection with Fallback AP Mode ===
WiFiConnectionMode connectToWiFi()
{
    const RuntimeConfig &config = getRuntimeConfig();

    // Get WiFi credentials from runtime config, not hardcoded defaults
    String ssid = config.wifiSSID;
    String password = config.wifiPassword;
    unsigned long timeout = config.wifiConnectTimeoutMs;

    initFallbackAPPassword();

    Serial.printf("[BOOT] Network: Connecting to '%s' (timeout: %lus)\n", ssid.c_str(), timeout/1000);

    if (ssid.length() == 0)
    {
        // No WiFi SSID configured, starting fallback AP mode
        Serial.println("[BOOT] Network: No SSID configured - starting AP mode");
        startFallbackAP();
        return WIFI_MODE_AP_FALLBACK;
    }

    currentWiFiMode = WIFI_MODE_CONNECTING;

    WiFi.mode(WIFI_STA);

    // Quick scan to avoid long blind wait if SSID isn't around
    LOG_NOTICE("NETWORK", "Scanning for target SSID before connecting...");
    // Optimized blocking scan: async=false, show_hidden=false, passive=true, max_ms_per_chan=120
    // Reduces scan time from ~6s to ~2s while still finding all active networks
    int16_t foundCount = WiFi.scanNetworks(false, false, true, 120);
    bool ssidPresent = false;
    for (int i = 0; i < foundCount; i++)
    {
        if (WiFi.SSID(i) == ssid)
        {
            ssidPresent = true;
            break;
        }
    }
    WiFi.scanDelete();

    if (!ssidPresent)
    {
        Serial.printf("[BOOT] Network: Target SSID '%s' not found in scan - starting AP mode\n", ssid.c_str());
        startFallbackAP();
        return WIFI_MODE_AP_FALLBACK;
    }

    WiFi.begin(ssid.c_str(), password.c_str());

    unsigned long startTime = millis();

    // Wait for connection with timeout
    while (WiFi.status() != WL_CONNECTED && (millis() - startTime) < timeout)
    {
        updateStatusLED(); // Fast blink during connection
        delay(500);
        // Connection attempt in progress

        // Feed watchdog during connection attempt
        esp_task_wdt_reset();
    }

    if (WiFi.status() == WL_CONNECTED)
    {
        currentWiFiMode = WIFI_MODE_STA_CONNECTED;
        long rssi = WiFi.RSSI();
        Serial.printf("[BOOT] Network: ✅ Connected to WiFi (RSSI: %ld dBm)\n", rssi);
        Serial.printf("[BOOT] Network: IP address: %s\n", WiFi.localIP().toString().c_str());
        return WIFI_MODE_STA_CONNECTED;
    }
    else
    {
        // WiFi connection failed, starting AP-STA fallback
        startFallbackAP();
        return WIFI_MODE_AP_FALLBACK;
    }
}

// === Fallback AP Mode Setup ===
void startFallbackAP()
{
    if (strlen(fallbackAPPassword) != (size_t)fallbackAPPasswordLength)
    {
        // initFallbackAPPassword() failed: no open or shared-password AP
        currentWiFiMode = WIFI_MODE_DISCONNECTED;
        Serial.println("Setup AP not started: no per-device password available");
        return;
    }

    WiFi.mode(WIFI_AP_STA);
    bool apStarted = WiFi.softAP(fallbackAPSSID, fallbackAPPassword);

    if (apStarted)
    {
        currentWiFiMode = WIFI_MODE_AP_FALLBACK;
        lastApStaRetry = millis();
        apStaRetryActive = false;
        IPAddress apIP = WiFi.softAPIP();
        Serial.println();
        Serial.println("======================================");
        Serial.println("🔴 DEVICE STARTED IN AP-STA MODE");
        Serial.println("======================================");
        Serial.println("WiFi Network: " + String(fallbackAPSSID));
        Serial.println("WiFi Password: " + String(fallbackAPPassword));
        Serial.println("Setup URL: http://" + apIP.toString() + "/settings/");
        Serial.println("1. Connect to WiFi: " + String(fallbackAPSSID));
        Serial.println("2. Open browser to: " + apIP.toString());
        Serial.println("3. Configure your WiFi settings");
        Serial.println("======================================");
        Serial.println();

        // Start DNS server for captive portal (redirect all requests to settings)
        dnsServer.start(53, "*", apIP);
        // DNS server started for captive portal
    }
    else
    {
        currentWiFiMode = WIFI_MODE_DISCONNECTED;
        Serial.println("Failed to start AP-STA mode!");
    }
}

// === mDNS Setup ===
void setupmDNS()
{
    // Skip mDNS setup in AP mode - it's not useful and creates confusion
    if (isAPMode())
    {
        Serial.println("Skipping mDNS setup (AP-STA mode - use IP address instead)");
        g_registeredMdnsHostname[0] = '\0'; // Clear registered hostname
        return;
    }

    // Get the desired base hostname (e.g., "scribe-pharkie")
    String baseHostname = String(getMdnsHostname());
    const int maxAttempts = 3;

    for (int attempt = 0; attempt < maxAttempts; attempt++)
    {
        // Build hostname to try
        String hostnameToTry;
        if (attempt == 0)
        {
            hostnameToTry = baseHostname; // Try clean name first
        }
        else
        {
            hostnameToTry = baseHostname + String(attempt + 1); // scribe-pharkie2, scribe-pharkie3, etc.
        }

        String fqdn = hostnameToTry + ".local";

        // Ping the hostname with 2 attempts (uses default 1 second timeout per attempt)
        // Reduced from 5 to 2 attempts to speed up boot (saves ~3 seconds)
        // Returns true if host responds, false if timeout
        bool hostExists = Ping.ping(fqdn.c_str(), 2);

        // Feed watchdog after ping (can be slow on timeout)
        esp_task_wdt_reset();

        if (!hostExists)
        {
            // Hostname doesn't respond - appears to be available, try to claim it
            if (MDNS.begin(hostnameToTry.c_str()))
            {
                // Success! Store the registered hostname
                strncpy(g_registeredMdnsHostname, hostnameToTry.c_str(), sizeof(g_registeredMdnsHostname) - 1);
                g_registeredMdnsHostname[sizeof(g_registeredMdnsHostname) - 1] = '\0';

                Serial.printf("[BOOT] mDNS: http://%s.local\n", g_registeredMdnsHostname);

                // Add service to MDNS-SD
                MDNS.addService("http", "tcp", webServerPort);

                if (attempt > 0)
                {
                    LOG_NOTICE("BOOT", "mDNS: Conflict detected, using alternate name");
                }

                LOG_VERBOSE("NETWORK", "mDNS registered successfully");
                return;
            }
            else
            {
                LOG_VERBOSE("NETWORK", "mDNS: MDNS.begin() failed for %s, trying next", hostnameToTry.c_str());
            }
        }
        else
        {
            LOG_VERBOSE("NETWORK", "mDNS: %s already in use (ping succeeded)", fqdn.c_str());
        }
    }

    // All attempts failed
    g_registeredMdnsHostname[0] = '\0'; // Clear to indicate failure
    LOG_ERROR("BOOT", "mDNS: Failed to register after %d hostname attempts - use IP address only", maxAttempts);

    // Feed watchdog after all attempts
    esp_task_wdt_reset();
}

// === Get Registered mDNS Hostname ===
const char* getRegisteredMdnsHostname()
{
    return g_registeredMdnsHostname;
}

// === Fallback AP: retry the saved WiFi ===
// After a power cut the printer often boots before the router. Instead of
// staying in setup mode until someone power-cycles it, try the saved network
// again every apStaRetryIntervalMs while nobody is on the setup network, and
// restart into normal mode once it connects (the credentials are then proven
// good, so this cannot become a restart loop).
static void handleFallbackAPRetry()
{
    const RuntimeConfig &config = getRuntimeConfig();
    if (config.wifiSSID.length() == 0)
    {
        return; // Never configured: setup mode is the right place
    }

    unsigned long now = millis();

    if (!apStaRetryActive)
    {
        if (now - lastApStaRetry < apStaRetryIntervalMs)
        {
            return;
        }
        lastApStaRetry = now;

        if (WiFi.softAPgetStationNum() > 0)
        {
            // Someone is on the setup network: a STA scan would drop them
            LOG_VERBOSE("NETWORK", "Setup AP in use, not retrying saved WiFi yet");
            return;
        }

        LOG_NOTICE("NETWORK", "Setup mode: trying saved WiFi '%s' again", config.wifiSSID.c_str());
        WiFi.begin(config.wifiSSID.c_str(), config.wifiPassword.c_str()); // Non-blocking
        apStaRetryActive = true;
        apStaRetryStarted = now;
        return;
    }

    if (WiFi.status() == WL_CONNECTED)
    {
        LOG_NOTICE("NETWORK", "Saved WiFi is back: restarting to leave setup mode");
        delay(200); // Let the log line out
        ESP.restart();
    }

    if (now - apStaRetryStarted > apStaRetryTimeoutMs)
    {
        LOG_VERBOSE("NETWORK", "Saved WiFi still not reachable; staying in setup mode");
        WiFi.disconnect(false, false); // Stop STA retries so the AP stays steady; AP stays up
        apStaRetryActive = false;
        lastApStaRetry = now;
    }
}

// === WiFi Reconnection Handler ===
// Non-blocking. The mode follows WiFi.status() on every pass, so it returns
// to STA_CONNECTED as soon as the link is back, however long DHCP took.
void handleWiFiReconnection()
{
    if (currentWiFiMode == WIFI_MODE_AP_FALLBACK)
    {
        handleFallbackAPRetry();
        updateStatusLED();
        return;
    }

    if (WiFi.status() == WL_CONNECTED)
    {
        if (currentWiFiMode != WIFI_MODE_STA_CONNECTED)
        {
            currentWiFiMode = WIFI_MODE_STA_CONNECTED;
            LOG_NOTICE("NETWORK", "WiFi connected again (IP %s)", WiFi.localIP().toString().c_str());
        }
    }
    else
    {
        if (currentWiFiMode == WIFI_MODE_STA_CONNECTED)
        {
            LOG_WARNING("NETWORK", "WiFi connection lost");
            // Give the driver's own auto-reconnect a full interval first
            lastReconnectAttempt = millis();
        }
        currentWiFiMode = WIFI_MODE_CONNECTING;

        const RuntimeConfig &config = getRuntimeConfig();
        if (config.wifiSSID.length() > 0 && millis() - lastReconnectAttempt > reconnectIntervalMs)
        {
            LOG_VERBOSE("NETWORK", "WiFi still down, calling WiFi.begin()");
            WiFi.begin(config.wifiSSID.c_str(), config.wifiPassword.c_str()); // Non-blocking
            lastReconnectAttempt = millis();
        }
    }

    // Always update LED status
    updateStatusLED();
}

// === Utility Functions ===
bool isAPMode()
{
    return currentWiFiMode == WIFI_MODE_AP_FALLBACK;
}

bool isAPSTAMode()
{
    // Currently AP-STA mode is represented by WIFI_MODE_AP_FALLBACK
    return isAPMode();
}

void handleDNSServer()
{
    if (currentWiFiMode == WIFI_MODE_AP_FALLBACK)
    {
        // Process DNS requests - this will redirect all domain queries to our AP IP
        dnsServer.processNextRequest();
    }
}

// === AP Details Printing ===
void printAPDetailsOnStartup()
{
    // Only print if we're actually in AP mode
    if (currentWiFiMode != WIFI_MODE_AP_FALLBACK)
    {
        return;
    }
    
    // Generate the AP details content using the shared function
    String apContent = generateAPDetailsContent();
    
    if (apContent.length() > 0)
    {
        // Create a content action result and queue for printing
        ContentActionResult result(true, "NETWORK INFO", apContent);
        if (queueContentForPrinting(result))
        {
            LOG_NOTICE("NETWORK", "AP connection details queued for printing");
        }
        else
        {
            LOG_ERROR("NETWORK", "Failed to queue AP details for printing");
        }
    }
    else
    {
        LOG_ERROR("NETWORK", "Failed to generate AP details content");
    }
}
