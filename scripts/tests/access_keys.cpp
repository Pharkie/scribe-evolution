// Host test for access keys: the same policy, key and record code the board runs.
#include "../../src/web/http_access.h"
#include <cassert>
#include <initializer_list>
#include <string>

using namespace HttpAccess;

static AccessClient client(const char *name, uint16_t grants, uint8_t seed)
{
    AccessClient made;
    std::strcpy(made.name, name);
    made.grants = grants;
    for (size_t i = 0; i < accessHashBytes; ++i) made.hash[i] = static_cast<uint8_t>(seed + i);
    return made;
}

static Verdict ask(const char *method, const char *path, bool required, const AccessClient *who = nullptr,
                   bool keySent = false, bool page = false, bool setupMode = false)
{
    const bool get = std::strcmp(method, "GET") == 0;
    return decide(Call{get, !get, path, keySent || who != nullptr, who, page}, required, setupMode);
}

static void offChangesNothing()
{
    // Every existing client sends no key: with the switch off all are allowed
    for (auto path : {"/api/config", "/api/print-local", "/api/diagnostics", "/api/memos", "/api/events",
                      "/api/leds/power-cycle", "/api/print-ap-details", "/api/jobs/4", "/api/future"})
        for (auto method : {"GET", "POST"}) assert(ask(method, path, false) == Verdict::Allow);
    // The new routes are never open to a client without a key
    for (auto path : {"/api/access", "/api/access/create", "/api/access/revoke", "/api/access/other"}) {
        assert(ask("GET", path, false) == Verdict::PageOnly);
        assert(ask("POST", path, true) == Verdict::PageOnly);
    }
}

static void requiredRefusesUnkeyed()
{
    for (auto path : {"/api/capabilities", "/api/printer", "/api/print-local", "/api/config", "/api/future"})
        for (auto method : {"GET", "POST"}) assert(ask(method, path, true) == Verdict::KeyRequired);
}

static void ownerRecovers()
{
    // The pages reach everything, the switch and the keys included, on or off
    for (bool required : {false, true})
        for (auto path : {"/api/config", "/api/access", "/api/access/create", "/api/access/grants",
                          "/api/access/revoke", "/api/diagnostics", "/api/print-local",
                          "/api/sent-slips", "/api/sent-slips/seen"})
            for (auto method : {"GET", "POST"})
                assert(ask(method, path, required, nullptr, false, true) == Verdict::Allow);
    // Setup mode never asks for a key
    for (auto path : {"/api/setup", "/api/wifi-scan", "/api/test-wifi"})
        assert(ask("POST", path, true, nullptr, false, false, true) == Verdict::Allow);
}

static void grantsAreExact()
{
    const struct { uint16_t grant; const char *method; const char *path; } routes[] = {
        {Local, "POST", "/api/print-local"}, {Mqtt, "POST", "/api/print-mqtt"},
        {Settings, "POST", "/api/config"}, {Buttons, "POST", "/api/config"},
        {Settings, "GET", "/api/config"}, {Buttons, "GET", "/api/config"}, {Memos, "GET", "/api/config"},
        {Events, "GET", "/api/events"}, {Content, "POST", "/api/content/joke"}, {Content, "GET", "/api/jobs/42"},
        {Leds, "POST", "/api/leds/test"}, {Leds, "POST", "/api/leds/off"},
        {Memos, "GET", "/api/memos"}, {Memos, "GET", "/api/memo/3"}, {Memos, "POST", "/api/memos"},
        {PaperCheck, "POST", "/api/printer/check"}, {Queue, "GET", "/api/printer/queue"},
        {Queue, "GET", "/api/sent-slips"},
        {Access, "GET", "/api/access"}, {Access, "POST", "/api/access/revoke"}};
    for (const auto &route : routes) {
        uint16_t openers = 0;
        for (const auto &other : routes)
            if (std::strcmp(other.path, route.path) == 0 && std::strcmp(other.method, route.method) == 0)
                openers |= other.grant;
        for (bool required : {false, true}) {
            const AccessClient with = client("With", route.grant, 1);
            const AccessClient without = client("Without", allGrants & ~openers, 2);
            assert(ask(route.method, route.path, required, &with) == Verdict::Allow);
            assert(ask(route.method, route.path, required, &without) == Verdict::MissingGrant);
        }
    }
    const AccessClient reader = client("Reader", 0, 3), all = client("All", allGrants, 4);
    for (auto path : {"/api/capabilities", "/api/printer", "/api/printers", "/api/print-status"}) {
        assert(ask("GET", path, true, &reader) == Verdict::Allow);
        assert(ask("POST", path, true, &all) == Verdict::MissingGrant);
    }
    // No key reaches these, whatever its grants: it cannot widen itself, read
    // the owner's settings or do maintenance
    for (auto path : {"/api/access/create", "/api/access/grants", "/api/access/", "/api/diagnostics", "/api/setup",
                      "/api/wifi-scan", "/api/test-wifi", "/api/test-mqtt", "/api/print-ap-details",
                      "/api/leds/power-cycle", "/api/printer/power-cycle", "/api/content/user-message",
                      "/api/sent-slips/seen", "/api/config/x", "/api/print-local/", "/api/jobs/", "/api/jobs/4x", "/api/memo/", "/api/future"})
        for (auto method : {"GET", "POST"}) assert(ask(method, path, true, &all) == Verdict::MissingGrant);
    // Saying it is the page does not lift a key's limits
    assert(ask("POST", "/api/access/grants", true, &all, true, true) == Verdict::MissingGrant);
    assert(!clientPermits(allGrants, false, false, "/api/printer"));
}

