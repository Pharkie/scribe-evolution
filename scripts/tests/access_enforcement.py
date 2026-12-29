"""Host test: the board really applies its access keys.

access_keys.cpp checks the policy. This runs requests through the firmware's own
guardedHandler, handleConfigPost, /api/access handlers and the code that loads
and saves the key records, with only the web server, NVS and hash faked. Taking
the identifyCaller or checkClientSettings call out makes it fail.

Needs ArduinoJson: see firmware_source.py."""
from pathlib import Path
import tempfile
from firmware_source import between, repo, run

# Only what the compiled source uses. String is Arduino's, on std::string.
arduino = r'''
#pragma once
#include <strings.h>
#include <cstdint>
#include <cstring>
#include <string>
struct String : std::string {
    String(const char *text = "") : std::string(text ? text : "") {}
    String(const std::string &text) : std::string(text) {}
    explicit String(int value) : std::string(std::to_string(value)) {}
    explicit String(unsigned value) : std::string(std::to_string(value)) {}
    void toLowerCase() { for (char &c : *this) c = static_cast<char>(tolower(c)); }
    bool startsWith(const char *text) const { return rfind(text, 0) == 0; }
    bool equalsIgnoreCase(const String &other) const { return strcasecmp(c_str(), other.c_str()) == 0; }
    // For serializeJson
    size_t write(uint8_t c) { push_back(static_cast<char>(c)); return 1; }
    size_t write(const uint8_t *text, size_t n) { append(reinterpret_cast<const char *>(text), n); return n; }
};
inline String operator+(const String &a, const String &b) { return String(static_cast<const std::string &>(a) + static_cast<const std::string &>(b)); }
inline String operator+(const String &a, const char *b) { return a + String(b); }
inline String operator+(const char *a, const String &b) { return String(a) + b; }
'''

