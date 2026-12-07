// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef AI_PROVIDER_FACTORY_H
#define AI_PROVIDER_FACTORY_H

#include "ai_provider.h"

/**
 * @brief Factory class for creating AI provider instances
 *
 * Uses factory pattern to instantiate the correct provider based on
 * AIProviderType. Returns nullptr for unsupported or LOCAL type.
 *
 * Example usage:
 * ```cpp
 * AIProvider* provider = AIProviderFactory::createProvider(AIProviderType::OPENAI);
 * if (provider) {
 *     String content = provider->generateContent(prompt, config);
 *     delete provider;
 * }
 * ```
 */
class AIProviderFactory
{
public:
    /**
     * @brief Create an AI provider instance
     * @param type The provider type to create
     * @return Pointer to AIProvider instance, or nullptr if type is unsupported
     * @note Caller is responsible for deleting the returned pointer
     */
    static AIProvider *createProvider(AIProviderType type);

    /**
     * @brief Get provider name string from type
     * @param type The provider type
     * @return Human-readable provider name
     */
    static const char *getProviderName(AIProviderType type);

    /**
     * @brief Check that a model belongs to a provider's supported list
     * @return true only if the model is in that provider's list
     */
    static bool isModelSupported(AIProviderType type, const String &model);

    /**
     * @brief Parse provider type from string
     * @param name Provider name string (case-insensitive: "openai", "anthropic", "google", "local")
     * @return AIProviderType enum value, defaults to OPENAI if unknown
     */
    static AIProviderType parseProviderType(const String &name);
};

#endif // AI_PROVIDER_FACTORY_H
