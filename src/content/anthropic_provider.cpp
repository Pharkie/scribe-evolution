// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "anthropic_provider.h"
#include <utils/api_client.h>
#include <core/logging.h>
#include <ArduinoJson.h>

// Supported Anthropic models
static const char *ANTHROPIC_MODELS[] = {
    "claude-haiku-5-5",
    "claude-sonnet-5-5",
    "claude-opus-5-5",
    "claude-fable-5-2"
};
static const int ANTHROPIC_MODEL_COUNT = sizeof(ANTHROPIC_MODELS) / sizeof(ANTHROPIC_MODELS[0]);

// Default API endpoints
static const char *ANTHROPIC_API_ENDPOINT = "https://api.anthropic.com/v1/messages";
static const char *ANTHROPIC_API_VERSION = "2023-06-01";

String AnthropicProvider::generateContent(const String &prompt, const AIProviderConfig &config)
{
    // Validate configuration
    if (config.apiKey.length() == 0)
    {
        LOG_ERROR("ANTHROPIC", "API key not configured");
        return "";
    }

    // Use provided endpoint or default
    String endpoint = config.endpoint.length() > 0 ? config.endpoint : ANTHROPIC_API_ENDPOINT;

    // Use provided model or default
    String model = config.model.length() > 0 ? config.model : getDefaultModel();

    // Build JSON payload for Anthropic API
    JsonDocument payloadDoc;
    payloadDoc["model"] = model;
    payloadDoc["max_tokens"] = config.maxTokens;

    // Anthropic accepts 0.0-1.0 (the setting allows up to 2.0)
    payloadDoc["temperature"] = config.temperature > 1.0f ? 1.0f : config.temperature;

    JsonArray messages = payloadDoc["messages"].to<JsonArray>();
    JsonObject userMessage = messages.add<JsonObject>();
    userMessage["role"] = "user";
    userMessage["content"] = prompt;

    String jsonPayload;
    serializeJson(payloadDoc, jsonPayload);

    // Prepare custom headers for Anthropic API
    const char *headers[][2] = {
        {"x-api-key", config.apiKey.c_str()},
        {"anthropic-version", ANTHROPIC_API_VERSION}
    };
    int headerCount = 2;

    // POST to Anthropic API with custom headers
    String response = APIClient::instance().postToAPIWithCustomHeaders(
        endpoint,
        jsonPayload,
        "ScribeEvolution/1.0",
        headers,
        headerCount,
        ApiProfile::AI
    );

    if (response.length() == 0)
    {
        LOG_ERROR("ANTHROPIC", "No response from Anthropic API");
        return "";
    }

    // Parse response and return content
    return parseResponse(response);
}

const char **AnthropicProvider::getSupportedModels(int &count) const
{
    count = ANTHROPIC_MODEL_COUNT;
    return ANTHROPIC_MODELS;
}

const char *AnthropicProvider::getDefaultModel() const
{
    return "claude-sonnet-5-5";
}

String AnthropicProvider::parseResponse(const String &response)
{
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, response);

    if (error)
    {
        LOG_ERROR("ANTHROPIC", "Response parsing failed: %s", error.c_str());
        return "";
    }

    // Validate response structure
    if (!doc["content"].is<JsonArray>() || doc["content"].size() == 0)
    {
        LOG_ERROR("ANTHROPIC", "Response missing content array: %.200s", response.c_str());
        return "";
    }

    JsonArray contentArray = doc["content"];

    // Find the first text content block
    for (JsonVariant item : contentArray)
    {
        if (item["type"].as<String>() == "text" && item["text"].is<JsonVariant>())
        {
            String content = item["text"].as<String>();
            content.trim();

            if (content.length() == 0)
            {
                LOG_ERROR("ANTHROPIC", "Anthropic returned empty content");
                return "";
            }

            return content;
        }
    }

    LOG_ERROR("ANTHROPIC", "No text content found in response: %.200s", response.c_str());
    return "";
}