fakes = r'''
#include <Arduino.h>
#include <ArduinoJson.h>
#include <cassert>
#include <cstdio>
#include <functional>
#include <map>
#include <memory>
#include <vector>
#include "web/http_access.h"

template <class... Args> void logSink(const Args &...) {}
#define LOG_ERROR(tag, format, ...) logSink(tag, format, ##__VA_ARGS__)
#define LOG_WARNING(tag, format, ...) logSink(tag, format, ##__VA_ARGS__)
#define LOG_NOTICE(tag, format, ...) logSink(tag, format, ##__VA_ARGS__)

enum Method { HTTP_GET = 1, HTTP_POST = 2 };
struct Header { String text; const String &value() const { return text; } };
struct IPAddress {
    uint32_t ip;
    IPAddress(uint32_t ip) : ip(ip) {}
    operator uint32_t() const { return ip; }
    String toString() const { return String(static_cast<unsigned>(ip)); }
};
struct Client { IPAddress remoteIP() const { return 7; } };
struct AsyncWebServerResponse { int status; String text; void addHeader(const char *, const char *) {} };
struct AsyncWebServerRequest {
    Method verb;
    String path, body;
    std::map<std::string, Header> headers;
    void *_tempObject = nullptr;
    int status = 0; // 0: not answered
    String answer;
    Client from;
    AsyncWebServerResponse response;
    Method method() const { return verb; }
    String url() const { return path; }
    Client *client() { return &from; }
    bool hasHeader(const char *name) const { return headers.count(name) != 0; }
    const Header *getHeader(const char *name) const { return &headers.at(name); }
    size_t contentLength() const { return body.size(); }
    String contentType() const { return "application/json"; }
    void send(int code, const char * = "", const String &text = "") { assert(!status); status = code; answer = text; }
    AsyncWebServerResponse *beginResponse(int code, const char *, const String &text) { response = {code, text}; return &response; }
    void send(AsyncWebServerResponse *reply) { send(reply->status, "", reply->text); }
};

constexpr const char *requestGuardHeaderName = "X-Scribe-Request", *requestGuardHeaderValue = "1";
constexpr const char *accessKeyHeaderName = "X-Scribe-Key";
constexpr const char *pageClientHeaderName = "X-Scribe-Client", *pageClientHeaderValue = "page";
constexpr int maxJsonPayloadSize = 8192, numHardwareButtons = 4;

struct RuntimeConfig {
    char settingsRevision[17] = "0123456789abcdef";
    bool accessKeysRequired = false;
    AccessClient accessClients[accessClientMax];
    String timezone = "Europe/London";
    bool mqttEnabled = true;
    String mqttServer = "broker.example", mqttUsername = "user", mqttPassword = "secret";
    int mqttPort = 8883;
    String wifiSSID = "home", wifiPassword = "secret";
    int maxCharacters = 1000, ledBrightness = 10;
    String buttonShortActions[4], buttonLongActions[4], buttonShortMqttTopics[4], buttonLongMqttTopics[4];
    String buttonShortLedEffects[4], buttonLongLedEffects[4];
};
static RuntimeConfig live;
static const RuntimeConfig &getRuntimeConfig() { return live; }
struct ConfigScope { ConfigScope() {} };
static bool setupMode = false;
static bool isAPMode() { return setupMode; }
static bool isAllowedHost(AsyncWebServerRequest *) { return true; }
static bool isSameOriginRequest(AsyncWebServerRequest *) { return true; }
static void setRateLimitClient(IPAddress) {}
static bool isRateLimited() { return false; }
static void sendRateLimitResponse(AsyncWebServerRequest *) { assert(false); }
static String getRequestBody(AsyncWebServerRequest *request) { return request->body; }
static void sendErrorResponse(AsyncWebServerRequest *request, int code, const String &message) { request->send(code, "", message); }
struct ValidationResult { bool valid; String message; ValidationResult(bool v, const String &m) : valid(v), message(m) {} };
static void sendValidationError(AsyncWebServerRequest *request, const ValidationResult &result) { request->send(400, "", result.message); }
static uint32_t millis() { return 5000; }
static void yield() {}
static size_t copyText(char *to, const char *from, size_t size) { std::snprintf(to, size, "%s", from); return std::strlen(from); }
#define strlcpy copyText
static String getPrinterId() { return "id"; }
static String getLocalPrinterName() { return "Desk"; }
static String getFirmwareVersion() { return "1"; }
struct DiscoveredPrinter { String status, printerId, name; };
static std::vector<DiscoveredPrinter> getDiscoveredPrinters() { return {}; }
struct MqttTopics { static String buildPrintTopic(const String &name) { return name; } };
// Not SHA-256: the test only needs a different answer for each key
static int mbedtls_sha256_ret(const uint8_t *text, size_t length, uint8_t *out, int) {
    for (size_t i = 0; i < 32; ++i) out[i] = static_cast<uint8_t>(text[length - 1 - i] + 1);
    return 0;
}

// NVS, with the pinned core's calls
static std::map<std::string, String> nvs;
static int nvsWrites = 0;
struct Preferences {
    bool isKey(const char *key) { return nvs.count(key) != 0; }
    String getString(const char *key, const String &fallback = "") { return isKey(key) ? nvs[key] : fallback; }
    size_t putString(const char *key, const String &value) { ++nvsWrites; nvs[key] = value; return value.size(); }
    bool getBool(const char *key, bool fallback) { return isKey(key) ? nvs[key] == "1" : fallback; }
    size_t putBool(const char *key, bool value) { nvs[key] = value ? "1" : "0"; return 1; }
    bool remove(const char *key) { ++nvsWrites; return nvs.erase(key) != 0; }
};
static const char *NVS_ACCESS_REQUIRED = "access_required";
#define NVS_ACCESS_KEY_PREFIX String("access_key")
constexpr bool defaultAccessKeysRequired = false;
static bool getNVSBool(Preferences &prefs, const char *key, bool fallback) { return prefs.getBool(key, fallback); }

static void loadRecords(RuntimeConfig &config) {
    Preferences prefs;
@LOAD@
}
static bool saveRecords(const RuntimeConfig &config) {
    Preferences prefs;
    int keysWritten = 0, keysFailed = 0;
@MACROS@
@SAVE@
    (void)keysWritten;
    return keysFailed == 0;
}
static void restart() { live = RuntimeConfig(); loadRecords(live); }

using ConfigMutator = std::function<bool(RuntimeConfig &, String &)>;
static std::vector<String> applied; // Settings that reached the registry
static bool processConfigField(const char *path, JsonVariant value, RuntimeConfig &config, String &) {
    applied.push_back(path);
    if (String(path) == "access.keysRequired") config.accessKeysRequired = value.as<bool>();
    if (String(path) == "leds.brightness") config.ledBrightness = value.as<int>();
    return true;
}
@WALK@
struct ConfigManager {
    static ConfigManager &instance() { static ConfigManager only; return only; }
    int update(const ConfigMutator &change, String &error) {
        RuntimeConfig next = live;
        if (!change(next, error)) return 400;
        assert(saveRecords(next));
        live = next;
        return 200;
    }
    static bool applyJsonToConfig(RuntimeConfig &config, JsonObject changes, String &error) {
        return processJsonObject("", changes, config, error);
    }
    int applyConfigChanges(JsonObject changes, String &error, const char *) {
        return update([&](RuntimeConfig &config, String &refused) { return applyJsonToConfig(config, changes, refused); }, error);
    }
};
'''

