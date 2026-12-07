// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "api_client.h"
#include "retry_utils.h"
#include "heap_utils.h"
#include <config/config.h>
#include <core/logging.h>
#include <core/ManagerLock.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <core/worker.h>

// CA bundle embedded by board_build.embed_files (built by src/certs/make_ca_bundle.py)
extern const uint8_t caBundleStart[] asm("_binary_src_certs_x509_crt_bundle_bin_start");

// URL without its query string, so a key passed in a URL never reaches a log
static String urlForLog(const String &url) {
    int q = url.indexOf('?');
    return q < 0 ? url : url.substring(0, q);
}

// Keeps a response body up to the end of the maxMarkers-th endMarker, then
// refuses more bytes: HTTPClient::writeToStream() stops at a refused write,
// so the rest of the body is never read or held
class CappedBodySink : public Stream
{
public:
    CappedBodySink(String &out, const char *marker, int maxMarkers)
        : out(out), marker(marker), markerLen(strlen(marker)), maxMarkers(maxMarkers) {}

    size_t write(uint8_t c) override { return write(&c, 1); }

    size_t write(const uint8_t *buffer, size_t size) override
    {
        if (capped)
        {
            return 0;
        }
        out.concat(reinterpret_cast<const char *>(buffer), size);
        int found;
        while ((found = out.indexOf(marker, scanFrom)) >= 0)
        {
            scanFrom = found + markerLen;
            if (++markers >= maxMarkers)
            {
                out.remove(scanFrom);
                capped = true;
                return size;
            }
        }
        // A marker may straddle two writes: look again from just before the end
        if (out.length() >= markerLen)
        {
            scanFrom = max(scanFrom, (int)(out.length() - markerLen + 1));
        }
        return size;
    }

    int available() override { return 0; }
    int read() override { return -1; }
    int peek() override { return -1; }
    void flush() override {}

    bool reachedCap() const { return capped; }

private:
    String &out;
    const char *marker;
    unsigned int markerLen;
    int maxMarkers;
    int markers = 0;
    int scanFrom = 0;
    bool capped = false;
};

static uint16_t readTimeoutMs(ApiProfile profile)
{
    return profile == ApiProfile::AI ? aiReadTimeoutMs : apiReadTimeoutMs;
}

static int maxAttempts(ApiProfile profile)
{
    return profile == ApiProfile::AI ? aiMaxAttempts : maxRetries;
}

// The longest one attempt can take: DNS, TCP connect, TLS handshake, then
// waiting for the reply
static uint32_t attemptBoundMs(ApiProfile profile)
{
    return apiDnsWorstMs + (uint32_t)apiConnectTimeoutMs + apiHandshakeTimeoutSeconds * 1000UL + readTimeoutMs(profile);
}

APIClient& APIClient::instance() {
    static APIClient instance;
    return instance;
}

