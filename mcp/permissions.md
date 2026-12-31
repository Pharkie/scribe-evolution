# MCP permissions and board enforcement

The [managed setup](setup.md) controls which actions the local MCP server
accepts. By default the firmware uses a trusted LAN model. Its request guard
checks the host, browser origin, required header and request format. A client
on the LAN can call the same firmware API directly, unless it uses an
[access key](#access-keys), which the board itself enforces. Keep the board on a trusted
network and keep its HTTP port off the public internet. A printer ID or local
grant does not authenticate a caller to the board.

## Optional limits for dedicated boards

The standard build reports `trusted-lan` in `GET /api/capabilities`. The
following optional build flags limit **all HTTP API clients equally**,
including the owner. The firmware checks this inside the shared request
guard. New routes are denied unless explicitly included.

| Build flag | Reported mode | HTTP requests the board permits |
| --- | --- | --- |
| Neither | `trusted-lan` | Existing web and API behaviour |
| `-DSCRIBE_HTTP_READ_ONLY` | `read-only` | GET capabilities, printer state, reduced printer list and print receipts |
| `-DSCRIBE_HTTP_LOCAL_PRINT` | `local-print` | Same reads plus POST /api/print-local and POST /api/printer/check |

These are experimental options for a separately provisioned board with
USB recovery available. Use **one** flag only. To build the read-only
variant without uploading it, run
`PLATFORMIO_BUILD_FLAGS="-DSCRIBE_HTTP_READ_ONLY" pio run -e s3-pcb-dev`.
Check that the flag is present in the compiler commands before deployment.
Use the normal build without either flag for USB recovery.

**Keep the standard build if you need the web interface or WiFi setup.**
Both restricted builds deny the setup API even in access-point mode.
Static pages may load, but web settings and maintenance calls are disabled.
Configure networking first. Neither mode changes physical button behaviour,
inbound MQTT subscriptions or scheduled jobs. Local-print mode allows any
client with HTTP access to submit local text and request a sensor check.
The MCP bridge requires the separate `paper-check` grant for a sensor check.
The caller confirms that waiting jobs may resume if paper is detected.
Only trusted-LAN mode exposes private queue contents and the sent slips, and
MCP requires the separate `queue` grant to read them.
These flags are a ceiling: an access key on such a board can do only what both
allow.

## Access keys

On the standard build each client can have its own key. Create one on
Settings → Automations, choose what it may do, and send it as `X-Scribe-Key`.
The board stores the key's SHA-256, name and grants, for up to eight clients.
It shows the key once, on the page that made it.

| Grant | What the board lets the key do |
| --- | --- |
| any key | GET capabilities, printer state, reduced printer list and print receipts |
| `local` | `POST /api/print-local` |
| `mqtt` | `POST /api/print-mqtt` to one online printer whose name no other shares |
| `buttons` | Read bindings. Change the action or effect of a press with no MQTT destination |
| `settings` | Read bindings and brightness. Change LED brightness |
| `memos` | Read and save memos |
| `events` | `GET /api/events` |
| `content` | Start riddle, joke, quote, quiz, news and poke jobs, and read its own jobs |
| `leds` | `POST /api/leds/test` and `/api/leds/off` |
| `paper-check` | `POST /api/printer/check` |
| `queue` | `GET /api/printer/queue` and `GET /api/sent-slips`, which holds the start of private messages |
| `access` | List keys and revoke one |

Every other route is refused to every key: general settings, WiFi, MQTT
credentials, diagnostics, power controls, the setup AP slip, marking sent slips
seen, and creating keys or changing grants. A new route stays refused until it is added to
`clientRoutes` in `src/web/http_access.h`. Settings changes must carry the
revision the client read, and are refused whole if any field is outside the
grant.

A key is held to its grants whether or not keys are compulsory. An unknown or
revoked key gets 401 and is never treated as a caller without one.

The names match the grants in the [managed setup](setup.md), and both apply:
a tool needs the grant in the local profile and in the key.

If the board can't read a stored key record, it refuses that key and lists it as
“Damaged key” with its slot number. Saving other settings leaves the record
alone. Revoke it to free the slot, then create a new key.

## Refuse callers without a key

“Refuse apps and scripts without a key” on the same page is off by default.
While it is off, clients without a key work exactly as before. Turned on, they
get 401. Three things never need a key:

- the board's own pages, so the owner can always turn it off or issue a key;
- the setup access point;
- buttons and prints that arrive over MQTT, which are not HTTP requests. Use
  the broker's access rules to limit who can publish to a printer.

Only a request that says it is the page can turn it on. A board still serving
an older page image therefore cannot lock its owner out.

## Move clients over

1. Flash the firmware and the web pages together. Nothing changes yet.
2. Create a key for each client: an [MCP profile](setup.md#use-an-access-key),
   a Shortcut, a script. Add it as the `X-Scribe-Key` header.
3. Use each client once. The page shows when each key was last used, and lists
   recent addresses still calling without one.
4. When that list stays quiet, turn on “Refuse apps and scripts without a
   key”. A client you missed appears in the list. Give it a key, or turn the
   setting off again.

## Revoke

Revoking saves the change before it answers. The next request with that key is
refused, and web requests run one at a time, so nothing new starts under it. A
slip or message already queued may still finish. Other clients are untouched.
If the save fails, the board says so and the key still works.

## What this does not stop

The pages have no login, by the owner's choice. The header that marks a page
request (`X-Scribe-Client: page`) is public, like `X-Scribe-Request`. A device
on your network, or an agent, that sets out to imitate the page can do whatever
the page can, including turning this off. Someone who can read your network
traffic can copy a key, because HTTP is not encrypted.

So keys hold the clients that use them to their limits, let you withdraw one,
and turn away scripts nobody gave a key to. They do not make an untrusted
network safe. Keep the board on a network you trust.

Closing that gap needs proof that a browser belongs to the owner, such as a
passphrase or a press of a button on the board, with a way back in if it is
lost. That is a decision for the owner and is not built.
