// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef NETWORK_H
#define NETWORK_H

#include <Arduino.h>
#include <WiFi.h>
#include <ESPmDNS.h>
#include <DNSServer.h>
#include <config/config.h>
#include "name_buf.h"

// WiFi mode enumeration
enum WiFiConnectionMode
{
    WIFI_MODE_STA_CONNECTED, // Connected to configured WiFi network
    WIFI_MODE_AP_FALLBACK,   // In AP mode due to connection failure
    WIFI_MODE_CONNECTING,    // Attempting to connect to WiFi
    WIFI_MODE_DISCONNECTED   // No WiFi connection
};

// Network status variables
extern unsigned long lastReconnectAttempt;
extern WiFiConnectionMode currentWiFiMode;
extern DNSServer dnsServer;

// Function declarations
WiFiConnectionMode connectToWiFi();
void startFallbackAP();
void setupmDNS();
NameBuf getRegisteredMdnsHostname(); // Actual registered mDNS hostname, by value (empty if mDNS is off)
void handleWiFiReconnection();
void showBootComplete();
void updateStatusLED();
void initializeStatusLED();
bool isAPMode();
void handleDNSServer();

#endif // NETWORK_H