tests = r'''
static bool ran; // The handler was reached
struct Reply { int status; bool ran; String text; };
static Reply call(Method method, const char *path, const char *key, const char *body = "", bool page = false,
                  void (*handler)(AsyncWebServerRequest *) = nullptr) {
    AsyncWebServerRequest request;
    request.verb = method;
    request.path = path;
    request.body = body;
    request.headers["X-Scribe-Request"].text = "1";
    if (key) request.headers["X-Scribe-Key"].text = key;
    if (page) request.headers["X-Scribe-Client"].text = "page";
    ran = false;
    guardedHandler(&request, [handler](AsyncWebServerRequest *inner) {
        ran = true;
        if (handler) handler(inner);
        else inner->send(200);
    });
    assert(request.status != 0);
    return {request.status, ran, request.answer};
}
static int failures = 0;
static void expect(const char *what, const Reply &reply, int status, bool reached) {
    if (reply.status == status && reply.ran == reached) return;
    std::printf("%s: %d%s, expected %d%s\n", what, reply.status, reply.ran ? " (ran)" : "", status, reached ? " (ran)" : "");
    ++failures;
}
#define A "scr_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
#define B "scr_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
#define C "scr_cccccccccccccccccccccccccccccccc"
#define REVISION R"("ifSettingsRevision":"0123456789abcdef")"

static Reply manage(const char *action, const char *body) {
    const std::string path = std::string("/api/access/") + action;
    return call(HTTP_POST, path.c_str(), nullptr, body, true, std::strcmp(action, "create") == 0 ? handleAccessCreate :
                std::strcmp(action, "grants") == 0 ? handleAccessGrants : handleAccessRevoke);
}
static Reply save(const char *key, const char *body, bool page = false) {
    applied.clear();
    return call(HTTP_POST, "/api/config", key, body, page, handleConfigPost);
}

static void requests() {
    expect("off, no key", call(HTTP_GET, "/api/memos", nullptr), 200, true);
    expect("create", manage("create", R"({"name":"Printer","key":")" A R"(","grants":["local"]})"), 200, true);
    expect("create", manage("create", R"({"name":"Lights","key":")" B R"(","grants":["settings","buttons"]})"), 200, true);
    for (bool required : {false, true}) {
        live.accessKeysRequired = required;
        expect("granted", call(HTTP_POST, "/api/print-local", A), 200, true);
        expect("not granted", call(HTTP_GET, "/api/memos", A), 403, false);
        expect("unknown key", call(HTTP_POST, "/api/print-local", C), 401, false);
        expect("malformed key", call(HTTP_POST, "/api/print-local", ""), 401, false);
        expect("key calling itself a page", call(HTTP_GET, "/api/memos", A, "", true), 403, false);
        expect("keys, no key", call(HTTP_GET, "/api/access", nullptr), 403, false);
        expect("key granting itself more", call(HTTP_POST, "/api/access/grants", A), 403, false);
        expect("page", call(HTTP_GET, "/api/memos", nullptr, "", true), 200, true);
        expect("no key", call(HTTP_GET, "/api/memos", nullptr), required ? 401 : 200, !required);
        setupMode = true;
        expect("setup mode", call(HTTP_GET, "/api/setup", nullptr), 200, true);
        setupMode = false;
    }
    live.accessKeysRequired = false;

    expect("wider", manage("grants", R"({"name":"printer","grants":["local","memos"]})"), 200, true);
    expect("now granted", call(HTTP_GET, "/api/memos", A), 200, true);
    expect("revoke", manage("revoke", R"({"name":"Printer"})"), 200, true);
    expect("revoked", call(HTTP_POST, "/api/print-local", A), 401, false);
    restart();
    expect("revoked, after a restart", call(HTTP_POST, "/api/print-local", A), 401, false);
    expect("the other key, after a restart", call(HTTP_GET, "/api/config", B), 200, true);
}

static void settings() {
    live.buttonShortMqttTopics[1] = "elsewhere";
    expect("granted setting", save(B, "{" REVISION R"(,"leds":{"brightness":20}})"), 200, true);
    assert(live.ledBrightness == 20);
    expect("granted binding", save(B, "{" REVISION R"(,"buttons":{"button1":{"shortAction":"JOKE"}}})"), 200, true);
    const struct { const char *what; int status; const char *body; } refused[] = {
        {"no revision", 400, R"({"leds":{"brightness":30}})"},
        {"stale revision", 409, R"({"ifSettingsRevision":"ffffffffffffffff","leds":{"brightness":30}})"},
        {"another setting", 403, "{" REVISION R"(,"mqtt":{"server":"other.example","password":"x"}})"},
        {"one of two", 403, "{" REVISION R"(,"leds":{"brightness":30},"device":{"owner":"x"}})"},
        {"the switch", 403, "{" REVISION R"(,"access":{"keysRequired":true}})"},
        {"an MQTT press", 403, "{" REVISION R"(,"buttons":{"button2":{"shortAction":"JOKE"}}})"},
        {"a topic", 403, "{" REVISION R"(,"buttons":{"button1":{"shortMqttTopic":"x"}}})"},
        {"a flat name", 400, "{" REVISION R"(,"device.owner":"x"})"},
        {"a hidden name", 400, "{" REVISION R"(,"leds":{"brightness\u0000x":30}})"},
    };
    for (const auto &item : refused) {
        expect(item.what, save(B, item.body), item.status, true);
        if (!applied.empty()) { std::printf("%s: reached the settings\n", item.what); ++failures; }
    }
    assert(live.ledBrightness == 20 && !live.accessKeysRequired);

    expect("script turning it on", save(nullptr, R"({"access":{"keysRequired":true}})"), 403, true);
    assert(!live.accessKeysRequired);
    expect("page turning it on", save(nullptr, R"({"access":{"keysRequired":true}})", true), 200, true);
    assert(live.accessKeysRequired);
    restart();
    expect("no key, after a restart", save(nullptr, R"({"access":{"keysRequired":false}})"), 401, false);
    expect("owner turning it off", save(nullptr, R"({"access":{"keysRequired":false}})", true), 200, true);
    assert(!live.accessKeysRequired);
}

// The sent-slip list holds the start of messages; only the page marks it seen
static void sentSlips() {
    expect("create", manage("create", R"({"name":"Reader","key":")" C R"(","grants":["queue"]})"), 200, true);
    for (bool required : {false, true}) {
        live.accessKeysRequired = required;
        expect("slips with queue", call(HTTP_GET, "/api/sent-slips", C), 200, true);
        expect("slips without queue", call(HTTP_GET, "/api/sent-slips", B), 403, false);
        expect("seen, key with queue", call(HTTP_POST, "/api/sent-slips/seen", C), 403, false);
        expect("seen, key without", call(HTTP_POST, "/api/sent-slips/seen", B), 403, false);
        expect("slips, page", call(HTTP_GET, "/api/sent-slips", nullptr, "", true), 200, true);
        expect("seen, page", call(HTTP_POST, "/api/sent-slips/seen", nullptr, "", true), 200, true);
    }
    live.accessKeysRequired = false;
    expect("revoke", manage("revoke", R"({"name":"Reader"})"), 200, true);
}

static void damagedRecord() {
    expect("create", manage("create", R"({"name":"Hurt","key":")" A R"(","grants":["local"]})"), 200, true);
    const std::string slot = "access_key" + std::to_string(AccessKeys::findName(live.accessClients, "Hurt") + 1);
    const String good = nvs.at(slot);
    String bad = good;
    bad[10] = '~';
    nvs[slot] = bad;
    restart();
    expect("damaged", call(HTTP_POST, "/api/print-local", A), 401, false);
    expect("the other key", call(HTTP_GET, "/api/config", B), 200, true);
    nvsWrites = 0;
    expect("an unrelated save", save(nullptr, R"({"leds":{"brightness":40}})", true), 200, true);
    assert(nvs.at(slot) == bad && nvsWrites == 0);

    // It is listed, holds its slot and cannot be given grants
    const Reply list = call(HTTP_GET, "/api/access", nullptr, "", true, handleAccessGet);
    const String name = "Damaged key " + String(slot.substr(10));
    assert(list.text.find("\"name\":\"" + name + "\",\"damaged\":true,\"grants\":[]") != std::string::npos);
    expect("a new key", manage("create", R"({"name":"New","key":")" C R"(","grants":[]})"), 200, true);
    assert(nvs.at(slot) == bad);
    expect("grants", manage("grants", ("{\"name\":\"" + name + "\",\"grants\":[\"local\"]}").c_str()), 400, true);
    assert(nvs.at(slot) == bad);

    // A record that reads again works again
    nvs[slot] = good;
    restart();
    expect("read again", call(HTTP_POST, "/api/print-local", A), 200, true);
    nvs[slot] = bad;
    restart();
    expect("revoke it", manage("revoke", ("{\"name\":\"" + name + "\"}").c_str()), 200, true);
    assert(nvs.count(slot) == 0);
}

int main() {
    using namespace HttpAccess;
    assert(refusal(Verdict::Allow).status == 0 && refusal(Verdict::UnknownKey).status == 401 &&
           refusal(Verdict::KeyRequired).status == 401 && refusal(Verdict::MissingGrant).status == 403 &&
           refusal(Verdict::PageOnly).status == 403 && refusal(static_cast<Verdict>(99)).status == 403);
    requests();
    settings();
    sentSlips();
    damagedRecord();
    return failures ? 1 : 0;
}
'''

