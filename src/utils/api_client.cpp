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
#include <functional>

// CA bundle embedded by board_build.embed_files (built by src/certs/make_ca_bundle.py)
extern const uint8_t caBundleStart[] asm("_binary_src_certs_x509_crt_bundle_bin_start");

// URL without its query string, so a key passed in a URL never reaches a log
static String urlForLog(const String &url) {
    int q = url.indexOf('?');
    return q < 0 ? url : url.substring(0, q);
}

// Keeps a response body up to the end of the maxMarkers-th endMarker, then
// refuses more bytes: readBody() stops once reachedCap() is true, so the rest
// of the body is never read or held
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
// the reply. The reply is bounded in two ways: no byte for readTimeoutMs ends
// it (headers and body alike), and readBody() ends the attempt when it has run
// this long since it began, so a server that trickles bytes cannot hold it.
// (HTTPClient's own body read has no timeout, which is why readBody() exists.)
static uint32_t attemptBoundMs(ApiProfile profile)
{
    return apiDnsWorstMs + (uint32_t)apiConnectTimeoutMs + apiHandshakeTimeoutSeconds * 1000UL + readTimeoutMs(profile);
}

enum class BodyEnd
{
    Done,       // whole body read, or the sink stopped the read (success)
    Stalled,    // no byte for the read timeout
    Deadline,   // the attempt ran out of its bound
    Closed,     // server closed before the announced length or the chunk framing was complete
    BadFraming, // chunk header not understood
    NoMemory    // buffer or String could not grow
};

static const char *bodyEndText(BodyEnd end)
{
    switch (end)
    {
    case BodyEnd::Stalled: return "stalled";
    case BodyEnd::Deadline: return "attempt bound reached";
    case BodyEnd::Closed: return "connection closed early";
    case BodyEnd::BadFraming: return "bad chunk framing";
    case BodyEnd::NoMemory: return "out of memory";
    default: return "done";
    }
}

// Reads a response body from the connection, which HTTPClient::getString()
// and writeToStream() cannot do safely: their loop (writeToStreamDataBlock)
// waits for bytes with no timeout while the socket stays open. This one ends
// when no byte arrives for stallMs, or when boundMs have passed since
// attemptStart. Framing as HTTPClient reads it: Content-Length when
// contentLength >= 0, chunked when chunked, else until the server closes.
// consume() takes each piece: More, Stop (enough read: success) or Failed.
enum class Feed { More, Stop, Failed };

