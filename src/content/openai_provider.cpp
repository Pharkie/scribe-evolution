// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "openai_provider.h"
#include <utils/api_client.h>
#include <core/logging.h>
#include <ArduinoJson.h>

// Supported OpenAI models
static const char *OPENAI_MODELS[] = {
    "gpt-6-luna",
    "gpt-6.1-terra",
    "gpt-6.2-sol",
    "gpt-6.2-astra"
};
static const int OPENAI_MODEL_COUNT = sizeof(OPENAI_MODELS) / sizeof(OPENAI_MODELS[0]);

// Default API endpoints
static const char *OPENAI_API_ENDPOINT = "https://api.openai.com/v1/chat/completions";

String OpenAIProvider::generateContent(const String &prompt, const AIProviderConfig &config)
{
    // Validate configuration
    if (config.apiKey.length() == 0)
    {
        LOG_ERROR("OPENAI", "API key not configured");
        return "";
    }

    // Use provided endpoint or default
    String endpoint = config.endpoint.length() > 0 ? config.endpoint : OPENAI_API_ENDPOINT;

    // Use provided model or default
    String model = config.model.length() > 0 ? config.model : getDefaultModel();

    // Build Bearer token with automatic prefix
    String bearerToken = config.apiKey;
    if (!bearerToken.startsWith("Bearer "))
    {
        bearerToken = "Bearer " + bearerToken;
    }

    // Build JSON payload for OpenAI ChatGPT API
    JsonDocument payloadDoc;
    payloadDoc["model"] = model;
    // max_completion_tokens is accepted by all current chat models
    // (the older max_tokens is rejected by reasoning models)
    payloadDoc["max_completion_tokens"] = config.maxTokens;
    payloadDoc["temperature"] = config.temperature;

    JsonArray messages = payloadDoc["messages"].to<JsonArray>();
    JsonObject userMessage = messages.add<JsonObject>();
    userMessage["role"] = "user";
    userMessage["content"] = prompt;

    String jsonPayload;
    serializeJson(payloadDoc, jsonPayload);

    // POST to OpenAI API with Bearer token
    String response = postToAPIWithBearer(
        endpoint,
        bearerToken,
        jsonPayload,
        "ScribeEvolution/1.0",
        ApiProfile::AI
    );

    if (response.length() == 0)
    {
        LOG_ERROR("OPENAI", "No response from OpenAI API");
        return "";
    }

    // Parse response and return content
    return parseResponse(response);
}

const char **OpenAIProvider::getSupportedModels(int &count) const
{
    count = OPENAI_MODEL_COUNT;
    return OPENAI_MODELS;
}

const char *OpenAIProvider::getDefaultModel() const
{
    return "gpt-6-luna";
}

String OpenAIProvider::parseResponse(const String &response)
{
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, response);

    if (error)
    {
        LOG_ERROR("OPENAI", "Response parsing failed: %s", error.c_str());
        return "";
    }

    // Validate response structure
    if (!doc["choices"].is<JsonVariant>() || doc["choices"].size() == 0)
    {
        LOG_ERROR("OPENAI", "Response missing choices array: %.200s", response.c_str());
        return "";
    }

    JsonObject firstChoice = doc["choices"][0];
    if (!firstChoice["message"].is<JsonVariant>() ||
        !firstChoice["message"]["content"].is<JsonVariant>())
    {
        LOG_ERROR("OPENAI", "Response missing message.content field: %.200s", response.c_str());
        return "";
    }

    String content = firstChoice["message"]["content"].as<String>();
    content.trim();

    if (content.length() == 0)
    {
        LOG_ERROR("OPENAI", "OpenAI returned empty content");
        return "";
    }

    return content;
}
