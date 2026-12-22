"""Host tests for two settings-save rules, compiled from the firmware's own
source text: nothing is copied by hand, and no board is touched.

Needs ArduinoJson: ARDUINOJSON_INCLUDE, or any .pio/libdeps after a build."""
from pathlib import Path
import os
import subprocess
import tempfile

repo = Path(__file__).resolve().parents[2]


def between(path, start, end):
    text = (repo / path).read_text()
    first = text.index(start)
    return text[first:text.index(end, first)] if end else text[first:]


def arduinojson():
    if "ARDUINOJSON_INCLUDE" in os.environ:
        return os.environ["ARDUINOJSON_INCLUDE"]
    found = sorted(repo.glob(".pio/libdeps/*/ArduinoJson/src"))
    assert found, "ArduinoJson not found: run a build, or set ARDUINOJSON_INCLUDE"
    return str(found[0])


def run(name, source, temp):
    cpp = temp / (name + ".cpp")
    cpp.write_text(source)
    subprocess.check_call(["c++", "-std=c++17", "-Wall", "-Werror", "-I", arduinojson(),
                           str(cpp), "-o", str(temp / name)])
    subprocess.check_call([str(temp / name)])


# POST /api/config: the secret checks, then the walk that names each setting
registry = (repo / "src/web/config_field_registry.cpp").read_text()
walk_start = "static bool joinPath" if "static bool joinPath" in registry else "bool processJsonObject"
keys = r'''
#include <ArduinoJson.h>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
using String = std::string;
struct RuntimeConfig {
    String wifiSSID = "home", wifiPassword = "secret";
    String mqttServer = "broker.example", mqttUsername = "user", mqttPassword = "secret";
    int mqttPort = 8883;
};
static void yield() {}
static std::vector<String> applied;
static bool processConfigField(const char *path, JsonVariant, RuntimeConfig &, String &) {
    applied.push_back(path);
    return true;
}
''' + between("src/web/config_field_registry.cpp", walk_start, None) \
    + between("src/web/api_config_handlers.cpp", "// Secret fields:", "// A conditional save") + r'''
// The settings a request would change, or none when it is refused
static std::vector<String> post(const char *body) {
    JsonDocument doc;
    assert(!deserializeJson(doc, body));
    JsonObject root = doc.as<JsonObject>();
    RuntimeConfig config;
    String error;
    applied.clear();
    dropEmptySecrets(root);
    if (!checkSecretsFollowTarget(root, config).empty() || !processJsonObject("", root, config, error))
        return {};
    return applied;
}
static int failures = 0;
static void refused(const char *body) {
    if (!post(body).empty()) { std::printf("accepted: %s\n", body); ++failures; }
}

int main() {
    // A changed destination without its password, by every spelling
    refused(R"({"mqtt":{"server":"other.example"}})");
    refused(R"({"mqtt.server":"other.example"})");
    refused(R"({"mqtt.port":1883})");
    refused(R"({"mqtt.username":"other"})");
    refused(R"({"wifi.ssid":"other"})");
    refused(R"({"mqtt\u0000":{"server":"other.example"}})");
    refused(R"({"mqtt":{},"mqtt\u0000x":{"server":"other.example"}})");
    refused(R"({"mqtt":{"server\u0000":"other.example"}})");
    refused(R"({"wifi\u0000":{"ssid":"other"}})");
    // A duplicate key replaces the first, so the check reads what is applied
    refused(R"({"mqtt":{"server":"broker.example"},"mqtt":{"server":"other.example"}})");
    refused(R"({"mqtt":{"server":"broker.example","server":"other.example"}})");
    // An empty secret means "keep", so a flat one must not reach the field
    refused(R"({"mqtt.password":""})");
    refused(R"({"wifi.password":""})");
    refused(R"({"":{"server":"x"}})");
    refused(R"({"buttons":{"button1.shortAction":"JOKE"}})");

    // What the pages send still saves
    assert((post(R"({"mqtt":{"server":"other.example","password":"new"}})") ==
            std::vector<String>{"mqtt.server", "mqtt.password"}));
    assert((post(R"({"buttons":{"button1":{"shortAction":""}}})") ==
            std::vector<String>{"buttons.button1.shortAction"}));
    return failures ? 1 : 0;
}
'''

# Saving to NVS: an empty string is a value, a failed write is not
macro = between("src/core/config_loader.cpp", "    #define WRITE_IF_CHANGED_STRING", "    #define WRITE_IF_CHANGED_INT")
store = r'''
#include <cassert>
#include <cstdio>
#include <map>
#include <string>
using String = std::string;
#define LOG_ERROR(...) ((void)0)
// The pinned core's contract: putString returns strlen(value), and 0 when the
// write fails; getString returns the default when the key cannot be read
struct Preferences {
    std::map<String, String> nvs;
    bool full = false;
    size_t putString(const char *key, const String &value) {
        if (full) return 0;
        nvs[key] = value;
        return value.size();
    }
    String getString(const char *key, const String &fallback) {
        return nvs.count(key) ? nvs[key] : fallback;
    }
};
static int keysWritten = 0, keysFailed = 0;
static void save(Preferences &prefs, const String &value) {
    keysWritten = keysFailed = 0;
''' + macro + r'''
    WRITE_IF_CHANGED_STRING("memo_1", value);
}
int main() {
    Preferences prefs;
    prefs.nvs["memo_1"] = "milk";
    save(prefs, ""); // Cleared
    assert(keysFailed == 0 && keysWritten == 1 && prefs.nvs["memo_1"] == "");
    save(prefs, "eggs");
    assert(keysFailed == 0 && keysWritten == 1);
    prefs.full = true;
    save(prefs, "bread");
    assert(keysFailed == 1 && keysWritten == 0);
    save(prefs, ""); // A failed clear leaves the old value, so it still fails
    assert(keysFailed == 1 && keysWritten == 0);
    return 0;
}
'''

with tempfile.TemporaryDirectory() as temp:
    run("keys", keys, Path(temp))
    run("store", store, Path(temp))
print("Settings guard checks passed")
