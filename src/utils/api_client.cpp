/**
 * @file api_client.cpp
 * @brief Implementation of thread-safe HTTP client singleton
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 *
 * This file is part of the Scribe ESP32-C3 Thermal Printer project.
 *
 * This work is licensed under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0
 * International License. To view a copy of this license, visit
 * http://creativecommons.org/licenses/by-nc-sa/4.0/ or send a letter to
 * Creative Commons, PO Box 1866, Mountain View, CA 94042, USA.
 *
 * Commercial use is prohibited without explicit written permission from the author.
 * For commercial licensing inquiries, please contact Adam Knowles.
 *
 */

#include "api_client.h"
#include "retry_utils.h"
#include "heap_utils.h"
#include <config/config.h>
#include <core/logging.h>
#include <core/ManagerLock.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <esp_task_wdt.h>

// CA bundle embedded by board_build.embed_files (built by src/certs/make_ca_bundle.py)
extern const uint8_t caBundleStart[] asm("_binary_src_certs_x509_crt_bundle_bin_start");

// URL without its query string, so a key passed in a URL never reaches a log
static String urlForLog(const String &url) {
    int q = url.indexOf('?');
    return q < 0 ? url : url.substring(0, q);
}

// Singleton instance
APIClient& APIClient::instance() {
    static APIClient instance;
    return instance;
}

// Constructor
APIClient::APIClient() {
    // Mutex and clients created in begin()
}

// Initialize (must be called in setup)
void APIClient::begin() {
    if (initialized) {
        LOG_VERBOSE("API", "APIClient already initialized");
        return;
    }

    mutex = xSemaphoreCreateMutex();
    if (mutex == nullptr) {
        LOG_ERROR("API", "Failed to create HTTPClient mutex!");
        return;
    }

    wifiClient = new WiFiClientSecure();
    if (wifiClient == nullptr) {
        LOG_ERROR("API", "Failed to allocate WiFiClientSecure!");
        return;
    }
    // Verify every server certificate against the embedded CA bundle.
    // This needs the clock to be set (certificates have validity dates).
    wifiClient->setCACertBundle(caBundleStart);

    httpClient = new HTTPClient();
    if (httpClient == nullptr) {
        LOG_ERROR("API", "Failed to allocate HTTPClient!");
        return;
    }

    initialized = true;
    LOG_NOTICE("API", "APIClient initialized (thread-safe singleton)");
}

// Public method: fetchFromAPI
String APIClient::fetchFromAPI(const String &url, const String &userAgent, int timeoutMs) {
    if (!initialized) {
        LOG_ERROR("API", "APIClient not initialized - call begin() first!");
        return "";
    }

    if (WiFi.status() != WL_CONNECTED) {
        LOG_WARNING("API", "API fetch failed - WiFi not connected");
        return "";
    }

    // Acquire mutex using RAII
    ManagerLock lock(mutex, "API");
    if (!lock.isLocked()) {
        LOG_ERROR("API", "Failed to acquire HTTP mutex!");
        return "";
    }

    LOG_VERBOSE("API", "Fetching from API: %s", urlForLog(url).c_str());

    String result = "";
    bool success = retryWithBackoff([&]() -> bool {
        return performSingleAPIRequest(url, userAgent, timeoutMs, result);
    });

    // Mutex automatically released by ManagerLock destructor
    return success ? result : "";
}

// Public method: fetchFromAPIWithBearer
String APIClient::fetchFromAPIWithBearer(const String &url, const String &bearerToken, const String &userAgent, int timeoutMs) {
    if (!initialized) {
        LOG_ERROR("API", "APIClient not initialized - call begin() first!");
        return "";
    }

    if (WiFi.status() != WL_CONNECTED) {
        LOG_WARNING("API", "API fetch failed - WiFi not connected");
        return "";
    }

    // Acquire mutex using RAII
    ManagerLock lock(mutex, "API");
    if (!lock.isLocked()) {
        LOG_ERROR("API", "Failed to acquire HTTP mutex!");
        return "";
    }

    LOG_VERBOSE("API", "Fetching from API (using Bearer token): %s", urlForLog(url).c_str());
    LOG_VERBOSE("API", "Bearer token length: %d characters", bearerToken.length());

    String result = "";
    bool success = retryWithBackoff([&]() -> bool {
        return performSingleBearerAPIRequest(url, bearerToken, userAgent, timeoutMs, result);
    });

    // Mutex automatically released by ManagerLock destructor
    return success ? result : "";
}

