// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include <core/access_client.h>
#include <cstring>

// What an HTTP caller may do. Plain C++ with no Arduino types, so
// scripts/tests/ runs the same policy on the computer.
namespace HttpAccess {

// 1. The build's ceiling, fixed at build time and the same for every caller.
// No HTTP request can relax it. The default build preserves existing web,
// automation and setup clients.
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

// 2. Each client's own grants, carried by its access key. The names are the
// MCP server's (mcp/profile.js), checked against it by mcp/access.test.js.
enum Grant : uint16_t {
    Discovery = 0, // Any valid key
    Local = 1 << 0,
    Mqtt = 1 << 1,
    Settings = 1 << 2,
    Buttons = 1 << 3,
    Events = 1 << 4,
    Content = 1 << 5,
    Leds = 1 << 6,
    Memos = 1 << 7,
    PaperCheck = 1 << 8,
    Queue = 1 << 9,
    Access = 1 << 10
};

struct GrantName { uint16_t bit; const char *name; };
constexpr GrantName grantNames[] = {
    {Local, "local"},
    {Mqtt, "mqtt"},
    {Settings, "settings"},
    {Buttons, "buttons"},
    {Events, "events"},
    {Content, "content"},
    {Leds, "leds"},
    {Memos, "memos"},
    {PaperCheck, "paper-check"},
    {Queue, "queue"},
    {Access, "access"},
};
constexpr uint16_t allGrants = (1 << 11) - 1;

inline uint16_t grantBit(const char *name) // 0: no such grant
{
    for (const GrantName &grant : grantNames)
        if (std::strcmp(grant.name, name) == 0) return grant.bit;
    return 0;
}

// Every route a key can open, with the grants that open it (any one of them).
// A route not listed here is refused to every key: a new route stays closed
// until someone decides otherwise. '#' at the end is a number.
// The sent slips hold the start of private messages: Queue may read them, and
// no key may mark them seen. mcp/virtual.js reads these lines: no comments on them.
struct ClientRoute { uint16_t anyOf; const char *method; const char *path; };
constexpr ClientRoute clientRoutes[] = {
    {Discovery, "GET", "/api/capabilities"},
    {Discovery, "GET", "/api/printer"},
    {Discovery, "GET", "/api/printers"},
    {Discovery, "GET", "/api/print-status"},
    {Local, "POST", "/api/print-local"},
    {Mqtt, "POST", "/api/print-mqtt"},
    {Settings | Buttons | Memos, "GET", "/api/config"},
    {Settings | Buttons, "POST", "/api/config"},
    {Events, "GET", "/api/events"},
    {Content, "POST", "/api/content/riddle"},
    {Content, "POST", "/api/content/joke"},
    {Content, "POST", "/api/content/quote"},
    {Content, "POST", "/api/content/quiz"},
    {Content, "POST", "/api/content/news"},
    {Content, "POST", "/api/content/poke"},
    {Content, "GET", "/api/jobs/#"},
    {Leds, "POST", "/api/leds/test"},
    {Leds, "POST", "/api/leds/off"},
    {Memos, "GET", "/api/memo/#"},
    {Memos, "GET", "/api/memos"},
    {Memos, "POST", "/api/memos"},
    {PaperCheck, "POST", "/api/printer/check"},
    {Queue, "GET", "/api/printer/queue"},
    {Queue, "GET", "/api/sent-slips"},
    {Access, "GET", "/api/access"},
    {Access, "POST", "/api/access/revoke"},
};

inline bool matchesRoute(const char *pattern, const char *path)
{
    const size_t length = std::strlen(pattern);
    if (pattern[length - 1] != '#') return std::strcmp(pattern, path) == 0;
    if (std::strncmp(pattern, path, length - 1) != 0) return false;
    const char *digit = path + length - 1;
    if (!*digit) return false;
    for (; *digit; ++digit)
        if (*digit < '0' || *digit > '9') return false;
    return true;
}

inline bool clientPermits(uint16_t grants, bool get, bool post, const char *path)
{
    if (get == post) return false;
    for (const ClientRoute &route : clientRoutes)
        if (std::strcmp(route.method, get ? "GET" : "POST") == 0 && matchesRoute(route.path, path))
            return route.anyOf == Discovery || (route.anyOf & grants) != 0;
    return false;
}

// 3. The decision for one request
struct Call {
    bool get;
    bool post;
    const char *path;
    bool keySent;                // An X-Scribe-Key header, whatever is in it
    const AccessClient *client;  // The client that key belongs to, or nullptr
    bool page;                   // Says it is one of the board's own pages
};
enum class Verdict { Allow, UnknownKey, MissingGrant, PageOnly, KeyRequired };

inline bool isAccessRoute(const char *path)
{
    const size_t length = std::strlen("/api/access");
    return std::strncmp(path, "/api/access", length) == 0 && (path[length] == '\0' || path[length] == '/');
}

// A key is held to its grants whether or not keys are required, so a client
// can be moved over and tried first. The board's own pages never need a key,
// so no setting can lock the owner out. See mcp/permissions.md for what this
// does not stop.
inline Verdict decide(const Call &call, bool keysRequired, bool setupMode)
{
    if (call.keySent) {
        if (!call.client) return Verdict::UnknownKey;
        return clientPermits(call.client->grants, call.get, call.post, call.path)
                   ? Verdict::Allow : Verdict::MissingGrant;
    }
    if (call.page) return Verdict::Allow;
    if (isAccessRoute(call.path)) return Verdict::PageOnly;
    return keysRequired && !setupMode ? Verdict::KeyRequired : Verdict::Allow;
}

// What a refused caller gets. Allow has no refusal: status 0.
struct Refusal { int status; const char *reason; };
inline Refusal refusal(Verdict verdict)
{
    switch (verdict) {
    case Verdict::Allow: return {0, ""};
    case Verdict::UnknownKey: return {401, "Unknown or revoked access key"};
    case Verdict::KeyRequired: return {401, "Access key required. Create one in Settings, Automations"};
    case Verdict::MissingGrant: return {403, "This access key does not allow that"};
    case Verdict::PageOnly: return {403, "Access keys are managed on the Automations page"};
    }
    return {403, "Refused"}; // Not a verdict: stay closed
}

// 4. Inside POST /api/config: the setting paths a key may change
struct Binding { int button; bool longPress; }; // button 1 to 4

// "buttons.button2.longAction" or "...longLedEffect", and nothing else
inline bool parseBinding(const char *path, Binding &out)
{
    const char *prefix = "buttons.button";
    const size_t length = std::strlen(prefix);
    if (std::strncmp(path, prefix, length) != 0) return false;
    const char digit = path[length];
    if (digit < '1' || digit > '4' || path[length + 1] != '.') return false;
    const char *field = path + length + 2;
    out.button = digit - '0';
    out.longPress = std::strncmp(field, "long", 4) == 0;
    if (!out.longPress && std::strncmp(field, "short", 5) != 0) return false;
    field += out.longPress ? 4 : 5;
    return std::strcmp(field, "Action") == 0 || std::strcmp(field, "LedEffect") == 0;
}

inline bool clientMayChange(uint16_t grants, const char *path)
{
    Binding binding;
    if (std::strcmp(path, "leds.brightness") == 0) return (grants & Settings) != 0;
    return parseBinding(path, binding) && (grants & Buttons) != 0;
}
}
