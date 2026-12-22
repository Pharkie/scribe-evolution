// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "api_access_handlers.h"
#include "api_handlers.h"
#include "validation.h"
#include <config/config.h>
#include <core/config_loader.h>
#include <core/config_utils.h>
#include <core/logging.h>
#include <core/network.h>
#include <core/printer_discovery.h>
#include <mbedtls/sha256.h>

extern String getRequestBody(AsyncWebServerRequest *request);

// All of this file's state is touched only by async_tcp (web requests)
static RequestCaller caller;

// When each client last used its key, since boot. A slot given to a new
// client has a new tag, so the old time is not shown for it.
struct LastUse
{
    uint32_t tag;
    uint32_t atMs;
};
static LastUse lastUse[accessClientMax] = {};

// The latest addresses that called without a key and are not the pages: the
// clients still to move over
struct UnkeyedCaller
{
    uint32_t ip; // 0: free
    uint32_t atMs;
    char path[32];
};
static UnkeyedCaller unkeyed[4] = {};

const RequestCaller &currentCaller()
{
    return caller;
}

static bool hashKey(const char *key, uint8_t *hash)
{
    return mbedtls_sha256_ret(reinterpret_cast<const uint8_t *>(key), strlen(key), hash, 0) == 0;
}

static void noteUnkeyed(AsyncWebServerRequest *request)
{
    const uint32_t ip = (uint32_t)request->client()->remoteIP();
    const uint32_t now = millis();
    UnkeyedCaller *chosen = nullptr;
    for (UnkeyedCaller &entry : unkeyed)
    {
        if (entry.ip == ip)
        {
            chosen = &entry;
            break;
        }
        if (chosen == nullptr || (chosen->ip != 0 && (entry.ip == 0 || now - entry.atMs > now - chosen->atMs)))
        {
            chosen = &entry;
        }
    }
    chosen->ip = ip;
    chosen->atMs = now;
    strlcpy(chosen->path, request->url().c_str(), sizeof(chosen->path));
}

HttpAccess::Verdict identifyCaller(AsyncWebServerRequest *request)
{
    const RuntimeConfig &config = getRuntimeConfig();
    caller = RequestCaller();

    HttpAccess::Call call = {};
    call.get = request->method() == HTTP_GET;
    call.post = request->method() == HTTP_POST;
    const String url = request->url();
    call.path = url.c_str();
    call.page = request->hasHeader(pageClientHeaderName) &&
                request->getHeader(pageClientHeaderName)->value() == pageClientHeaderValue;
    call.keySent = request->hasHeader(accessKeyHeaderName);

    int slot = -1;
    if (call.keySent)
    {
        const String key = request->getHeader(accessKeyHeaderName)->value();
        uint8_t hash[accessHashBytes];
        if (AccessKeys::isKey(key.c_str()) && hashKey(key.c_str(), hash))
        {
            slot = AccessKeys::findHash(config.accessClients, hash);
        }
        if (slot >= 0)
        {
            call.client = &config.accessClients[slot];
        }
    }

    const HttpAccess::Verdict verdict = HttpAccess::decide(call, config.accessKeysRequired, isAPMode());
    caller.page = call.page && !call.keySent;
    if (call.client != nullptr)
    {
        caller.keyed = true;
        caller.grants = call.client->grants;
        caller.tag = call.client->tag();
        lastUse[slot] = {caller.tag, (uint32_t)millis()};
    }
    else if (!call.keySent && !call.page)
    {
        noteUnkeyed(request);
    }
    return verdict;
}

// Settings

bool checkClientSettings(AsyncWebServerRequest *request, JsonObject changes, const String &expectedRevision)
{
    const RuntimeConfig &config = getRuntimeConfig();
    if (expectedRevision.length() == 0)
    {
        sendErrorResponse(request, 400, "An access key must send ifSettingsRevision");
        return false;
    }
    // The bindings below are checked in this snapshot. The save compares the
    // same revision under the writer lock, so they cannot change in between.
    if (expectedRevision != config.settingsRevision)
    {
        sendErrorResponse(request, 409, "Settings changed. Read them again before saving");
        return false;
    }

    // The same three levels processJsonObject() reads
    auto allowed = [&](const String &path) {
        HttpAccess::Binding binding;
        if (!HttpAccess::clientMayChange(caller.grants, path.c_str()))
        {
            sendErrorResponse(request, 403, "This access key cannot change " + path);
            return false;
        }
        if (HttpAccess::parseBinding(path.c_str(), binding))
        {
            const int i = binding.button - 1;
            const String &topic = binding.longPress ? config.buttonLongMqttTopics[i] : config.buttonShortMqttTopics[i];
            if (topic.length() > 0)
            {
                sendErrorResponse(request, 403, "This press sends to another printer. Change it on the settings page");
                return false;
            }
        }
        return true;
    };
    for (JsonPair section : changes)
    {
        const String sectionPath = section.key().c_str();
        if (!section.value().is<JsonObject>())
        {
            if (!allowed(sectionPath)) return false;
            continue;
        }
        for (JsonPair field : section.value().as<JsonObject>())
        {
            const String fieldPath = sectionPath + "." + field.key().c_str();
            if (!field.value().is<JsonObject>())
            {
                if (!allowed(fieldPath)) return false;
                continue;
            }
            for (JsonPair inner : field.value().as<JsonObject>())
            {
                if (!allowed(fieldPath + "." + inner.key().c_str())) return false;
            }
        }
    }
    return true;
}