// Public method: postToAPIWithBearer
String APIClient::postToAPIWithBearer(const String &url, const String &bearerToken, const String &jsonPayload, const String &userAgent, int timeoutMs) {
    if (!initialized) {
        LOG_ERROR("API", "APIClient not initialized - call begin() first!");
        return "";
    }

    if (WiFi.status() != WL_CONNECTED) {
        LOG_WARNING("API", "API POST failed - WiFi not connected");
        return "";
    }

    // Acquire mutex using RAII
    ManagerLock lock(mutex, "API");
    if (!lock.isLocked()) {
        LOG_ERROR("API", "Failed to acquire HTTP mutex!");
        return "";
    }

    LOG_VERBOSE("API", "POSTing to API (using Bearer token): %s", urlForLog(url).c_str());
    LOG_VERBOSE("API", "Bearer token length: %d characters", bearerToken.length());
    LOG_VERBOSE("API", "JSON payload: %s", jsonPayload.c_str());

    String result = "";
    bool success = retryWithBackoff([&]() -> bool {
        return performSinglePostAPIRequest(url, bearerToken, jsonPayload, userAgent, timeoutMs, result);
    });

    // Mutex automatically released by ManagerLock destructor
    return success ? result : "";
}

// Public method: postToAPIWithCustomHeaders
String APIClient::postToAPIWithCustomHeaders(const String &url, const String &jsonPayload, const String &userAgent, const char *headers[][2], int headerCount, int timeoutMs) {
    if (!initialized) {
        LOG_ERROR("API", "APIClient not initialized - call begin() first!");
        return "";
    }

    if (WiFi.status() != WL_CONNECTED) {
        LOG_WARNING("API", "API POST failed - WiFi not connected");
        return "";
    }

    // Acquire mutex using RAII
    ManagerLock lock(mutex, "API");
    if (!lock.isLocked()) {
        LOG_ERROR("API", "Failed to acquire HTTP mutex!");
        return "";
    }

    LOG_VERBOSE("API", "POSTing to API (with %d custom headers): %s", headerCount, urlForLog(url).c_str());
    LOG_VERBOSE("API", "JSON payload: %s", jsonPayload.c_str());

    String result = "";
    bool success = retryWithBackoff([&]() -> bool {
        return performSingleCustomHeadersPostRequest(url, jsonPayload, userAgent, headers, headerCount, timeoutMs, result);
    });

    // Mutex automatically released by ManagerLock destructor
    return success ? result : "";
}

// Public method: fetchFromAPIWithCustomHeaders
String APIClient::fetchFromAPIWithCustomHeaders(const String &url, const String &userAgent, const char *headers[][2], int headerCount, int timeoutMs) {
    if (!initialized) {
        LOG_ERROR("API", "APIClient not initialized - call begin() first!");
        return "";
    }

    if (WiFi.status() != WL_CONNECTED) {
        LOG_WARNING("API", "API fetch failed - WiFi not connected");
        return "";
    }

    ManagerLock lock(mutex, "API");
    if (!lock.isLocked()) {
        LOG_ERROR("API", "Failed to acquire HTTP mutex!");
        return "";
    }

    LOG_VERBOSE("API", "Fetching from API (with %d custom headers): %s", headerCount, urlForLog(url).c_str());

    String result = "";
    bool success = retryWithBackoff([&]() -> bool {
        return performSingleCustomHeadersGetRequest(url, userAgent, headers, headerCount, timeoutMs, result);
    });

    return success ? result : "";
}

