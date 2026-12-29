# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Host test of the sent-slip list as the firmware fills it: the real
src/core/print_receipts.cpp over stand-ins for the broker, discovery, the clock
and the print history. The button's drops are checked with the real
sendButtonActionOverMqtt, cut out of src/hardware/hardware_buttons.cpp, with
receipts on and off. No board, broker or network.

Needs ArduinoJson: ARDUINOJSON_INCLUDE, or any .pio/libdeps after a build."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[2]


def arduinojson():
    if "ARDUINOJSON_INCLUDE" in os.environ:
        return os.environ["ARDUINOJSON_INCLUDE"]
    found = sorted(repo.glob(".pio/libdeps/*/ArduinoJson/src"))
    assert found, "ArduinoJson not found: run a build, or set ARDUINOJSON_INCLUDE"
    return str(found[0])


ARDUINO = r'''
#pragma once
#include <cstdint>
#include <cstring>
#include <string>
struct String {
    std::string s;
    String() {}
    String(const char *c) : s(c ? c : "") {}
    String &operator=(const char *c) { s = c ? c : ""; return *this; }
    const char *c_str() const { return s.c_str(); }
    unsigned int length() const { return s.size(); }
    bool isEmpty() const { return s.empty(); }
    bool concat(const char *c) { s += c; return true; }
    bool concat(const char *c, unsigned int n) { s.append(c, n); return true; }
    bool concat(char c) { s += c; return true; }
    int lastIndexOf(char c) const { auto p = s.rfind(c); return p == std::string::npos ? -1 : int(p); }
};
extern uint32_t fakeMillis;
inline uint32_t millis() { return fakeMillis; }
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(m) ((void)(m))
#define portEXIT_CRITICAL(m) ((void)(m))
'''

STUBS = {
    "mqtt_client.h": r'''
#pragma once
typedef void *esp_mqtt_client_handle_t;
struct esp_mqtt_event_t { char *data; int data_len; int msg_id; };
typedef esp_mqtt_event_t *esp_mqtt_event_handle_t;
inline int esp_mqtt_client_subscribe(esp_mqtt_client_handle_t, const char *, int) { static int id; return ++id; }
''',
    "esp_system.h": r'''
#pragma once
#include <cstddef>
inline void esp_fill_random(void *out, size_t n) {
    static unsigned calls;
    for (size_t i = 0; i < n; ++i) static_cast<unsigned char *>(out)[i] = i < 4 ? calls >> (8 * i) : 0;
    ++calls;
}
''',
    "mbedtls/sha256.h": r'''
#pragma once
#include <cstring>
inline int mbedtls_sha256_ret(const unsigned char *, size_t, unsigned char out[32], int) { memset(out, 0, 32); return 0; }
''',
    "utils/json_helpers.h": r'''
#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>
inline bool serializeWhole(const JsonDocument &doc, String &out) { serializeJson(doc, out); return true; }
''',
    "utils/time_utils.h": r'''
#pragma once
#include <Arduino.h>
extern const char *fakeClock;
inline bool isTimeSynced() { return fakeClock != nullptr; }
inline String getMemoTime() { return fakeClock; }
''',
    "web/print_tracking.h": r'''
#pragma once
inline bool trackedPrintId(int, char (&)[37]) { return false; }
''',
    "core/logging.h": r'''
#pragma once
#define LOG_ERROR(...) ((void)0)
#define LOG_WARNING(...) ((void)0)
#define LOG_NOTICE(...) ((void)0)
''',
    "core/mqtt_handler.h": r'''
#pragma once
#include <Arduino.h>
extern bool fakePublishes;
extern std::string lastPayload;
struct MQTTManager {
    static MQTTManager &instance() { static MQTTManager m; return m; }
    bool isConnected() { return true; }
    bool publishRawMessage(const String &, const String &payload) {
        lastPayload = payload.s;
        return fakePublishes;
    }
};
inline bool publishMQTTMessage(const String &, const String &, const String &) { return fakePublishes; }
''',
    "core/print_queue.h": r'''
#pragma once
#include <Arduino.h>
enum class PrintSource { MQTT };
inline bool enqueuePrint(const String &, PrintSource, int, bool *) { return true; }
inline bool printQueuePaused() { return false; }
''',
    "core/printer_discovery.h": r'''
#pragma once
#include <core/receipt_protocol.h>
#include <Arduino.h>
extern ReceiptProtocol::Peers peers;
inline String getPrinterId() { return "a1"; }
inline ReceiptProtocol::Route remoteRouteFor(const String &topic) {
    return peers.route(topic.c_str() + topic.lastIndexOf('/') + 1);
}
''',
    "core/worker.h": r'''
#pragma once
inline bool submitStatusJob() { return true; }
inline bool submitReceiptsJob() { return true; }
''',
    "config/config.h": r'''
#pragma once
static const unsigned long receiptSubmitIntervalMs = 250;
static const int receiptsPerJob = 4, maxReceiptBytes = 256, maxRemoteParameterLength = 100,
                 mqttMaxInboundPayloadBytes = 4096;
''',
}

