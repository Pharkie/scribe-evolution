// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "network.h"
#include "logging.h"
#include "config_utils.h"
#include "config_loader.h"
#include "system_health.h"
#include <esp_task_wdt.h>
#include <mdns.h>
#include <Preferences.h>
#include <esp_random.h>

#include "leds/StatusLed.h"
#include "hardware/printer.h"
#include "print_queue.h"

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

// Random, made once per device and kept in its own NVS namespace, so it is
// not the same on every unit or in the public repo. The owner learns it from
// the local serial banner in AP mode.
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
        LOG_ERROR("WIFI", "Could not open NVS namespace scribe-ap: no setup AP password");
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

// mDNS names. IDF's mDNS probes the name it is given and, if another device
// already answers for it, renames itself to <name>-2, <name>-3 and so on, some
// time after MDNS.begin() has returned. getRegisteredMdnsHostname() reads the
// name back, so the device always calls itself what mDNS answers to.
static char g_mdnsBaseName[48] = "";            // Asked for ("scribe-" + 32-char owner); set once
static char g_registeredMdnsHostname[64] = "";  // In use; empty when mDNS is off
static portMUX_TYPE mdnsNameMux = portMUX_INITIALIZER_UNLOCKED;
static const int mdnsMaxRenameSuffix = 9;       // Look for <name>-2 to <name>-9

void initializeStatusLED()
{
    // WS2812 RGB LED on custom PCB - initialized via StatusLed class
    StatusLed::begin();
}

static bool showingBootFlash = false;
static unsigned long bootFlashStarted = 0;

void showBootComplete()
{
    bootFlashStarted = millis();
    showingBootFlash = true;
    StatusLed::setSolid(CRGB::White, "Boot complete");
}

void updateStatusLED()
{
    // Let loop() run during the white flash. Fault indications take priority.
    if (showingBootFlash && millis() - bootFlashStarted >= 200)
        showingBootFlash = false;

    // Safe mode overrides the WiFi colours: something crashed the device
    // bootLoopResetLimit times in a row (see system_health.h)
    if (isSafeMode())
    {
        StatusLed::setBlink(CRGB::Magenta, 500, "Safe mode");
        StatusLed::update();
        return;
    }

    if (!printerLeftOff() && printActivity() == PrintActivity::WaitingForReply)
    {
        StatusLed::setSolid(CRGB::Blue, "Waiting for printer");
        return;
    }

    // Out of paper or a printer error overrides the WiFi colours too: it is
    // the one thing the owner must act on at the printer. Red is used by no
    // other state. When it is ready again, the next pass shows the WiFi state.
    if (printerLeftOff() || paperStateHolds(printerManager.paperState()))
    {
        StatusLed::setBlink(CRGB::Red, 300, printerLeftOff() ? "Printer left off" : "Out of paper or printer error");
        StatusLed::update();
        return;
    }

    if (showingBootFlash) return;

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
}

WiFiConnectionMode connectToWiFi()
{
    const RuntimeConfig &config = getRuntimeConfig();

    // Get WiFi credentials from runtime config, not hardcoded defaults
    String ssid = config.wifiSSID;
    String password = config.wifiPassword;
    unsigned long timeout = config.wifiConnectTimeoutMs;

    initFallbackAPPassword();

    if (ssid.length() == 0)
    {
        LOG_NOTICE("WIFI", "No network configured: starting setup mode");
        startFallbackAP();
        return WIFI_MODE_AP_FALLBACK;
    }

    LOG_NOTICE("WIFI", "Connecting to '%s' (timeout %lu s)", ssid.c_str(), timeout / 1000);

    currentWiFiMode = WIFI_MODE_CONNECTING;

    WiFi.mode(WIFI_STA);

    // Quick scan to avoid long blind wait if SSID isn't around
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
        LOG_WARNING("WIFI", "'%s' not found among %d networks: starting setup mode", ssid.c_str(), (int)foundCount);
        startFallbackAP();
        return WIFI_MODE_AP_FALLBACK;
    }

    WiFi.begin(ssid.c_str(), password.c_str());

    unsigned long startTime = millis();

    // Wait for connection with timeout
    while (WiFi.status() != WL_CONNECTED && (millis() - startTime) < timeout)
    {
        updateStatusLED(); // Fast blink during connection
        delay(smallDelayMs); // Poll for connection without missing the 250 ms blink.
        // Connection attempt in progress

        // Feed watchdog during connection attempt
        esp_task_wdt_reset();
    }

    if (WiFi.status() == WL_CONNECTED)
    {
        currentWiFiMode = WIFI_MODE_STA_CONNECTED;
        LOG_NOTICE("WIFI", "Connected to '%s' (%d dBm) in %lu ms, IP %s", ssid.c_str(), (int)WiFi.RSSI(),
                   millis() - startTime, WiFi.localIP().toString().c_str());
        return WIFI_MODE_STA_CONNECTED;
    }
    else
    {
        LOG_WARNING("WIFI", "Could not connect to '%s' in %lu s (status %d): starting setup mode", ssid.c_str(),
                    timeout / 1000, (int)WiFi.status());
        startFallbackAP();
        return WIFI_MODE_AP_FALLBACK;
    }
}

void startFallbackAP()
{
    if (strlen(fallbackAPPassword) != (size_t)fallbackAPPasswordLength)
    {
        // initFallbackAPPassword() failed: no open or shared-password AP
        currentWiFiMode = WIFI_MODE_DISCONNECTED;
        LOG_ERROR("WIFI", "Setup AP not started: no per-device password");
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
        LOG_NOTICE("WIFI", "Setup mode: join '%s', password %s, then open http://%s/settings/",
                   fallbackAPSSID, fallbackAPPassword, apIP.toString().c_str());

        // Captive portal: every name resolves to the device
        dnsServer.start(53, "*", apIP);
    }
    else
    {
        currentWiFiMode = WIFI_MODE_DISCONNECTED;
        LOG_ERROR("WIFI", "Could not start the setup AP");
    }
}