void APIClient::begin() {
    if (initialized) {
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
    // Seconds (the core multiplies by 1000); kept across stop()
    wifiClient->setHandshakeTimeout(apiHandshakeTimeoutSeconds);

    httpClient = new HTTPClient();
    if (httpClient == nullptr) {
        LOG_ERROR("API", "Failed to allocate HTTPClient!");
        return;
    }
    httpClient->setConnectTimeout(apiConnectTimeoutMs);

    initialized = true;
}

String APIClient::fetchFromAPI(const String &url, const String &userAgent, ApiProfile profile) {
    return request("GET", {url, userAgent, nullptr, nullptr, 0, profile, nullptr, 0});
}

String APIClient::fetchFromAPIUntil(const String &url, const String &userAgent, ApiProfile profile,
                                    const char *endMarker, int maxMarkers) {
    return request("GET", {url, userAgent, nullptr, nullptr, 0, profile, endMarker, maxMarkers});
}

String APIClient::fetchFromAPIWithBearer(const String &url, const String &bearerToken, const String &userAgent, ApiProfile profile) {
    const char *headers[][2] = {{"Authorization", bearerToken.c_str()}};
    return request("GET", {url, userAgent, nullptr, headers, 1, profile, nullptr, 0});
}

String APIClient::postToAPIWithBearer(const String &url, const String &bearerToken, const String &jsonPayload, const String &userAgent, ApiProfile profile) {
    const char *headers[][2] = {{"Authorization", bearerToken.c_str()}};
    return request("POST", {url, userAgent, &jsonPayload, headers, 1, profile, nullptr, 0});
}

String APIClient::postToAPIWithCustomHeaders(const String &url, const String &jsonPayload, const String &userAgent, const char *headers[][2], int headerCount, ApiProfile profile) {
    return request("POST", {url, userAgent, &jsonPayload, headers, headerCount, profile, nullptr, 0});
}

String APIClient::fetchFromAPIWithCustomHeaders(const String &url, const String &userAgent, const char *headers[][2], int headerCount, ApiProfile profile) {
    return request("GET", {url, userAgent, nullptr, headers, headerCount, profile, nullptr, 0});
}

String APIClient::request(const char *method, const Request &req) {
    // Only the worker: loop and async_tcp are on the 8 s watchdog, and one
    // attempt can take attemptBoundMs
    if (xTaskGetCurrentTaskHandle() != workerTaskHandle()) {
        LOG_ERROR("API", "%s %s refused: called from task '%s', not the worker", method,
                  urlForLog(req.url).c_str(), pcTaskGetName(nullptr));
        return String();
    }

    if (!initialized) {
        LOG_ERROR("API", "APIClient not initialized - call begin() first!");
        return String();
    }

    if (WiFi.status() != WL_CONNECTED) {
        LOG_WARNING("API", "%s %s skipped: WiFi not connected", method, urlForLog(req.url).c_str());
        return String();
    }

    // Only the worker calls, so this never waits in practice
    ManagerLock lock(mutex, "API");
    if (!lock.isLocked()) {
        LOG_ERROR("API", "Failed to acquire HTTP mutex!");
        return String();
    }

    String result;
    bool success = retryWithBackoff([&]() -> bool {
        result = String();
        return performSingleRequest(req, result);
    }, maxAttempts(req.profile), -1, apiRequestDeadlineMs, attemptBoundMs(req.profile));

    if (!success) {
        return String();
    }
    return result; // Moved, not copied: the body can be tens of KB
}

// One attempt (mutex held)
bool APIClient::performSingleRequest(const Request &req, String &result) {
    // mbedTLS needs 16-32 KB contiguous for the handshake, plus buffers
    const size_t sslHandshakeMemory = 32768;
    const size_t safetyMargin = 8192;
    if (!checkContiguousHeap(sslHandshakeMemory, safetyMargin, "API", "SSL connection")) {
        return false;
    }

    const char *method = req.jsonPayload != nullptr ? "POST" : "GET";
    if (!httpClient->begin(*wifiClient, req.url)) {
        LOG_ERROR("API", "%s %s: could not begin the HTTPS connection", method, urlForLog(req.url).c_str());
        return false;
    }

    httpClient->addHeader("Accept", "application/json");
    if (req.jsonPayload != nullptr) {
        httpClient->addHeader("Content-Type", "application/json");
    }
    httpClient->addHeader("User-Agent", req.userAgent);
    for (int i = 0; i < req.headerCount; i++) {
        if (req.headers[i][0] != nullptr && req.headers[i][1] != nullptr) {
            httpClient->addHeader(req.headers[i][0], req.headers[i][1]);
        }
    }
    httpClient->setConnectTimeout(apiConnectTimeoutMs);
    httpClient->setTimeout(readTimeoutMs(req.profile));

    unsigned long start = millis();
    int code = req.jsonPayload != nullptr ? httpClient->POST(*req.jsonPayload) : httpClient->GET();

    bool ok = (code == 200);
    if (ok) {
        if (req.endMarker != nullptr) {
            CappedBodySink sink(result, req.endMarker, req.maxMarkers);
            int written = httpClient->writeToStream(&sink);
            // A refused write is how the sink stops the read: not an error
            if (!sink.reachedCap() && written < 0) {
                LOG_WARNING("API", "%s %s: body read failed: %s", method, urlForLog(req.url).c_str(),
                            HTTPClient::errorToString(written).c_str());
                ok = false;
            }
        } else {
            result = httpClient->getString();
        }
    } else if (code == 301 || code == 302) {
        String location = httpClient->getLocation();
        LOG_WARNING("API", "Unexpected redirect from %s to %s", urlForLog(req.url).c_str(),
                    urlForLog(location).c_str());
    } else if (code == 401 || code == 403) {
        LOG_ERROR("API", "%s %s refused (HTTP %d): check the API key", method, urlForLog(req.url).c_str(), code);
    } else if (code < 0) {
        LOG_WARNING("API", "%s %s failed after %lu ms: %s", method, urlForLog(req.url).c_str(),
                    millis() - start, HTTPClient::errorToString(code).c_str());
    } else {
        LOG_WARNING("API", "%s %s failed: HTTP %d", method, urlForLog(req.url).c_str(), code);
    }

    httpClient->end();
    wifiClient->stop(); // Close the socket and free mbedTLS memory
    return ok;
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
