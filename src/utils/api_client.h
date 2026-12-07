// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_CLIENT_H
#define API_CLIENT_H

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>

// Forward declarations (keep includes in .cpp)
class WiFiClientSecure;
class HTTPClient;

// How long one call may take. ORDINARY (joke, quote, quiz, news): a
// apiReadTimeoutMs read timeout and maxRetries attempts. AI (the providers and
// the key test): aiReadTimeoutMs and aiMaxAttempts. Every attempt is also
// bounded by apiConnectTimeoutMs and apiHandshakeTimeoutSeconds, and no
// attempt starts that could end past apiRequestDeadlineMs.
enum class ApiProfile : uint8_t
{
    ORDINARY,
    AI
};

/**
 * @brief The one HTTPS client for external APIs (CA-bundle verified)
 *
 * Runs only on the worker task (src/core/worker.h): every public call made
 * from any other task is refused with a LOG_ERROR naming that task, and
 * returns "". A TLS handshake or an AI reply can take longer than the 8 s
 * watchdog that loop and async_tcp are on. The mutex stays as a second guard.
 *
 * Every call returns the response body, or "" on failure (logged).
 */
class APIClient
{
public:
    static APIClient& instance();

    /** Create the mutex and the clients. Call once in setup(). */
    void begin();

    /** GET url */
    String fetchFromAPI(const String &url, const String &userAgent, ApiProfile profile);

    /**
     * @brief GET url, keeping the body only up to the end of the maxMarkers-th
     * endMarker; the rest is never read (the news feed: its first items only)
     */
    String fetchFromAPIUntil(const String &url, const String &userAgent, ApiProfile profile,
                             const char *endMarker, int maxMarkers);

    /** GET url with "Authorization: <bearerToken>" (the "Bearer " prefix included) */
    String fetchFromAPIWithBearer(const String &url, const String &bearerToken, const String &userAgent, ApiProfile profile);

    /** POST a JSON payload with "Authorization: <bearerToken>" */
    String postToAPIWithBearer(const String &url, const String &bearerToken, const String &jsonPayload, const String &userAgent, ApiProfile profile);

    /** POST a JSON payload with extra headers (name, value pairs) */
    String postToAPIWithCustomHeaders(const String &url, const String &jsonPayload, const String &userAgent, const char *headers[][2], int headerCount, ApiProfile profile);

    /** GET url with extra headers (name, value pairs), for key-in-header APIs */
    String fetchFromAPIWithCustomHeaders(const String &url, const String &userAgent, const char *headers[][2], int headerCount, ApiProfile profile);

private:
    APIClient() = default;
    ~APIClient() = default;
    APIClient(const APIClient&) = delete;
    APIClient& operator=(const APIClient&) = delete;

    // One request: what every public call sends
    struct Request
    {
        const String &url;
        const String &userAgent;
        const String *jsonPayload; // nullptr: GET; else POST with this body
        const char *(*headers)[2];
        int headerCount;
        ApiProfile profile;
        const char *endMarker; // nullptr: read the whole body
        int maxMarkers;
    };

    // Checks (worker, begun, WiFi), lock, attempts within the deadline
    String request(const char *call, const Request &req);
    // One attempt (mutex held)
    bool performSingleRequest(const Request &req, String &result);

    SemaphoreHandle_t mutex = nullptr;
    WiFiClientSecure* wifiClient = nullptr;
    HTTPClient* httpClient = nullptr;
    bool initialized = false;
};

inline String fetchFromAPI(const String &url, const String &userAgent, ApiProfile profile) {
    return APIClient::instance().fetchFromAPI(url, userAgent, profile);
}

inline String fetchFromAPIWithBearer(const String &url, const String &bearerToken, const String &userAgent, ApiProfile profile) {
    return APIClient::instance().fetchFromAPIWithBearer(url, bearerToken, userAgent, profile);
}

inline String postToAPIWithBearer(const String &url, const String &bearerToken, const String &jsonPayload, const String &userAgent, ApiProfile profile) {
    return APIClient::instance().postToAPIWithBearer(url, bearerToken, jsonPayload, userAgent, profile);
}

/**
 * @brief Reverse a string (utility function for answer obfuscation)
 * @param str String to reverse
 * @return Reversed string
 */
String reverseString(const String &str);

#endif // API_CLIENT_H
