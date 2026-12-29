// Host test for the same policy used in guardedHandler.
#include "../../src/web/http_access.h"
#include <cassert>
#include <initializer_list>

int main() {
    using namespace HttpAccess;
    for (auto mode : {Mode::ReadOnly, Mode::LocalPrint}) {
        for (auto path : {"/api/capabilities", "/api/printer", "/api/printers", "/api/print-status"}) {
            assert(permits(mode, true, false, path));
            assert(!permits(mode, false, true, path));
        }
        for (auto path : {"/api/config", "/api/diagnostics", "/api/setup", "/api/memos",
                          "/api/leds/test", "/api/print-ap-details", "/api/printer/power-cycle",
                          "/api/printer/queue", "/api/sent-slips", "/api/sent-slips/seen", "/api/print-mqtt", "/api/content/user-message", "/api/content/riddle",
                          "/api/events", "/api/jobs/4", "/api/future"}) {
            assert(!permits(mode, false, true, path));
            assert(!permits(mode, true, false, path));
            assert(permits(Mode::TrustedLan, true, false, path));
            assert(permits(Mode::TrustedLan, false, true, path));
        }
        assert(!permits(mode, true, false, "/api/printer/check"));
        assert(!permits(mode, true, true, "/api/printer/check"));
        assert(permits(mode, false, true, "/api/printer/check") == (mode == Mode::LocalPrint));
        assert(!permits(mode, true, false, "/api/print-local"));
        assert(!permits(mode, false, false, "/api/print-local"));
        assert(permits(mode, false, true, "/api/print-local") == (mode == Mode::LocalPrint));
    }
#if defined(SCRIBE_HTTP_LOCAL_PRINT)
    static_assert(selected == Mode::LocalPrint, "local printing only");
#elif defined(SCRIBE_HTTP_READ_ONLY)
    static_assert(selected == Mode::ReadOnly, "read only");
#else
    static_assert(selected == Mode::TrustedLan, "legacy build");
#endif
}
