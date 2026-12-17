#include <cassert>
#include <string>
#include "../../src/core/remote_heading.h"

struct Text : std::string {
    using std::string::string;
    Text substring(unsigned start, unsigned end) const { return Text(substr(start, end-start).c_str()); }
    bool concat(const std::string &s) { append(s); return true; }
};

int main() {
    for (const char *raw : {"", " ", "\n\r\t", "   "}) {
        Text name(raw), heading("MESSAGE");
        assert(RemoteHeading::format(heading, name));
        assert(heading == "MESSAGE from remote [unidentified]");
    }
    Text name(" Andy\n"), heading(" JOKE ");
    assert(RemoteHeading::format(heading, name) && heading == "JOKE from Andy");
    Text empty, blank;
    assert(RemoteHeading::format(empty, blank) && empty == "MESSAGE from remote [unidentified]");
}