TEST = r'''
#include <core/print_receipts.h>
#include <core/mqtt_handler.h>
#include <core/printer_discovery.h>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>

uint32_t fakeMillis;
const char *fakeClock = "19:05";
bool fakePublishes = true;
std::string lastPayload;
ReceiptProtocol::Peers peers;
using namespace ReceiptProtocol;

static SentSlip slips[capacity];
static uint32_t revision;
static int list() { return PrintReceipts::sentSlips(slips, revision); }
static const String study = "scribe-evolution/print/Study";

static void reply(const std::string &id, const char *state) {
    const std::string payload = "{\"id\":\"" + id + "\",\"senderId\":\"a1\",\"receiverId\":\"b2\",\"state\":\"" +
                                state + "\"}";
    PrintReceipts::onReceipt("b2", String(payload.c_str()));
}
static void online(bool isOnline) { peers.heard("b2", "Study", isOnline, 1, fakeMillis, 1000000); }

int main() {
    // Both subscriptions granted, so receipts can be heard
    PrintReceipts::subscribe(nullptr);
    char code = 0;
    for (int request = 1; request <= 2; ++request) {
        esp_mqtt_event_t event{&code, 1, request};
        PrintReceipts::onSubscribed(&event);
    }
    assert(PrintReceipts::ready());
    assert(list() == 0);

    // Refused as offline: recorded with the printer it was for
    online(false);
    assert(!PrintReceipts::send(study, "JOKE", "Knock knock", 0, 2));
    assert(list() == 1 && slips[0].state == State::Offline && slips[0].notSent);
    assert(std::strcmp(slips[0].to, "Study") == 0);
    assert(std::strcmp(slips[0].what, "Joke") == 0 && slips[0].button == 2);
    assert(std::strcmp(slips[0].sentAt, "19:05") == 0 && !slips[0].seen);

    // A button's slip that goes: listed, then held, then printed
    online(true);
    assert(PrintReceipts::send(study, "MESSAGE from Kitchen", "Tea is ready", 0, 3));
    assert(list() == 2 && slips[0].button == 3 && std::strcmp(slips[0].what, "Tea is ready") == 0);
    const std::string held = slips[0].id;
    assert(PrintReceipts::awaitingReceipt(held.c_str()));
    reply(held, "held");
    assert(list() == 2 && slips[0].state == State::Held && slips[0].waited);
    assert(!PrintReceipts::awaitingReceipt(held.c_str()));
    PrintReceipts::markSlipsSeen(revision);
    assert(list() == 2 && slips[0].seen && slips[1].seen);
    fakeClock = "19:20";
    reply(held, "sent");
    assert(list() == 2 && slips[0].state == State::Sent && slips[0].waited && !slips[0].seen);
    assert(std::strcmp(slips[0].endedAt, "19:20") == 0);

    // Unconfirmed, then printed; the web page is button 0
    assert(PrintReceipts::send(study, "QUOTE", "To be", 0, 0));
    fakeMillis += replyTimeoutMs;
    assert(list() == 3 && slips[0].state == State::Unconfirmed && slips[0].button == 0);
    reply(slips[0].id, "sent");
    assert(list() == 3 && slips[0].state == State::Sent && slips[0].waited);

    // The publish fails, and the heading is too long: listed as not sent
    fakePublishes = false;
    assert(!PrintReceipts::send(study, "RIDDLE", "x", 0, 1));
    assert(list() == 4 && slips[0].state == State::Failed && slips[0].notSent);
    fakePublishes = true;
    assert(!PrintReceipts::send(study, String(std::string(101, 'H').c_str()), "x", 0, 1));
    assert(list() == 5 && slips[0].notSent);

    // A button's content that could not be made
    PrintReceipts::notGenerated(study, "NEWS", 4);
    assert(list() == 6 && slips[0].state == State::Failed && slips[0].button == 4);
    assert(std::strcmp(slips[0].what, "News") == 0);

    // Time not set: no time shown, not a wrong one
    fakeClock = nullptr;
    PrintReceipts::notGenerated(study, "JOKE", 1);
    assert(list() == 7 && !*slips[0].sentAt);

    // 16 records, then the newest replace the oldest with nothing left to tell
    PrintReceipts::markSlipsSeen(revision);
    for (int i = 0; i < 20; ++i) {
        assert(PrintReceipts::send(study, "POKE", "", 0, 1));
        assert(list() > 0);
        reply(slips[0].id, "sent");
    }
    assert(list() == capacity && std::strcmp(slips[0].what, "Poke") == 0);
    std::puts("sent slips: ok");
}
'''

