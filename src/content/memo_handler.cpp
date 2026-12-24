// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "memo_handler.h"
#include "memo_expand.h"
#include <utils/time_utils.h>
#include <core/logging.h>
#include <core/network.h>
#include <core/config_utils.h>
#include <WiFi.h>
#include <ESPmDNS.h>

// An invalid String: "!s" is true of it, and of any copy or substring that
// could not allocate
static String outOfMemory()
{
    return String(static_cast<const char *>(nullptr));
}

String processMemoPlaceholders(const String &memoText)
{
    String expanded;
    if (!expandMemo(memoText, expanded, expandPlaceholder))
    {
        return outOfMemory();
    }
    return expanded;
}

String expandPlaceholder(const String &placeholder)
{
    String rawContent = placeholder.substring(1, placeholder.length() - 1); // Remove [ and ]
    // Lower-case only the keyword, never the arguments (pick options keep their capitals)
    String content = rawContent;
    if (!rawContent || !content)
    {
        return outOfMemory();
    }
    content.toLowerCase();
    
    // Simple placeholders
    if (content == "date")
    {
        return getMemoDate();
    }
    else if (content == "time")
    {
        return getMemoTime();
    }
    else if (content == "weekday")
    {
        return getMemoWeekday();
    }
    else if (content == "coin")
    {
        return processCoinPlaceholder();
    }
    else if (content == "uptime")
    {
        return getDeviceUptime();
    }
    else if (content == "ip")
    {
        return getDeviceIP();
    }
    else if (content == "mdns")
    {
        return getDeviceMDNS();
    }
    // Complex placeholders
    else if (content.startsWith("pick:"))
    {
        String options = rawContent.substring(5); // Remove "pick:" (original case)
        if (!options)
        {
            return outOfMemory();
        }
        return processPickPlaceholder(options);
    }
    else if (content.startsWith("dice:"))
    {
        String sidesStr = content.substring(5); // Remove "dice:"
        if (!sidesStr)
        {
            return outOfMemory();
        }
        int sides = sidesStr.toInt();
        if (sides <= 0) sides = 6; // Default to 6 if invalid
        return processDicePlaceholder(sides);
    }
    else if (content == "dice") // Default dice
    {
        return processDicePlaceholder(6);
    }
    
    // Unknown placeholder - return as-is
    return placeholder;
}

String processPickPlaceholder(const String &options)
{
    if (options.length() == 0)
    {
        return "???";
    }
    
    // Split by pipe character
    int count = 1;
    for (int i = 0; i < options.length(); i++)
    {
        if (options.charAt(i) == '|') count++;
    }
    
    // Get random index
    int randomIndex = random(0, count);
    
    // Find the selected option
    int currentIndex = 0;
    int startPos = 0;
    for (int i = 0; i <= options.length(); i++)
    {
        if (i == options.length() || options.charAt(i) == '|')
        {
            if (currentIndex == randomIndex)
            {
                return options.substring(startPos, i);
            }
            currentIndex++;
            startPos = i + 1;
        }
    }
    
    return "???"; // Fallback
}

String processDicePlaceholder(int sides)
{
    if (sides <= 0) sides = 6;
    return String(random(1, sides + 1));
}

String processCoinPlaceholder()
{
    return random(0, 2) == 0 ? "Heads" : "Tails";
}

String getDeviceIP()
{
    if (WiFi.status() == WL_CONNECTED)
    {
        return WiFi.localIP().toString();
    }
    return "Not Connected";
}

String getDeviceMDNS()
{
    String host(getMdnsHostname().c_str());
    // concat() on an invalid String succeeds and keeps only ".local"
    if (!host || !host.concat(".local"))
    {
        return outOfMemory();
    }
    return host;
}