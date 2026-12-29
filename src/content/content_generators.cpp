// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "content_generators.h"
#include <utils/api_client.h>
#include <utils/time_utils.h>
#include <config/config.h>
#include <core/config_loader.h>
#include <core/config_utils.h>
#include <core/logging.h>
#include <core/network.h>
#include <utils/json_helpers.h>
#include <LittleFS.h>
#include <ArduinoJson.h>
#include <WiFi.h>

// Logs once that a slip could not be built whole, and returns the generators' failure
static String outOfMemory(const char *tag, size_t length)
{
    LOG_ERROR(tag, "Out of memory building the slip at %u bytes (largest block %u)", (unsigned)length,
              ESP.getMaxAllocHeap());
    return "";
}

String generateRiddleContent()
{
    // LittleFS is already mounted in main.cpp, no need to call begin() again
    const char *riddlesPath = "/resources/riddles.ndjson";

    File file = LittleFS.open(riddlesPath, "r");
    if (!file)
    {
        LOG_ERROR("RIDDLE", "Failed to open %s", riddlesPath);
        return "";
    }

    // Count the riddles in the file (non-empty lines) so the pick can never
    // run past the end, whatever the file holds
    int riddleCount = 0;
    while (file.available())
    {
        String line = file.readStringUntil('\n');
        line.trim();
        if (line.length() > 0)
        {
            riddleCount++;
        }
    }

    if (riddleCount == 0)
    {
        file.close();
        LOG_ERROR("RIDDLE", "Riddles file is empty");
        return "";
    }

    // Pick a random riddle and read back to it
    int target = random(0, riddleCount);
    file.seek(0);
    int current = 0;
    String riddleText = "";
    String riddleAnswer = "";

    while (file.available())
    {
        String line = file.readStringUntil('\n');
        line.trim();
        if (line.length() == 0)
        {
            continue;
        }

        if (current == target)
        {
            JsonDocument doc;
            DeserializationError error = deserializeJson(doc, line);

            if (!error && doc["riddle"].is<JsonVariant>())
            {
                // const char *: assigning a String that could not allocate
                // over another one crashes
                riddleText = doc["riddle"].as<const char *>();
                if (doc["answer"].is<JsonVariant>())
                {
                    riddleAnswer = doc["answer"].as<const char *>();
                }
            }
            break;
        }
        current++;
    }

    file.close();

    if (riddleText.length() == 0 || riddleAnswer.length() == 0)
    {
        LOG_ERROR("RIDDLE", "Failed to load riddle %d from file", target + 1);
        return "";
    }

    // Return raw content without RIDDLE header - header will be added at print time
    // concat() reports a failed append; a chain of + can drop text silently
    String fullContent = "#";
    if (!(fullContent.concat(target + 1) && fullContent.concat("\n\n") && fullContent.concat(riddleText) &&
          fullContent.concat("\n\n\n\n\n\nAnswer: ") && fullContent.concat(reverseString(riddleAnswer))))
    {
        return outOfMemory("RIDDLE", fullContent.length());
    }

    return fullContent;
}

String generateCharacterTestContent()
{
    File file = LittleFS.open("/resources/character-test.txt", "r");
    if (!file)
    {
        LOG_ERROR("CHARTEST", "Failed to open /resources/character-test.txt");
        return "";
    }
    String content = file.readString();
    const size_t size = file.size();
    file.close();
    if (content.length() != size)
    {
        return outOfMemory("CHARTEST", size);
    }
    content.trim();
    if (content.length() == 0)
    {
        LOG_ERROR("CHARTEST", "Character test file is empty");
    }
    return content;
}

String generateJokeContent()
{
    // Try to fetch from API
    String response = fetchFromAPI(jokeAPI, apiUserAgent);

    if (response.length() > 0)
    {
        JsonDocument doc;
        DeserializationError error = deserializeJson(doc, response);

        if (!error && doc["joke"].is<JsonVariant>())
        {
            String apiJoke = doc["joke"].as<String>();
            apiJoke.trim();
            if (apiJoke.length() > minJokeLength) // Ensure it's a real joke, not empty
            {
                // Return raw joke content without JOKE header - header will be added at print time
                return apiJoke;
            }
        }
    }

    LOG_ERROR("JOKE", "Failed to fetch joke from API");
    return ""; // Return empty string to indicate failure
}

