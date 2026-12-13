// Host test: c++ -std=c++11 scripts/tests/print_history.cpp -o /tmp/history && /tmp/history
#include "../../src/core/print_history.h"
#include <cassert>
#include <cstdio>

int main() {
    PrintHistory history;
    uint8_t digest[32] = {};
    char id[37];
    int slots[16];
    for (int i = 0; i < 16; ++i) {
        snprintf(id, sizeof(id), "00000000-0000-4000-8000-%012d", i);
        slots[i] = history.reserve(id, digest, false);
        assert(slots[i] > 0);
        assert(history.lookup(id) == PrintHistory::Queued);
        assert(history.reserve(id, digest, false) == PrintHistory::Duplicate);
        assert(history.reserve(id, digest, true) == PrintHistory::Conflict);
    }
    digest[0] = 1;
    assert(history.reserve(id, digest, false) == PrintHistory::Conflict);
    const char *next = "00000000-0000-4000-8000-000000000016";
    assert(history.reserve(next, digest, false) == PrintHistory::Full);
    history.finish(slots[15], PrintHistory::Sent);
    assert(history.lookup(id) == PrintHistory::Sent);
    int slot = history.reserve(next, digest, true);
    assert(slot == slots[15]);
    assert(history.lookup(id) == PrintHistory::Unknown);
    history.finish(slot, PrintHistory::Published);
    assert(history.lookup(next) == PrintHistory::Published);
    assert(history.reserve(next, digest, true) == PrintHistory::Duplicate);
    history.finish(slots[0], PrintHistory::Unknown);
    assert(history.reserve(id, digest, false) == slots[0]);
    history.finish(slots[0], PrintHistory::Failed);
    assert(history.lookup(id) == PrintHistory::Failed);
}