// client is null when HTTPClient reports the connection already closed (the
// server sent its headers and closed with nothing buffered): then the framing
// decides, as for any close.
static BodyEnd readBody(WiFiClient *client, int contentLength, bool chunked, uint32_t stallMs,
                        unsigned long attemptStart, uint32_t boundMs,
                        const std::function<Feed(const uint8_t *, size_t)> &consume, size_t &total)
{
    if (client == nullptr)
    {
        bool bodyExpected = chunked || contentLength > 0;
        return bodyExpected ? BodyEnd::Closed : BodyEnd::Done;
    }

    const size_t bufSize = 1460; // HTTP_TCP_BUFFER_SIZE
    uint8_t *buf = (uint8_t *)malloc(bufSize);
    if (buf == nullptr)
    {
        return BodyEnd::NoMemory;
    }

    unsigned long lastByte = millis();
    BodyEnd end = BodyEnd::Done;

    // Up to max bytes into dst: the count (> 0), 0 when the server closed,
    // -1 after setting end to Stalled or Deadline
    auto readSome = [&](uint8_t *dst, size_t max) -> int {
        for (;;)
        {
            int avail = client->available();
            if (avail > 0)
            {
                int n = client->read(dst, min((size_t)avail, max));
                if (n > 0)
                {
                    lastByte = millis();
                    return n;
                }
            }
            else if (!client->connected())
            {
                return 0;
            }
            unsigned long now = millis();
            if (now - attemptStart >= boundMs)
            {
                end = BodyEnd::Deadline;
                return -1;
            }
            if (now - lastByte >= stallMs)
            {
                end = BodyEnd::Stalled;
                return -1;
            }
            delay(1);
        }
    };

    // Hands on exactly want bytes (want < 0: until the server closes).
    // True to go on; false with end set (Done when the sink stopped it)
    auto readExact = [&](int want) -> bool {
        int left = want;
        while (left != 0)
        {
            int n = readSome(buf, left < 0 ? bufSize : min((size_t)left, bufSize));
            if (n < 0)
            {
                return false;
            }
            if (n == 0)
            {
                end = want < 0 ? BodyEnd::Done : BodyEnd::Closed;
                return false;
            }
            total += n;
            if (left > 0)
            {
                left -= n;
            }
            Feed fed = consume(buf, n);
            if (fed != Feed::More)
            {
                end = fed == Feed::Stop ? BodyEnd::Done : BodyEnd::NoMemory;
                return false;
            }
        }
        return true;
    };

    // One chunk-header line (hex size, optional extension) as its size;
    // -1 with end set on a stall, a close or a line that is not a size
    auto readChunkSize = [&]() -> long {
        char line[17];
        size_t lineLen = 0;
        for (;;)
        {
            uint8_t c;
            int n = readSome(&c, 1);
            if (n < 0)
            {
                return -1;
            }
            if (n == 0)
            {
                end = BodyEnd::Closed;
                return -1;
            }
            if (c == '\n')
            {
                break;
            }
            if (c != '\r')
            {
                if (lineLen >= sizeof(line) - 1)
                {
                    end = BodyEnd::BadFraming;
                    return -1;
                }
                line[lineLen++] = (char)c;
            }
        }
        line[lineLen] = '\0';
        char *numEnd = nullptr;
        unsigned long size = strtoul(line, &numEnd, 16);
        if (numEnd == line || size > 0x7FFFFFFF)
        {
            end = BodyEnd::BadFraming;
            return -1;
        }
        return (long)size;
    };

    if (!chunked)
    {
        readExact(contentLength);
    }
    else
    {
        for (;;)
        {
            long chunkLen = readChunkSize();
            if (chunkLen < 0)
            {
                break;
            }
            if (chunkLen == 0)
            {
                break; // Last chunk; the trailer is not read, as HTTPClient does not
            }
            if (!readExact((int)chunkLen))
            {
                break;
            }
            // CRLF after the chunk data
            uint8_t crlf[2];
            bool framed = true;
            for (int i = 0; i < 2 && framed; i++)
            {
                int n = readSome(&crlf[i], 1);
                if (n < 0)
                {
                    framed = false;
                }
                else if (n == 0)
                {
                    end = BodyEnd::Closed;
                    framed = false;
                }
                else if (crlf[i] != (i == 0 ? '\r' : '\n'))
                {
                    end = BodyEnd::BadFraming;
                    framed = false;
                }
            }
            if (!framed)
            {
                break;
            }
        }
    }
    free(buf);
    return end;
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
    // The attempt's clock: readBody() ends the attempt at attemptBoundMs from here
    unsigned long start = millis();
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
    // readBody() needs the framing, and HTTPClient keeps it private
    const char *collected[] = {"Transfer-Encoding"};
    httpClient->collectHeaders(collected, 1);

    int code = req.jsonPayload != nullptr ? httpClient->POST(*req.jsonPayload) : httpClient->GET();

    bool ok = (code == 200);
    if (ok) {
        bool chunked = httpClient->header("Transfer-Encoding").equalsIgnoreCase("chunked");
        int contentLength = httpClient->getSize(); // -1 when the server sent none
        WiFiClient *stream = httpClient->getStreamPtr(); // Once: null (and a log line) when already closed
        size_t total = 0;
        BodyEnd end;
        if (req.endMarker != nullptr) {
            CappedBodySink sink(result, req.endMarker, req.maxMarkers);
            end = readBody(stream, contentLength, chunked, readTimeoutMs(req.profile),
                           start, attemptBoundMs(req.profile),
                           [&](const uint8_t *data, size_t n) {
                               sink.write(data, n);
                               return sink.reachedCap() ? Feed::Stop : Feed::More; // The cap is success
                           }, total);
        } else {
            if (contentLength > 0) {
                result.reserve(contentLength);
            }
            end = readBody(stream, contentLength, chunked, readTimeoutMs(req.profile),
                           start, attemptBoundMs(req.profile),
                           [&](const uint8_t *data, size_t n) {
                               return result.concat(reinterpret_cast<const char *>(data), n) ? Feed::More : Feed::Failed;
                           }, total);
        }
        if (end != BodyEnd::Done) {
            LOG_WARNING("API", "%s %s: body read failed (%s) after %u bytes, %lu ms", method,
                        urlForLog(req.url).c_str(), bodyEndText(end), (unsigned)total, millis() - start);
            ok = false;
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
