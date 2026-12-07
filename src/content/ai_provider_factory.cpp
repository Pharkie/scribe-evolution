// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "ai_provider_factory.h"
#include "openai_provider.h"
#include "anthropic_provider.h"
#include "google_provider.h"
#include <core/logging.h>

AIProvider *AIProviderFactory::createProvider(AIProviderType type)
{
    switch (type)
    {
    case AIProviderType::OPENAI:
        return new OpenAIProvider();

    case AIProviderType::ANTHROPIC:
        return new AnthropicProvider();

    case AIProviderType::GOOGLE:
        return new GoogleProvider();

    case AIProviderType::LOCAL:
        LOG_ERROR("AIFACTORY", "LOCAL provider type not yet implemented");
        return nullptr;

    default:
        LOG_ERROR("AIFACTORY", "Unknown provider type: %d", static_cast<int>(type));
        return nullptr;
    }
}

bool AIProviderFactory::isModelSupported(AIProviderType type, const String &model)
{
    AIProvider *provider = createProvider(type);
    if (provider == nullptr)
    {
        return false;
    }
    int count = 0;
    const char **models = provider->getSupportedModels(count);
    bool found = false;
    for (int i = 0; i < count; i++)
    {
        if (model == models[i])
        {
            found = true;
            break;
        }
    }
    delete provider;
    return found;
}

const char *AIProviderFactory::getProviderName(AIProviderType type)
{
    switch (type)
    {
    case AIProviderType::OPENAI:
        return "OpenAI";
    case AIProviderType::ANTHROPIC:
        return "Anthropic";
    case AIProviderType::GOOGLE:
        return "Google";
    case AIProviderType::LOCAL:
        return "Local";
    default:
        return "Unknown";
    }
}

AIProviderType AIProviderFactory::parseProviderType(const String &name)
{
    String lowerName = name;
    lowerName.toLowerCase();

    if (lowerName == "openai")
    {
        return AIProviderType::OPENAI;
    }
    else if (lowerName == "anthropic")
    {
        return AIProviderType::ANTHROPIC;
    }
    else if (lowerName == "google")
    {
        return AIProviderType::GOOGLE;
    }
    else if (lowerName == "local")
    {
        return AIProviderType::LOCAL;
    }
    else
    {
        LOG_ERROR("AIFACTORY", "Unknown AI provider name '%s'", name.c_str());
        return AIProviderType::UNKNOWN;
    }
}