// Internal helper: performSingleCustomHeadersGetRequest (mutex already held)
bool APIClient::performSingleCustomHeadersGetRequest(const String &url, const String &userAgent, const char *headers[][2], int headerCount, int timeoutMs, String &result) {
    esp_task_wdt_reset();

    const size_t sslHandshakeMemory = 32768;
    const size_t safetyMargin = 8192;

    if (!checkContiguousHeap(sslHandshakeMemory, safetyMargin, "API", "SSL connection (GET with custom headers)")) {
        return false;
    }

    if (!httpClient->begin(*wifiClient, url)) {
        LOG_ERROR("API", "Failed to begin HTTPS connection for GET with custom headers");
        return false;
    }

    httpClient->addHeader("Accept", "application/json");
    httpClient->addHeader("User-Agent", userAgent);
    for (int i = 0; i < headerCount; i++) {
        if (headers[i][0] != nullptr && headers[i][1] != nullptr) {
            httpClient->addHeader(headers[i][0], headers[i][1]);
        }
    }
    httpClient->setTimeout(timeoutMs);

    esp_task_wdt_reset();
    int httpResponseCode = httpClient->GET();
    esp_task_wdt_reset();

    bool ok = (httpResponseCode == 200);
    if (ok) {
        result = httpClient->getString();
    } else if (httpResponseCode == 401 || httpResponseCode == 403) {
        LOG_ERROR("API", "Custom headers GET refused (%d). Check API key.", httpResponseCode);
    } else {
        LOG_WARNING("API", "Custom headers GET failed with code: %d", httpResponseCode);
    }

    httpClient->end();
    wifiClient->stop();
    esp_task_wdt_reset();
    return ok;
}

// Internal helper: performSingleAPIRequest (mutex already held)
bool APIClient::performSingleAPIRequest(const String &url, const String &userAgent, int timeoutMs, String &result) {
    esp_task_wdt_reset();

    // Check heap availability BEFORE SSL connection
    // mbedTLS handshake requires 16-32KB contiguous memory
    const size_t sslHandshakeMemory = 32768; // 32KB for mbedTLS
    const size_t safetyMargin = 8192;        // 8KB for request/response buffers

    if (!checkContiguousHeap(sslHandshakeMemory, safetyMargin, "API", "SSL connection")) {
        return false;
    }

    // Use singleton's WiFiClientSecure and HTTPClient
    if (!httpClient->begin(*wifiClient, url)) {
        LOG_ERROR("API", "Failed to begin HTTPS connection");
        return false;
    }

    esp_task_wdt_reset();

    httpClient->addHeader("Accept", "application/json");
    httpClient->addHeader("User-Agent", userAgent);
    httpClient->setTimeout(timeoutMs);

    esp_task_wdt_reset();

    int httpResponseCode = httpClient->GET();

    esp_task_wdt_reset();

    if (httpResponseCode == 200) {
        result = httpClient->getString();
        httpClient->end();
        wifiClient->stop();  // Close SSL socket and free mbedtls memory
        esp_task_wdt_reset();
        return true;
    } else if (httpResponseCode == 301 || httpResponseCode == 302) {
        String location = httpClient->getLocation();
        LOG_WARNING("API", "Unexpected redirect to: %s", urlForLog(location).c_str());
        LOG_WARNING("API", "Original URL: %s", urlForLog(url).c_str());
    } else {
        LOG_WARNING("API", "API request failed with code: %d", httpResponseCode);
    }

    httpClient->end();
    wifiClient->stop();  // Close SSL socket and free mbedtls memory
    esp_task_wdt_reset();

    return false;
}

