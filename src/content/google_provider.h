// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef GOOGLE_PROVIDER_H
#define GOOGLE_PROVIDER_H

#include "ai_provider.h"

/**
 * @brief Google Gemini provider implementation
 *
 * Supports the Gemini models listed in google_provider.cpp via Google AI API.
 * Uses thread-safe APIClient singleton for HTTP operations.
 */
class GoogleProvider : public AIProvider
{
public:
    GoogleProvider() = default;
    virtual ~GoogleProvider() = default;

    String generateContent(const String &prompt, const AIProviderConfig &config) override;
    bool testConnection(const String &apiKey, const String &endpoint = "") override;
    const char *getName() const override { return "Google"; }
    AIProviderType getType() const override { return AIProviderType::GOOGLE; }
    const char **getSupportedModels(int &count) const override;
    const char *getDefaultModel() const override;

private:
    /**
     * @brief Parse Google Gemini API response JSON
     * @param response Raw JSON response from API
     * @return Extracted content string, or empty on error
     */
    String parseResponse(const String &response);

    /**
     * @brief Build Gemini API endpoint URL for a model (the API key is sent in a header)
     * @param model Model name
     * @param baseEndpoint Base endpoint URL (optional)
     * @return Complete endpoint URL
     */
    String buildEndpointURL(const String &model, const String &baseEndpoint = "");
};

#endif // GOOGLE_PROVIDER_H
