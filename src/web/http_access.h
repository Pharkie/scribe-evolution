// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include <cstring>

// Fixed at build time. No HTTP request can relax the selected ceiling.
// The default build preserves existing web, automation and setup clients.
namespace HttpAccess {
enum class Mode { TrustedLan, ReadOnly, LocalPrint };
#if defined(SCRIBE_HTTP_READ_ONLY) && defined(SCRIBE_HTTP_LOCAL_PRINT)
#error Select only one Scribe Evolution HTTP restriction
#elif defined(SCRIBE_HTTP_READ_ONLY)
constexpr Mode selected = Mode::ReadOnly;
#elif defined(SCRIBE_HTTP_LOCAL_PRINT)
constexpr Mode selected = Mode::LocalPrint;
#else
constexpr Mode selected = Mode::TrustedLan;
#endif

inline const char *name(Mode mode)
{
    switch (mode) {
    case Mode::TrustedLan: return "trusted-lan";
    case Mode::LocalPrint: return "local-print";
    default: return "read-only";
    }
}

inline bool permits(Mode mode, bool get, bool post, const char *path)
{
    if (mode == Mode::TrustedLan) return true;
    if (get && !post) {
        return std::strcmp(path, "/api/capabilities") == 0 ||
               std::strcmp(path, "/api/printer") == 0 ||
               std::strcmp(path, "/api/printers") == 0 ||
               std::strcmp(path, "/api/print-status") == 0;
    }
    return mode == Mode::LocalPrint && post && !get &&
           (std::strcmp(path, "/api/print-local") == 0 ||
            std::strcmp(path, "/api/printer/check") == 0);
}
}