# The function is the last in its file, so everything from its definition on
def button_send():
    source = (repo / "src/hardware/hardware_buttons.cpp").read_text()
    start = source.rindex("static void sendButtonActionOverMqtt(")
    return source[start:]


BUTTON = r'''
#include <core/logging.h>
#include <core/print_receipts.h>
#include <core/mqtt_handler.h>
#include <core/printer_discovery.h>
#include <cassert>
#include <cstdio>
#include <cstring>

uint32_t fakeMillis;
const char *fakeClock = "19:05";
bool fakePublishes = true;
std::string lastPayload;
ReceiptProtocol::Peers peers;
using namespace ReceiptProtocol;
static constexpr bool mqttReceiptsEnabled = RECEIPTS;

enum class ContentActionType { UNKNOWN, JOKE };
static ContentActionType stringToActionType(const String &type) {
    return type.s == "JOKE" ? ContentActionType::JOKE : ContentActionType::UNKNOWN;
}
[[maybe_unused]] static String actionTypeToString(ContentActionType) { return "JOKE"; }
static const int WL_CONNECTED = 3;
static struct { int code; int status() { return code; } } WiFi;
static bool apMode, workQueueFree;
static bool isAPMode() { return apMode; }
static bool isSafeMode() { return false; }
static bool submitMqttJob(ContentActionType, const String &, uint8_t) { return workQueueFree; }
struct CRGB { enum Colour { Red }; };
static struct Leds { void startEffectCycles(const char *, int, CRGB::Colour) {} } leds;
static Leds &ledEffects() { return leds; }

#include "button_send.inc"

int main() {
    static SentSlip slips[capacity];
    uint32_t revision;
    const String study = "scribe-evolution/print/Study";
    const int expected = mqttReceiptsEnabled ? 1 : 0;

    // WiFi down (the broker session went with it), then setup mode: listed as not sent
    PrintReceipts::reset();
    WiFi.code = 0;
    workQueueFree = true;
    sendButtonActionOverMqtt(1, "JOKE", study);
    assert(PrintReceipts::sentSlips(slips, revision) == expected);
    WiFi.code = WL_CONNECTED;
    apMode = true;
    sendButtonActionOverMqtt(1, "JOKE", study);
    assert(PrintReceipts::sentSlips(slips, revision) == 2 * expected);

    // The work queue is full
    apMode = false;
    workQueueFree = false;
    sendButtonActionOverMqtt(2, "JOKE", study);
    assert(PrintReceipts::sentSlips(slips, revision) == 3 * expected);
    if (expected) {
        assert(slips[0].state == State::Failed && slips[0].notSent && slips[0].button == 3);
        assert(std::strcmp(slips[0].to, "Study") == 0 && std::strcmp(slips[0].what, "Joke") == 0);
        assert(slips[2].button == 2);
    }

    // Queued for the worker: the worker lists it, not the button
    workQueueFree = true;
    sendButtonActionOverMqtt(1, "JOKE", study);
    assert(PrintReceipts::sentSlips(slips, revision) == 3 * expected);
    std::printf("button drops, receipts %s: ok\n", mqttReceiptsEnabled ? "on" : "off");
}
'''


with tempfile.TemporaryDirectory() as temp:
    temp = Path(temp)
    (temp / "Arduino.h").write_text(ARDUINO)
    for name, source in STUBS.items():
        path = temp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
    for name in ("print_receipts.cpp", "print_receipts.h", "receipt_protocol.h"):
        (temp / "core").mkdir(exist_ok=True)
        shutil.copy(repo / "src/core" / name, temp / "core" / name)
    (temp / "test.cpp").write_text(TEST)
    (temp / "button.cpp").write_text(BUTTON)
    (temp / "button_send.inc").write_text(button_send())
    flags = ["c++", "-std=c++17", "-Wall", "-Werror", "-DARDUINOJSON_ENABLE_ARDUINO_STRING=1",
             "-I", str(temp), "-I", arduinojson(), str(temp / "core/print_receipts.cpp")]

    def check(source, extra):
        subprocess.check_call(flags + extra + [str(temp / source), "-o", str(temp / "test")])
        subprocess.check_call([str(temp / "test")])

    check("test.cpp", [])
    for enabled in ("true", "false"):
        check("button.cpp", ["-DRECEIPTS=" + enabled])