static void revocationIsImmediate()
{
    AccessClient clients[accessClientMax];
    clients[0] = client("Shortcuts", Local, 10);
    clients[5] = client("Home Assistant", Local | Queue, 20);
    uint8_t hash[accessHashBytes];
    std::memcpy(hash, clients[0].hash, sizeof(hash));
    assert(AccessKeys::findHash(clients, hash) == 0);

    clients[AccessKeys::findName(clients, "shortcuts")] = AccessClient();
    assert(AccessKeys::findHash(clients, hash) == -1);
    // A revoked key is refused, switch on or off, and never treated as "no key"
    for (bool required : {false, true}) {
        assert(ask("POST", "/api/print-local", required, nullptr, true) == Verdict::UnknownKey);
        assert(ask("GET", "/api/capabilities", required, nullptr, true, true) == Verdict::UnknownKey);
    }
    // The other client is untouched, and its slot is not reused by mistake
    assert(AccessKeys::findName(clients, "HOME assistant") == 5);
    assert(AccessKeys::findFree(clients) == 0);
    // An empty slot's all-zero hash matches nobody
    const uint8_t zero[accessHashBytes] = {};
    assert(AccessKeys::findHash(clients, zero) == -1);
}

static void keysNamesAndRecords()
{
    assert(AccessKeys::isKey("scr_0123456789abcdef0123456789abcdef"));
    for (auto bad : {"", "scr_", "scr_0123456789ABCDEF0123456789abcdef", "scr_0123456789abcdef0123456789abcde",
                     "scr_0123456789abcdef0123456789abcdef0", "xcr_0123456789abcdef0123456789abcdef"})
        assert(!AccessKeys::isKey(bad));
    for (auto good : {"a", "Home Assistant", "claude-code_2.0", "abcdefghijklmnopqrstuvwx"}) assert(AccessKeys::isName(good));
    for (auto bad : {"", " a", "a ", "a|b", "<b>", "line\nbreak", "caf\xc3\xa9", "abcdefghijklmnopqrstuvwxy"})
        assert(!AccessKeys::isName(bad));

    for (auto name : {"a", "abcdefghijklmnopqrstuvwx"}) {
        const AccessClient saved = client(name, Local | Access, 200);
        char record[accessRecordMax + 1];
        AccessKeys::encode(saved, record);
        AccessClient loaded;
        assert(AccessKeys::decode(record, allGrants, loaded));
        assert(std::strcmp(loaded.name, name) == 0 && loaded.grants == saved.grants);
        assert(AccessKeys::sameHash(loaded.hash, saved.hash));
        assert(AccessKeys::decode(record, Local, loaded) && loaded.grants == Local);
        // A damaged record opens nothing
        const std::string text = record;
        for (size_t length = 0; length < 73; ++length)
            assert(!AccessKeys::decode(text.substr(0, length).c_str(), allGrants, loaded) && !loaded.used());
        for (size_t i = 0; i < 72; ++i) {
            std::string damaged = text;
            damaged[i] = '~';
            assert(!AccessKeys::decode(damaged.c_str(), allGrants, loaded) && !loaded.used());
        }
    }
}

static void settingsPaths()
{
    for (auto path : {"buttons.button1.shortAction", "buttons.button4.longLedEffect"}) {
        assert(clientMayChange(Buttons, path));
        assert(!clientMayChange(allGrants & ~Buttons, path));
    }
    assert(clientMayChange(Settings, "leds.brightness"));
    assert(!clientMayChange(allGrants & ~Settings, "leds.brightness"));
    for (auto path : {"access.keysRequired", "wifi.ssid", "mqtt.server", "device.owner", "leds.count", "leds", "buttons",
                      "buttons.button1", "buttons.button5.shortAction", "buttons.button0.shortAction",
                      "buttons.button12.shortAction", "buttons.button1.shortMqttTopic", "buttons.button1.gpio",
                      "buttons.button1.Action", "buttons.button1.shortActions", ""})
        assert(!clientMayChange(allGrants, path));
    Binding binding;
    assert(parseBinding("buttons.button3.longAction", binding) && binding.button == 3 && binding.longPress);
    assert(parseBinding("buttons.button2.shortLedEffect", binding) && binding.button == 2 && !binding.longPress);
}

static void grantTable()
{
    uint16_t seen = 0;
    for (const auto &grant : grantNames) {
        assert((seen & grant.bit) == 0);
        seen |= grant.bit;
        assert(grantBit(grant.name) == grant.bit);
    }
    assert(seen == allGrants && grantBit("admin") == 0 && grantBit("") == 0);
}

int main()
{
    offChangesNothing();
    requiredRefusesUnkeyed();
    ownerRecovers();
    grantsAreExact();
    revocationIsImmediate();
    keysNamesAndRecords();
    settingsPaths();
    grantTable();
}
