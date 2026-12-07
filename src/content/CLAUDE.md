# Content Generation - CLAUDE.md

<system_context>
Content generation system: jokes, riddles, quotes, quizzes, news and AI-written
Unbidden Ink. Three AI providers: OpenAI, Anthropic and Google.
</system_context>

<critical_notes>

- All autoprompts defined in config.h (Creative, Wisdom, Humor, DoctorWho)
- Default prompt is Creative (defaultUnbiddenInkPrompt)
- Time-window scheduling prevents collisions
- A generator that fails returns an empty result and the request fails with an
  error; nothing prints a header-only slip
- The content routes apply the rate limit (the route does it, not the handler)
  </critical_notes>

<paved_path>
AI flow (`content_generators.cpp`, providers in `*_provider.cpp`):

1. `AIProviderFactory::parseProviderType(config.aiProvider)` picks the provider
   (openai, anthropic or google; anything else is refused by the config API)
2. Before each call, `AIProviderFactory::isModelSupported(type, config.aiModel)`
   checks the model against that provider's own list (`getSupportedModels()`,
   the single list; the web config API and the settings page use the same one)
3. The provider sends the request over HTTPS with the embedded CA bundle
   (`src/certs`, set in `utils/api_client.cpp`), so certificates are verified
4. The Google key goes in the `x-goog-api-key` header, never in the URL;
   OpenAI uses a Bearer header and Anthropic `x-api-key`
5. Generated content is returned as {header, body}

Content Flow:
User request or button → Content generation → Message → Printer
</paved_path>

<patterns>
// Using autoprompt from config
String prompt = getUnbiddenInkPrompt(); // Returns current autoprompt

// Scheduling check
if (isInUnbiddenInkWindow() && !hasRecentUnbiddenInk()) {
generateUnbiddenInkContent();
}

// Content generation
Message generateJoke() {
Message msg;
msg.content = getRandomJoke();
msg.source = "jokes";
msg.timestamp = getCurrentTime();
return msg;
}

// API integration
bool success = chatgptClient.generateContent(prompt, responseBuffer, bufferSize);
if (!success) {
logger.log("ChatGPT request failed");
return false;
}
</patterns>

<common_tasks>
Adding new content type:

1. Define generation function following Message pattern
2. Add to content menu/routing
3. Test content fits printer constraints
4. Add to scheduling if automatic
   </common_tasks>

<fatal_implications>

- Hardcode prompts = No customization
- Missing collision detection = Spam printing
- No API error handling = Silent failures
- Wrong Message format = Printer errors
  </fatal_implications>
