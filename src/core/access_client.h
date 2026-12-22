// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>

// One client's access key as the board keeps it: a name, its grants and the
// SHA-256 of the key. The key itself is never stored. Plain C++, so
// scripts/tests/access_keys.cpp runs it on the computer.
constexpr int accessClientMax = 8;
constexpr size_t accessNameMax = 24;
constexpr size_t accessHashBytes = 32;
constexpr size_t accessKeyLength = 36;   // "scr_" and 32 hex digits
constexpr size_t accessRecordMax = 7 + 2 * accessHashBytes + 1 + accessNameMax;

struct AccessClient
{
    char name[accessNameMax + 1] = {}; // Empty: no client in this slot
    bool damaged = false;              // Its stored record can't be read: no key matches it
    uint16_t grants = 0;               // HttpAccess::Grant bits
    uint8_t hash[accessHashBytes] = {};

    bool used() const { return name[0] != '\0'; }

    // Tells clients apart in RAM (last use, content jobs). Never 0.
    uint32_t tag() const
    {
        uint32_t value;
        std::memcpy(&value, hash, sizeof(value));
        return value == 0 ? 1 : value;
    }
};

namespace AccessKeys {
inline int hexValue(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

inline bool isKey(const char *text)
{
    if (std::strlen(text) != accessKeyLength || std::strncmp(text, "scr_", 4) != 0) return false;
    for (const char *c = text + 4; *c; ++c)
        if (hexValue(*c) < 0) return false;
    return true;
}

// Letters, digits, space, '.', '-' and '_', with no space at either end
inline bool isName(const char *text)
{
    const size_t length = std::strlen(text);
    if (length == 0 || length > accessNameMax || text[0] == ' ' || text[length - 1] == ' ') return false;
    for (const char *c = text; *c; ++c)
        if (!std::isalnum(static_cast<unsigned char>(*c)) && !std::strchr(" .-_", *c)) return false;
    return true;
}

inline bool sameName(const char *a, const char *b)
{
    for (; *a && *b; ++a, ++b)
        if (std::tolower(static_cast<unsigned char>(*a)) != std::tolower(static_cast<unsigned char>(*b))) return false;
    return *a == *b;
}

// Reads every byte whatever it finds, so the time taken says nothing
inline bool sameHash(const uint8_t *a, const uint8_t *b)
{
    uint8_t difference = 0;
    for (size_t i = 0; i < accessHashBytes; ++i) difference |= a[i] ^ b[i];
    return difference == 0;
}

// The slot holding this key hash, or -1. Always checks every slot.
inline int findHash(const AccessClient (&clients)[accessClientMax], const uint8_t *hash)
{
    int found = -1;
    for (int i = 0; i < accessClientMax; ++i)
        if (sameHash(clients[i].hash, hash) && clients[i].used() && !clients[i].damaged) found = i;
    return found;
}

inline int findName(const AccessClient (&clients)[accessClientMax], const char *name)
{
    for (int i = 0; i < accessClientMax; ++i)
        if (clients[i].used() && sameName(clients[i].name, name)) return i;
    return -1;
}

inline int findFree(const AccessClient (&clients)[accessClientMax])
{
    for (int i = 0; i < accessClientMax; ++i)
        if (!clients[i].used()) return i;
    return -1;
}

// The NVS record: "1|<grants, 4 hex>|<hash, 64 hex>|<name>"
inline void encode(const AccessClient &client, char (&out)[accessRecordMax + 1])
{
    int at = std::snprintf(out, sizeof(out), "1|%04x|", static_cast<unsigned>(client.grants));
    for (uint8_t byte : client.hash) at += std::snprintf(out + at, sizeof(out) - at, "%02x", byte);
    std::snprintf(out + at, sizeof(out) - at, "|%s", client.name);
}

// False (and an empty slot) for anything encode() would not write
inline bool decode(const char *record, uint16_t knownGrants, AccessClient &out)
{
    out = AccessClient();
    const size_t nameAt = 7 + 2 * accessHashBytes + 1;
    if (std::strlen(record) <= nameAt || record[0] != '1' || record[1] != '|' ||
        record[6] != '|' || record[nameAt - 1] != '|' || !isName(record + nameAt)) return false;
    unsigned grants = 0;
    for (int i = 2; i < 6; ++i) {
        const int digit = hexValue(record[i]);
        if (digit < 0) return false;
        grants = grants << 4 | static_cast<unsigned>(digit);
    }
    uint8_t hash[accessHashBytes];
    for (size_t i = 0; i < accessHashBytes; ++i) {
        const int high = hexValue(record[7 + 2 * i]), low = hexValue(record[8 + 2 * i]);
        if (high < 0 || low < 0) return false;
        hash[i] = static_cast<uint8_t>(high << 4 | low);
    }
    out.grants = static_cast<uint16_t>(grants & knownGrants);
    std::memcpy(out.hash, hash, sizeof(hash));
    std::strcpy(out.name, record + nameAt);
    return true;
}

// A client whose record can't be read keeps its slot, so the owner sees it and
// no save writes over or removes the record until the owner revokes it
inline AccessClient damagedClient(int slot)
{
    AccessClient client;
    std::snprintf(client.name, sizeof(client.name), "Damaged key %d", slot + 1);
    client.damaged = true;
    return client;
}
}