String generateQuoteContent()
{
    // Try to fetch from API
    String response = fetchFromAPI(quoteAPI, apiUserAgent);

    if (response.length() > 0)
    {
        // Parse JSON response (expecting array format)
        JsonDocument doc;
        DeserializationError error = deserializeJson(doc, response);

        if (!error && doc.is<JsonArray>() && doc.size() > 0)
        {
            JsonObject quoteObj = doc[0];
            if (quoteObj["q"].is<JsonVariant>() && quoteObj["a"].is<JsonVariant>())
            {
                String quoteText = quoteObj["q"].as<String>();
                String author = quoteObj["a"].as<String>();

                quoteText.trim();
                author.trim();

                if (quoteText.length() > 0 && author.length() > 0)
                {
                    String quote = "\"";
                    if (!(quote.concat(quoteText) && quote.concat("\"\n– ") && quote.concat(author)))
                    {
                        return outOfMemory("QUOTE", quote.length());
                    }
                    // Return raw quote content without QUOTE header - header will be added at print time
                    return quote;
                }
            }
        }
    }

    LOG_ERROR("QUOTE", "Failed to fetch quote from API");
    return ""; // Return empty string to indicate failure
}

String generateQuizContent()
{
    // Try to fetch from API
    String response = fetchFromAPI(triviaAPI, apiUserAgent);

    if (response.length() > 0)
    {
        JsonDocument doc;
        DeserializationError error = deserializeJson(doc, response);

        if (!error && doc.is<JsonArray>() && doc.size() > 0)
        {
            JsonObject questionObj = doc[0];
            if (questionObj["question"].is<JsonVariant>() &&
                questionObj["correctAnswer"].is<JsonVariant>() &&
                questionObj["incorrectAnswers"].is<JsonVariant>())
            {
                String question = questionObj["question"].as<String>();
                String correctAnswer = questionObj["correctAnswer"].as<String>();
                JsonArray incorrectAnswers = questionObj["incorrectAnswers"];

                question.trim();
                correctAnswer.trim();

                if (question.length() > 0 && correctAnswer.length() > 0 && incorrectAnswers.size() >= 3)
                {
                    // Randomize the position of the correct answer (A, B, C, or D)
                    int correctPosition = random(0, 4);
                    String options[4];
                    String positionLabels[4] = {"A", "B", "C", "D"};

                    // Fill with incorrect answers first
                    int incorrectIndex = 0;
                    for (int i = 0; i < 4; i++)
                    {
                        if (i == correctPosition)
                        {
                            options[i] = correctAnswer;
                        }
                        else
                        {
                            const String option = incorrectAnswers[incorrectIndex].as<String>();
                            if (!copiedWhole(incorrectAnswers[incorrectIndex], option))
                            {
                                return outOfMemory("QUIZ", question.length());
                            }
                            options[i] = option; // A failed copy is caught by concat() below
                            incorrectIndex++;
                        }
                    }

                    // Return raw quiz content without QUIZ header - header will be added at print time
                    String quiz = question;
                    if (!(quiz.concat("\nA) ") && quiz.concat(options[0]) && quiz.concat("\nB) ") &&
                          quiz.concat(options[1]) && quiz.concat("\nC) ") && quiz.concat(options[2]) &&
                          quiz.concat("\nD) ") && quiz.concat(options[3]) && quiz.concat("\n\n\n\nAnswer: ") &&
                          quiz.concat(reverseString(correctAnswer))))
                    {
                        return outOfMemory("QUIZ", quiz.length());
                    }
                    return quiz;
                }
            }
        }
    }

    LOG_ERROR("QUIZ", "Failed to fetch quiz from API");
    return ""; // Return empty string to indicate failure
}

String generatePokeContent()
{
    // Poke has no content, just the action header
    return "";
}