// Internal helper: performSingleBearerAPIRequest (mutex already held)
bool APIClient::performSingleBearerAPIRequest(const String &url, const String &bearerToken, const String &userAgent, int timeoutMs, String &result) {
    esp_task_wdt_reset();

    // Check heap availability BEFORE SSL connection
    const size_t sslHandshakeMemory = 32768; // 32KB for mbedTLS
    const size_t safetyMargin = 8192;        // 8KB for buffers

    if (!checkContiguousHeap(sslHandshakeMemory, safetyMargin, "API", "SSL connection (Bearer)")) {
        return false;
    }

    if (!httpClient->begin(*wifiClient, url)) {
        LOG_ERROR("API", "Failed to begin HTTPS connection for Bearer request");
        return false;
    }

    esp_task_wdt_reset();

    httpClient->addHeader("Accept", "application/json");
    httpClient->addHeader("Authorization", bearerToken);
    httpClient->addHeader("User-Agent", userAgent);
    httpClient->setTimeout(timeoutMs);

    LOG_VERBOSE("API", "Sending GET request with Bearer token headers set");

    esp_task_wdt_reset();

    int httpResponseCode = httpClient->GET();

    esp_task_wdt_reset();

    if (httpResponseCode == 200) {
        result = httpClient->getString();
        httpClient->end();
        wifiClient->stop();  // Close SSL socket and free mbedtls memory
        esp_task_wdt_reset();
        return true;
    } else if (httpResponseCode == 301 || httpResponseCode == 302) {
        String location = httpClient->getLocation();
        LOG_WARNING("API", "Unexpected redirect to: %s", urlForLog(location).c_str());
        LOG_WARNING("API", "Original URL: %s", urlForLog(url).c_str());
    } else if (httpResponseCode == 401) {
        LOG_ERROR("API", "Bearer API request failed - Unauthorized (401). Check Bearer token.");
    } else if (httpResponseCode == 403) {
        LOG_ERROR("API", "Bearer API request failed - Forbidden (403). Check API permissions.");
    } else if (httpResponseCode == 404) {
        LOG_ERROR("API", "Bearer API request failed - Not Found (404). Check URL: %s", urlForLog(url).c_str());
    } else {
        LOG_WARNING("API", "Bearer API request failed with code: %d", httpResponseCode);
    }

    httpClient->end();
    wifiClient->stop();  // Close SSL socket and free mbedtls memory
    esp_task_wdt_reset();

    return false;
}

// Internal helper: performSinglePostAPIRequest (mutex already held)
bool APIClient::performSinglePostAPIRequest(const String &url, const String &bearerToken, const String &jsonPayload, const String &userAgent, int timeoutMs, String &result) {
    esp_task_wdt_reset();

    // Check heap availability BEFORE SSL connection
    const size_t sslHandshakeMemory = 32768; // 32KB for mbedTLS
    const size_t safetyMargin = 8192;        // 8KB for buffers

    if (!checkContiguousHeap(sslHandshakeMemory, safetyMargin, "API", "SSL connection (POST)")) {
        return false;
    }

    if (!httpClient->begin(*wifiClient, url)) {
        LOG_ERROR("API", "Failed to begin HTTPS connection for POST");
        return false;
    }

    esp_task_wdt_reset();

    httpClient->addHeader("Accept", "application/json");
    httpClient->addHeader("Content-Type", "application/json");
    httpClient->addHeader("Authorization", bearerToken);
    httpClient->addHeader("User-Agent", userAgent);
    httpClient->setTimeout(timeoutMs);

    esp_task_wdt_reset();

    int httpResponseCode = httpClient->POST(jsonPayload);

    esp_task_wdt_reset();

    if (httpResponseCode == 200) {
        result = httpClient->getString();
        httpClient->end();
        wifiClient->stop();  // Close SSL socket and free mbedtls memory
        esp_task_wdt_reset();
        return true;
    } else if (httpResponseCode == 301 || httpResponseCode == 302) {
        String location = httpClient->getLocation();
        LOG_WARNING("API", "Unexpected redirect to: %s", urlForLog(location).c_str());
        LOG_WARNING("API", "Original URL: %s", urlForLog(url).c_str());
    } else if (httpResponseCode == 401) {
        LOG_ERROR("API", "Bearer POST API request failed - Unauthorized (401). Check Bearer token.");
    } else if (httpResponseCode == 403) {
        LOG_ERROR("API", "Bearer POST API request failed - Forbidden (403). Check API permissions.");
    } else if (httpResponseCode == 404) {
        LOG_ERROR("API", "Bearer POST API request failed - Not Found (404). Check URL: %s", urlForLog(url).c_str());
    } else {
        LOG_WARNING("API", "Bearer POST API request failed with code: %d", httpResponseCode);
    }

    httpClient->end();
    wifiClient->stop();  // Close SSL socket and free mbedtls memory
    esp_task_wdt_reset();

    return false;
}