void sendClientConfig(AsyncWebServerRequest *request)
{
    const RuntimeConfig &config = getRuntimeConfig();
    JsonDocument doc;
    JsonObject device = doc["device"].to<JsonObject>();
    device["printerId"] = getPrinterId();
    device["printerName"] = getLocalPrinterName().c_str();
    device["firmwareVersion"] = getFirmwareVersion();
    device["maxCharacters"] = config.maxCharacters;
    device["printTracking"] = true;
    device["memoRevisionChecks"] = caller.may(HttpAccess::Memos);
    device["settingsRevision"] = config.settingsRevision;
    if (caller.may(HttpAccess::Settings) || caller.may(HttpAccess::Buttons))
    {
        doc["leds"]["brightness"] = config.ledBrightness;
        JsonObject buttons = doc["buttons"].to<JsonObject>();
        for (int i = 0; i < numHardwareButtons; i++)
        {
            JsonObject button = buttons["button" + String(i + 1)].to<JsonObject>();
            button["shortAction"] = config.buttonShortActions[i];
            button["shortLedEffect"] = config.buttonShortLedEffects[i];
            button["shortMqttConfigured"] = config.buttonShortMqttTopics[i].length() > 0;
            button["longAction"] = config.buttonLongActions[i];
            button["longLedEffect"] = config.buttonLongLedEffects[i];
            button["longMqttConfigured"] = config.buttonLongMqttTopics[i].length() > 0;
        }
    }
    String response;
    serializeJson(doc, response);
    request->send(200, "application/json", response);
}

// MQTT

bool isOneRemotePrinter(const String &topic)
{
    const String ourId = getPrinterId();
    int matches = 0;
    for (const DiscoveredPrinter &printer : getDiscoveredPrinters())
    {
        if (printer.status != "online" || printer.printerId == ourId) continue;
        // Any two names that differ only in case count as shared
        const String printTopic = MqttTopics::buildPrintTopic(printer.name);
        if (printTopic == topic) matches++;
        else if (printTopic.equalsIgnoreCase(topic)) return false;
    }
    const String ours = MqttTopics::buildPrintTopic(String(getLocalPrinterName().c_str()));
    return matches == 1 && !ours.equalsIgnoreCase(topic);
}

// The keys themselves: /api/access

static void addGrants(JsonArray list, uint16_t grants)
{
    for (const HttpAccess::GrantName &grant : HttpAccess::grantNames)
    {
        if (grants & grant.bit) list.add(grant.name);
    }
}

// GET /api/access: the switch, the clients (never a key or its hash) and who
// is still calling without one
void handleAccessGet(AsyncWebServerRequest *request)
{
    const RuntimeConfig &config = getRuntimeConfig();
    const uint32_t now = millis();
    JsonDocument doc;
    doc["keysRequired"] = config.accessKeysRequired;
    doc["maxClients"] = accessClientMax;
    addGrants(doc["grants"].to<JsonArray>(), HttpAccess::allGrants);
    JsonArray clients = doc["clients"].to<JsonArray>();
    for (int i = 0; i < accessClientMax; i++)
    {
        const AccessClient &client = config.accessClients[i];
        if (!client.used()) continue;
        JsonObject item = clients.add<JsonObject>();
        item["name"] = client.name;
        if (client.damaged) item["damaged"] = true;
        addGrants(item["grants"].to<JsonArray>(), client.grants);
        if (lastUse[i].tag == client.tag()) item["usedMsAgo"] = now - lastUse[i].atMs;
        else item["usedMsAgo"] = nullptr; // Not since the board started
    }
    JsonArray callers = doc["withoutKey"].to<JsonArray>();
    for (const UnkeyedCaller &entry : unkeyed)
    {
        if (entry.ip == 0) continue;
        JsonObject item = callers.add<JsonObject>();
        item["ip"] = IPAddress(entry.ip).toString();
        item["path"] = entry.path;
        item["msAgo"] = now - entry.atMs;
    }
    String response;
    serializeJson(doc, response);
    AsyncWebServerResponse *reply = request->beginResponse(200, "application/json", response);
    reply->addHeader("Cache-Control", "no-store");
    request->send(reply);
}

