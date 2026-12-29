// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "print_tracking.h"
#include <config/config.h>
#include <core/print_receipts.h>
#include <mbedtls/sha256.h>
#include <utils/json_helpers.h>

static PrintHistory history;
static portMUX_TYPE historyMux = portMUX_INITIALIZER_UNLOCKED;

static bool validId(const char *id, size_t length)
{
    if (!id || length != 36) return false;
    for (int i = 0; i < 36; ++i) {
        bool dash = i == 8 || i == 13 || i == 18 || i == 23;
        if (dash ? id[i] != '-' : !isxdigit((unsigned char)id[i])) return false;
    }
    return true;
}

bool beginTrackedPrint(AsyncWebServerRequest *request, JsonDocument &doc,
                       const String &body, bool mqtt, int &slot)
{
    slot = 0;
    if (!doc["requestId"].is<JsonVariant>()) return true;
    JsonString id = doc["requestId"].as<JsonString>();
    if (!validId(id.c_str(), id.size())) {
        sendErrorResponse(request, 400, "Expected a UUID requestId");
        return false;
    }
    uint8_t digest[32];
    if (mbedtls_sha256_ret((const unsigned char *)body.c_str(), body.length(), digest, 0) != 0) {
        sendErrorResponse(request, 500, "Cannot fingerprint print request");
        return false;
    }
    portENTER_CRITICAL(&historyMux);
    slot = history.reserve(id.c_str(), digest, mqtt);
    portEXIT_CRITICAL(&historyMux);
    if (slot > 0) return true;
    if (slot == PrintHistory::Duplicate) request->send(200);
    else if (slot == PrintHistory::Conflict) sendErrorResponse(request, 409, "Request ID already used");
    else sendErrorResponse(request, 503, "All tracked print slots busy");
    return false;
}

void finishTrackedPrint(int slot, PrintHistory::State state)
{
    if (!slot) return;
    if constexpr (mqttReceiptsEnabled) {
        if (slot < 0) { // A slip from another printer, which wants a receipt
            PrintReceipts::finish(slot, state == PrintHistory::Sent);
            return;
        }
    }
    portENTER_CRITICAL(&historyMux);
    history.finish(slot, state);
    portEXIT_CRITICAL(&historyMux);
}

bool trackedPrintId(int slot, char (&id)[37])
{
    portENTER_CRITICAL(&historyMux);
    const char *held = history.idAt(slot);
    if (held) memcpy(id, held, sizeof(id));
    portEXIT_CRITICAL(&historyMux);
    return held != nullptr;
}

void handlePrintStatus(AsyncWebServerRequest *request)
{
    auto param = request->getParam("id");
    if (!param || !validId(param->value().c_str(), param->value().length())) {
        sendErrorResponse(request, 400, "Expected a UUID id");
        return;
    }
    const char *id = param->value().c_str();
    if constexpr (mqttReceiptsEnabled) {
        // Until the other printer answers, the history below says queued or published
        ReceiptProtocol::State remote;
        if (PrintReceipts::lookup(id, remote) && remote != ReceiptProtocol::State::Pending) {
            request->send(200, "application/json",
                          String("{\"state\":\"") + ReceiptProtocol::stateName(remote) + "\"}");
            return;
        }
    }
    portENTER_CRITICAL(&historyMux);
    auto state = history.lookup(id);
    portEXIT_CRITICAL(&historyMux);
    if (state == PrintHistory::Unknown) {
        sendErrorResponse(request, 404, "Unknown or expired print request");
        return;
    }
    const char *names[] = {"unknown", "queued", "sent", "published", "failed"};
    String body = String("{\"state\":\"") + names[state] + "\"";
    if constexpr (mqttReceiptsEnabled) {
        // Published to a printer that answers, and no answer yet
        if (PrintReceipts::awaitingReceipt(id)) body += ",\"awaitingReceipt\":true";
    }
    request->send(200, "application/json", body + "}");
}