loader = "src/core/config_loader.cpp"
handlers = "src/web/api_config_handlers.cpp"
source = (fakes
          .replace("@LOAD@", between(loader, "    // Load access keys.", "    prefs.end();"))
          .replace("@MACROS@", between(loader, "    #define WRITE_IF_CHANGED_STRING", "    #define WRITE_IF_CHANGED_INT")
                   + between(loader, "    #define WRITE_IF_CHANGED_BOOL", "    // Save device configuration"))
          .replace("@SAVE@", between(loader, "    // Save access keys", "    #undef WRITE_IF_CHANGED_STRING"))
          .replace("@WALK@", between("src/web/config_field_registry.cpp", "static bool joinPath", None))
          + between("src/web/api_access_handlers.h", "struct RequestCaller", "const RequestCaller &currentCaller")
          + between("src/web/api_access_handlers.cpp", "// All of this file's state", None)
          + between("src/web/request_guard.cpp", "void releaseRequestBody", None)
          # handleConfigPost up to the save; after it come only MQTT and WiFi restarts
          + between(handlers, "// Secret fields:", "void handleConfigPost")
          + between(handlers, "void handleConfigPost", "    const RuntimeConfig &newConfig").replace(
              "extern String getRequestBody(AsyncWebServerRequest * request);", "")
          + "    request->send(200);\n}\n" + tests)

with tempfile.TemporaryDirectory() as temp:
    (Path(temp) / "Arduino.h").write_text(arduino)
    # Unused: locals handleConfigPost needs only after the save, where the piece ends
    run("enforcement", source, Path(temp), "-Wno-unused-variable", "-fsanitize=address,undefined",
        "-I", str(repo / "src"), "-I", temp)
print("Access enforcement checks passed")