static bool readBody(AsyncWebServerRequest *request, JsonDocument &doc)
{
    if (isRateLimited())
    {
        sendRateLimitResponse(request);
        return false;
    }
    // The parser's message is not repeated: the body can hold a key
    if (deserializeJson(doc, getRequestBody(request)) || !doc.is<JsonObject>())
    {
        sendErrorResponse(request, 400, "Expected a JSON object");
        return false;
    }
    return true;
}

static bool readName(AsyncWebServerRequest *request, JsonDocument &doc, String &name)
{
    if (!doc["name"].is<const char *>() || !AccessKeys::isName(doc["name"].as<const char *>()))
    {
        sendErrorResponse(request, 400, "Enter a name of up to " + String((unsigned)accessNameMax) +
                                            " letters, digits, spaces, '.', '-' or '_'");
        return false;
    }
    name = doc["name"].as<const char *>();
    return true;
}

static bool readGrants(AsyncWebServerRequest *request, JsonDocument &doc, uint16_t &grants)
{
    grants = 0;
    bool valid = doc["grants"].is<JsonArray>();
    if (valid)
    {
        for (JsonVariant item : doc["grants"].as<JsonArray>())
        {
            const uint16_t bit = item.is<const char *>() ? HttpAccess::grantBit(item.as<const char *>()) : 0;
            if (bit == 0) valid = false;
            grants |= bit;
        }
    }
    if (!valid) sendErrorResponse(request, 400, "Send grants as a list of known grant names");
    return valid;
}

// Save one change to the clients and answer. The settings writer runs it on a
// copy, stores it and only then makes it current, so a failed save changes
// nothing and says so.
static bool saveClients(AsyncWebServerRequest *request, const ConfigMutator &change)
{
    String errorMsg;
    const int status = ConfigManager::instance().update(change, errorMsg);
    if (status != 200)
    {
        sendErrorResponse(request, status, errorMsg);
        return false;
    }
    request->send(200);
    return true;
}

// POST /api/access/create {"name","key","grants"}. The page makes the key, so
// no answer ever carries one; only its hash is kept.
void handleAccessCreate(AsyncWebServerRequest *request)
{
    JsonDocument doc;
    String name;
    AccessClient client;
    if (!readBody(request, doc) || !readName(request, doc, name) || !readGrants(request, doc, client.grants)) return;
    if (!doc["key"].is<const char *>() || !AccessKeys::isKey(doc["key"].as<const char *>()))
    {
        sendErrorResponse(request, 400, "Expected a key of scr_ and 32 hex digits");
        return;
    }
    if (!hashKey(doc["key"].as<const char *>(), client.hash))
    {
        sendErrorResponse(request, 500, "Could not hash the key");
        return;
    }
    strlcpy(client.name, name.c_str(), sizeof(client.name));

    if (saveClients(request, [&client](RuntimeConfig &config, String &error) {
            if (AccessKeys::findName(config.accessClients, client.name) >= 0)
            {
                error = "A key with that name already exists";
                return false;
            }
            if (AccessKeys::findHash(config.accessClients, client.hash) >= 0)
            {
                error = "That key is already in use";
                return false;
            }
            const int slot = AccessKeys::findFree(config.accessClients);
            if (slot < 0)
            {
                error = "All " + String(accessClientMax) + " keys are in use. Revoke one first";
                return false;
            }
            config.accessClients[slot] = client;
            return true;
        }))
    {
        LOG_NOTICE("WEB", "Access key '%s' created (grants 0x%04x)", client.name, client.grants);
    }
}

// POST /api/access/grants {"name","grants"}: replaces the client's grants
void handleAccessGrants(AsyncWebServerRequest *request)
{
    JsonDocument doc;
    String name;
    uint16_t grants;
    if (!readBody(request, doc) || !readName(request, doc, name) || !readGrants(request, doc, grants)) return;
    if (saveClients(request, [&](RuntimeConfig &config, String &error) {
            const int slot = AccessKeys::findName(config.accessClients, name.c_str());
            if (slot < 0)
            {
                error = "No key with that name";
                return false;
            }
            if (config.accessClients[slot].damaged)
            {
                error = "The printer can't read this key. Revoke it and create a new one";
                return false;
            }
            config.accessClients[slot].grants = grants;
            return true;
        }))
    {
        LOG_NOTICE("WEB", "Access key '%s' now has grants 0x%04x", name.c_str(), grants);
    }
}

// POST /api/access/revoke {"name"}. Web requests run one at a time, so once
// this answers 200 nothing more starts under the key.
void handleAccessRevoke(AsyncWebServerRequest *request)
{
    JsonDocument doc;
    String name;
    if (!readBody(request, doc) || !readName(request, doc, name)) return;
    if (saveClients(request, [&](RuntimeConfig &config, String &error) {
            const int slot = AccessKeys::findName(config.accessClients, name.c_str());
            if (slot < 0)
            {
                error = "No key with that name";
                return false;
            }
            config.accessClients[slot] = AccessClient();
            return true;
        }))
    {
        LOG_NOTICE("WEB", "Access key '%s' revoked", name.c_str());
    }
}