// Internal helper: performSingleCustomHeadersPostRequest (mutex already held)
bool APIClient::performSingleCustomHeadersPostRequest(const String &url, const String &jsonPayload, const String &userAgent, const char *headers[][2], int headerCount, int timeoutMs, String &result) {
    esp_task_wdt_reset();

    // Check heap availability BEFORE SSL connection
    const size_t sslHandshakeMemory = 32768; // 32KB for mbedTLS
    const size_t safetyMargin = 8192;        // 8KB for buffers

    if (!checkContiguousHeap(sslHandshakeMemory, safetyMargin, "API", "SSL connection (POST with custom headers)")) {
        return false;
    }

    if (!httpClient->begin(*wifiClient, url)) {
        LOG_ERROR("API", "Failed to begin HTTPS connection for POST with custom headers");
        return false;
    }

    esp_task_wdt_reset();

    // Add standard headers
    httpClient->addHeader("Accept", "application/json");
    httpClient->addHeader("Content-Type", "application/json");
    httpClient->addHeader("User-Agent", userAgent);

    // Add custom headers
    for (int i = 0; i < headerCount; i++) {
        const char *key = headers[i][0];
        const char *value = headers[i][1];
        if (key != nullptr && value != nullptr) {
            httpClient->addHeader(key, value);
            LOG_VERBOSE("API", "Adding custom header: %s", key);
        }
    }

    httpClient->setTimeout(timeoutMs);

    esp_task_wdt_reset();

    int httpResponseCode = httpClient->POST(jsonPayload);

    esp_task_wdt_reset();

    if (httpResponseCode == 200) {
        result = httpClient->getString();
        httpClient->end();
        wifiClient->stop();  // Close SSL socket and free mbedtls memory
        esp_task_wdt_reset();
        return true;
    } else if (httpResponseCode == 301 || httpResponseCode == 302) {
        String location = httpClient->getLocation();
        LOG_WARNING("API", "Unexpected redirect to: %s", urlForLog(location).c_str());
        LOG_WARNING("API", "Original URL: %s", urlForLog(url).c_str());
    } else if (httpResponseCode == 401) {
        LOG_ERROR("API", "Custom headers POST API request failed - Unauthorized (401). Check API key.");
    } else if (httpResponseCode == 403) {
        LOG_ERROR("API", "Custom headers POST API request failed - Forbidden (403). Check API permissions.");
    } else if (httpResponseCode == 404) {
        LOG_ERROR("API", "Custom headers POST API request failed - Not Found (404). Check URL: %s", urlForLog(url).c_str());
    } else {
        LOG_WARNING("API", "Custom headers POST API request failed with code: %d", httpResponseCode);
    }

    httpClient->end();
    wifiClient->stop();  // Close SSL socket and free mbedtls memory
    esp_task_wdt_reset();

    return false;
}

// Utility functions (not part of singleton)
String replaceTemplate(String templateStr, const String &placeholder, const String &value) {
    String marker = "{{" + placeholder + "}}";
    templateStr.replace(marker, value);
    return templateStr;
}

// Reverses by UTF-8 code point, so multi-byte letters (e, with acute accent etc.)
// keep their bytes in order and stay valid.
String reverseString(const String &str) {
    String reversed = "";
    reversed.reserve(str.length());
    int end = str.length();
    for (int i = end - 1; i >= 0; i--) {
        // A continuation byte is 10xxxxxx; keep walking back to the lead byte
        if ((static_cast<uint8_t>(str[i]) & 0xC0) == 0x80 && i > 0) {
            continue;
        }
        for (int j = i; j < end; j++) {
            reversed += str[j];
        }
        end = i;
    }
    return reversed;
}
