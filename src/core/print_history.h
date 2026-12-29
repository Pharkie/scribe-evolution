// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include <stdint.h>
#include <string.h>

// Fixed RAM only. A queued job owns its slot until its consumer finishes.
// Slot zero means an untracked legacy request. Caller serialises access.
class PrintHistory {
public:
    enum State : uint8_t { Unknown, Queued, Sent, Published, Failed };
    enum Result : int { Conflict = -2, Full = -1, Duplicate = 0 };

    int reserve(const char *id, const uint8_t *digest, bool mqtt) {
        int candidate = -1;
        for (int i = 0; i < capacity; ++i) {
            const Entry &entry = entries[i];
            if (entry.state != Unknown && strcmp(id, entry.id) == 0)
                return entry.mqtt == mqtt && memcmp(entry.digest, digest, 32) == 0
                    ? Duplicate : Conflict;
            if (entry.state == Queued) continue;
            if (candidate < 0 || entry.state == Unknown ||
                (entries[candidate].state != Unknown && entry.order < entries[candidate].order))
                candidate = i;
        }
        if (candidate < 0) return Full;
        Entry &entry = entries[candidate];
        memcpy(entry.id, id, 37);
        memcpy(entry.digest, digest, 32);
        entry.mqtt = mqtt;
        entry.state = Queued;
        entry.order = ++sequence;
        return candidate + 1;
    }

    void finish(int slot, State state) {
        if (slot > 0 && slot <= capacity && entries[slot - 1].state == Queued)
            entries[slot - 1].state = state;
    }

    State lookup(const char *id) const {
        for (const Entry &entry : entries)
            if (entry.state != Unknown && strcmp(id, entry.id) == 0) return entry.state;
        return Unknown;
    }

    // The ID a reserved slot holds, or nullptr
    const char *idAt(int slot) const {
        return slot > 0 && slot <= capacity && entries[slot - 1].state != Unknown ? entries[slot - 1].id : nullptr;
    }

private:
    static constexpr int capacity = 16;
    struct Entry {
        char id[37];
        uint8_t digest[32];
        bool mqtt;
        State state;
        uint64_t order;
    };
    Entry entries[capacity] = {};
    uint64_t sequence = 0;
};

void finishTrackedPrint(int slot, PrintHistory::State state);
