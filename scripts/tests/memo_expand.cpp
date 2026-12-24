// Host test: c++ -std=c++11 scripts/tests/memo_expand.cpp -o /tmp/memo-expand && /tmp/memo-expand
#include <cassert>
#include <string>
#include "../../src/content/memo_expand.h"

static int allocations = 0;
static int failAt = 0; // The allocation that fails, counting from 1; 0: none

static bool allocate() { return ++allocations != failAt; }

// Fails as Arduino's String does: an invalid substring or value, a false concat()
struct Text {
    std::string s;
    bool valid;
    Text(const char *c = "") : s(c), valid(true) {}
    static Text invalid() { Text t; t.valid = false; return t; }
    bool operator!() const { return !valid; }
    int indexOf(char c, unsigned from) const {
        const auto at = s.find(c, from);
        return at == std::string::npos ? -1 : static_cast<int>(at);
    }
    Text substring(unsigned start, unsigned end) const {
        return allocate() ? Text(s.substr(start, end - start).c_str()) : invalid();
    }
    const char *c_str() const { return s.c_str(); }
    unsigned length() const { return s.size(); }
    bool concat(const char *c, unsigned n) { if (!allocate()) return false; s.append(c, n); return true; }
    bool concat(const Text &t) { return t.valid && concat(t.s.data(), t.s.size()); }
};

static Text expand(const Text &placeholder) {
    if (!allocate()) return Text::invalid();
    if (placeholder.s == "[empty]") return Text("");
    if (placeholder.s == "[nest]") return Text("[x]");
    return Text("X");
}

static void check(const char *memo, const char *expected) {
    failAt = 0;
    allocations = 0;
    Text out;
    assert(expandMemo(Text(memo), out, expand) && out.s == expected);
    // Every allocation in turn: the failure is reported
    const int total = allocations;
    for (failAt = 1; failAt <= total; ++failAt) {
        allocations = 0;
        Text partial;
        assert(!expandMemo(Text(memo), partial, expand));
    }
}

int main() {
    check("", "");
    check("[empty]", "");
    check("plain text", "plain text");
    check("Dear [a], [b]!", "Dear X, X!");
    check("[nest][a] end", "[x]X end");
    check("unclosed [a] [b", "unclosed X [b");
    Text out;
    assert(!expandMemo(Text::invalid(), out, expand));
}
