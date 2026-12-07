// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "google_provider.h"
#include <utils/api_client.h>
#include <core/logging.h>
#include <ArduinoJson.h>

// Supported Google models
static const char *GOOGLE_MODELS[] = {
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash"
};
static const int GOOGLE_MODEL_COUNT = sizeof(GOOGLE_MODELS) / sizeof(GOOGLE_MODELS[0]);

// Default API endpoints
static const char *GOOGLE_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models/";

String GoogleProvider::generateContent(const String &prompt, const AIProviderConfig &config)
{
    // Validate configuration
    if (config.apiKey.length() == 0)
    {
        LOG_ERROR("GOOGLE", "API key not configured");
        return "";
    }

    // Use provided model or default
    String model = config.model.length() > 0 ? config.model : getDefaultModel();

    // Build endpoint URL with model (the key goes in a header, never the URL)
    String endpoint = buildEndpointURL(model, config.endpoint);

    // Build JSON payload for Google Gemini API
    JsonDocument payloadDoc;

    // Contents array with single user message
    JsonArray contents = payloadDoc["contents"].to<JsonArray>();
    JsonObject content = contents.add<JsonObject>();
    JsonArray parts = content["parts"].to<JsonArray>();
    JsonObject part = parts.add<JsonObject>();
    part["text"] = prompt;

    // Generation configuration
    JsonObject generationConfig = payloadDoc["generationConfig"].to<JsonObject>();
    generationConfig["temperature"] = config.temperature;
    generationConfig["maxOutputTokens"] = config.maxTokens;

    String jsonPayload;
    serializeJson(payloadDoc, jsonPayload);

    // POST to Google Gemini API with the key in x-goog-api-key
    const char *headers[][2] = {
        {"x-goog-api-key", config.apiKey.c_str()}
    };
    String response = APIClient::instance().postToAPIWithCustomHeaders(
        endpoint,
        jsonPayload,
        "ScribeEvolution/1.0",
        headers,
        1,
        ApiProfile::AI
    );

    if (response.length() == 0)
    {
        LOG_ERROR("GOOGLE", "No response from Google Gemini API");
        return "";
    }

    // Parse response and return content
    return parseResponse(response);
}

const char **GoogleProvider::getSupportedModels(int &count) const
{
    count = GOOGLE_MODEL_COUNT;
    return GOOGLE_MODELS;
}

const char *GoogleProvider::getDefaultModel() const
{
    return "gemini-3.5-flash-lite";
}

String GoogleProvider::buildEndpointURL(const String &model, const String &baseEndpoint)
{
    // Use custom base endpoint if provided, otherwise use default
    String base = baseEndpoint.length() > 0 ? baseEndpoint : GOOGLE_API_BASE;

    // Remove trailing slash if present
    if (base.endsWith("/"))
    {
        base = base.substring(0, base.length() - 1);
    }

    // Build URL: base/model:generateContent (no key in the URL)
    String url = base + "/" + model + ":generateContent";

    return url;
}

String GoogleProvider::parseResponse(const String &response)
{
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, response);

    if (error)
    {
        LOG_ERROR("GOOGLE", "Response parsing failed: %s", error.c_str());
        return "";
    }

    // Validate response structure
    if (!doc["candidates"].is<JsonArray>() || doc["candidates"].size() == 0)
    {
        LOG_ERROR("GOOGLE", "Response missing candidates array: %.200s", response.c_str());
        return "";
    }

    JsonArray candidates = doc["candidates"];
    JsonObject firstCandidate = candidates[0];

    // Navigate to content.parts[0].text
    if (!firstCandidate["content"].is<JsonVariant>() ||
        !firstCandidate["content"]["parts"].is<JsonArray>() ||
        firstCandidate["content"]["parts"].size() == 0)
    {
        LOG_ERROR("GOOGLE", "Response missing content.parts array: %.200s", response.c_str());
        return "";
    }

    JsonArray parts = firstCandidate["content"]["parts"];
    JsonObject firstPart = parts[0];

    if (!firstPart["text"].is<JsonVariant>())
    {
        LOG_ERROR("GOOGLE", "Response missing text field: %.200s", response.c_str());
        return "";
    }

    String content = firstPart["text"].as<String>();
    content.trim();

    if (content.length() == 0)
    {
        LOG_ERROR("GOOGLE", "Google returned empty content");
        return "";
    }

    return content;
}