// Decode the five basic XML entities and numeric apostrophes/quotes in feed titles
static void decodeXmlEntities(String &text)
{
    text.replace("&#39;", "'");
    text.replace("&#x27;", "'");
    text.replace("&apos;", "'");
    text.replace("&quot;", "\"");
    text.replace("&lt;", "<");
    text.replace("&gt;", ">");
    text.replace("&amp;", "&"); // last, so "&amp;lt;" is not decoded twice
}

String generateNewsContent()
{
    // BBC RSS feed URL from config
    const String url = newsAPI;

    // Fetch the RSS XML content
    // Only the first newsMaxItems items are read; the rest of the feed is not
    String response = APIClient::instance().fetchFromAPIUntil(url, apiUserAgent, "</item>",
                                                              newsMaxItems);

    if (response.length() == 0)
    {
        LOG_ERROR("NEWS", "Failed to fetch news from BBC RSS feed");
        return ""; // Return empty string to indicate failure
    }

    // Parse the RSS XML response
    String newsContent = "";
    int itemCount = 0;

    // Simple XML parsing - find <item> blocks
    int itemStart = 0;
    while (itemCount < newsMaxItems)
    {
        // Find next <item> tag
        itemStart = response.indexOf("<item>", itemStart);
        if (itemStart == -1)
            break;

        // Find the end of this item
        int itemEnd = response.indexOf("</item>", itemStart);
        if (itemEnd == -1)
            break;

        // Extract item content
        String itemXML = response.substring(itemStart, itemEnd + 7);
        if (!itemXML)
        {
            return outOfMemory("NEWS", newsContent.length());
        }

        // Extract title
        int titleStart = itemXML.indexOf("<title>");
        int titleEnd = itemXML.indexOf("</title>");
        const bool hasTitle = titleStart != -1 && titleEnd != -1;
        String title = hasTitle ? itemXML.substring(titleStart + 7, titleEnd) : String("");
        if (!title)
        {
            return outOfMemory("NEWS", newsContent.length());
        }
        if (hasTitle)
        {
            // Clean up CDATA if present
            title.replace("<![CDATA[", "");
            title.replace("]]>", "");
            title.trim();
            decodeXmlEntities(title);
        }

        // Extract pub date
        int pubDateStart = itemXML.indexOf("<pubDate>");
        int pubDateEnd = itemXML.indexOf("</pubDate>");
        String pubDate = "";
        if (pubDateStart != -1 && pubDateEnd != -1)
        {
            String rawPubDate = itemXML.substring(pubDateStart + 9, pubDateEnd);
            if (!rawPubDate)
            {
                return outOfMemory("NEWS", newsContent.length());
            }
            rawPubDate.trim();

            // Parse RFC 2822 format using time utils
            pubDate = formatRFC2822Date(rawPubDate);
        }

        // Add to news content if we have a title
        if (title.length() > 0)
        {
            if ((newsContent.length() > 0 && !newsContent.concat("\n\n")) ||
                (pubDate.length() > 0 && !(newsContent.concat(pubDate) && newsContent.concat("\n"))) ||
                !newsContent.concat(title))
            {
                return outOfMemory("NEWS", newsContent.length());
            }

            itemCount++;
        }

        // Move to next item
        itemStart = itemEnd + 7;
    }

    if (newsContent.length() == 0)
    {
        LOG_ERROR("NEWS", "No news items found in RSS feed");
        return "";
    }

    return newsContent;
}

String generateAPDetailsContent()
{
    // Build AP mode setup message - only uses IP address since mDNS doesn't work in AP mode
    String ssid = fallbackAPSSID;
    String password = fallbackAPPassword;
    String apIP = WiFi.softAPIP().toString();

    // In AP mode, only use direct IP - mDNS doesn't work
    String urlLine = "";
    if (apIP.length() > 0)
    {
        urlLine = "http://" + apIP;
    }
    else
    {
        return ""; // No valid URL available
    }

    // Build the exact same message format as JavaScript version
    String apDetails = "Scribe Evolution Setup WiFi\n";
    apDetails += "================================\n";
    apDetails += "Network: " + ssid + "\n";
    apDetails += "Password: " + password + "\n";
    apDetails += "For setup, connect to the above network, then visit:\n";
    apDetails += urlLine;

    return apDetails;
}
