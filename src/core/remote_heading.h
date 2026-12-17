// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once

// Both fields have already passed through the printer character map.
// Keep attribution on the heading even for clients sending line breaks.
namespace RemoteHeading {
template<class Text>
void singleLine(Text &text)
{
    for (unsigned i = 0; i < text.length(); ++i)
        if (text[i] == '\n' || text[i] == '\r' || text[i] == '\t') text[i] = ' ';
    unsigned start = 0;
    while (start < text.length() && text[start] == ' ') ++start;
    unsigned end = text.length();
    while (end > start && text[end - 1] == ' ') --end;
    if (start || end != text.length()) text = text.substring(start, end);
}

template<class Text>
bool format(Text &heading, Text &sender)
{
    singleLine(heading);
    singleLine(sender);
    if (!heading.length()) heading = "MESSAGE";
    if (!sender.length()) sender = "remote [unidentified]";
    return heading.length() && sender.length() && heading.concat(" from ") && heading.concat(sender);
}
}