void setupmDNS()
{
    // Skip mDNS setup in AP mode - it's not useful and creates confusion
    if (isAPMode())
    {
        return;
    }

    // Desired name from the owner (nothing is registered yet), e.g. "scribe-pharkie".
    // No ping first: resolving a .local name blocked here for about 6 s, and
    // IDF's own probe finds a clash and renames (see getRegisteredMdnsHostname).
    String baseHostname = String(getMdnsHostname().c_str());
    if (!MDNS.begin(baseHostname.c_str()))
    {
        LOG_ERROR("MDNS", "Could not start mDNS as %s.local: use the IP address", baseHostname.c_str());
        return;
    }
    MDNS.addService("http", "tcp", webServerPort);

    strlcpy(g_mdnsBaseName, baseHostname.c_str(), sizeof(g_mdnsBaseName));
    portENTER_CRITICAL(&mdnsNameMux);
    strlcpy(g_registeredMdnsHostname, g_mdnsBaseName, sizeof(g_registeredMdnsHostname));
    portEXIT_CRITICAL(&mdnsNameMux);
}

// Which of our possible names mDNS answers to now: the one asked for, or the
// one IDF renamed to after a clash. False if it answers to none of them.
static bool findMdnsNameInUse(char (&out)[sizeof(g_registeredMdnsHostname)])
{
    if (mdns_hostname_exists(g_mdnsBaseName))
    {
        strlcpy(out, g_mdnsBaseName, sizeof(out));
        return true;
    }
    for (int suffix = 2; suffix <= mdnsMaxRenameSuffix; suffix++)
    {
        snprintf(out, sizeof(out), "%s-%d", g_mdnsBaseName, suffix);
        if (mdns_hostname_exists(out))
        {
            return true;
        }
    }
    return false;
}

// A copy by value. Empty when mDNS is not running (setup mode, or it failed
// to start).
NameBuf getRegisteredMdnsHostname()
{
    static_assert(sizeof(g_registeredMdnsHostname) == sizeof(NameBuf::text), "NameBuf must hold a registered name");
    NameBuf result;
    char *name = result.text;
    portENTER_CRITICAL(&mdnsNameMux);
    strlcpy(name, g_registeredMdnsHostname, sizeof(result.text));
    portEXIT_CRITICAL(&mdnsNameMux);

    // mdns_hostname_exists() only compares strings: cheap enough for every call
    if (name[0] == '\0' || mdns_hostname_exists(name))
    {
        return result;
    }

    // IDF renamed us: another device answers for the name we had
    char inUse[sizeof(g_registeredMdnsHostname)];
    if (!findMdnsNameInUse(inUse))
    {
        return result;
    }
    bool changed = false;
    portENTER_CRITICAL(&mdnsNameMux);
    if (strcmp(g_registeredMdnsHostname, inUse) != 0)
    {
        strlcpy(g_registeredMdnsHostname, inUse, sizeof(g_registeredMdnsHostname));
        changed = true;
    }
    portEXIT_CRITICAL(&mdnsNameMux);
    if (changed)
    {
        LOG_WARNING("MDNS", "%s.local is taken by another device: this one is %s.local", g_mdnsBaseName, inUse);
    }
    strlcpy(name, inUse, sizeof(result.text));
    return result;
}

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
            return;
        }

        LOG_NOTICE("WIFI", "Setup mode: trying saved WiFi '%s' again", config.wifiSSID.c_str());
        WiFi.begin(config.wifiSSID.c_str(), config.wifiPassword.c_str()); // Non-blocking
        apStaRetryActive = true;
        apStaRetryStarted = now;
        return;
    }

    if (WiFi.status() == WL_CONNECTED)
    {
        // Logged by the restart task; later calls while it waits are ignored
        scheduleRestart(0, "saved WiFi is back, leaving setup mode");
        return;
    }

    if (now - apStaRetryStarted > apStaRetryTimeoutMs)
    {
        WiFi.disconnect(false, false); // Stop STA retries so the AP stays steady; AP stays up
        apStaRetryActive = false;
        lastApStaRetry = now;
    }
}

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
            LOG_NOTICE("WIFI", "WiFi connected again (IP %s)", WiFi.localIP().toString().c_str());
        }
    }
    else
    {
        if (currentWiFiMode == WIFI_MODE_STA_CONNECTED)
        {
            LOG_WARNING("WIFI", "WiFi connection lost");
            // Give the driver's own auto-reconnect a full interval first
            lastReconnectAttempt = millis();
        }
        currentWiFiMode = WIFI_MODE_CONNECTING;

        const RuntimeConfig &config = getRuntimeConfig();
        if (config.wifiSSID.length() > 0 && millis() - lastReconnectAttempt > reconnectIntervalMs)
        {
            WiFi.begin(config.wifiSSID.c_str(), config.wifiPassword.c_str()); // Non-blocking
            lastReconnectAttempt = millis();
        }
    }

    // Always update LED status
    updateStatusLED();
}

bool isAPMode()
{
    return currentWiFiMode == WIFI_MODE_AP_FALLBACK;
}

void handleDNSServer()
{
    if (currentWiFiMode == WIFI_MODE_AP_FALLBACK)
    {
        // Process DNS requests - this will redirect all domain queries to our AP IP
        dnsServer.processNextRequest();
    }
}
