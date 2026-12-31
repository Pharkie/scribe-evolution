# Scribe Evolution agent API

Use the [OpenAPI 3.1 contract](agent-api.yaml) for discovery, local printing,
MQTT publication, status, settings and button events over HTTP. Use the
[MCP bridge](../mcp/README.md) to connect Codex or another MCP client.

Address the board by IP or its registered mDNS hostname. Send
`X-Scribe-Request: 1` on every API request and use
`Content-Type: application/json` for JSON bodies. Request bodies can be at
most 8 KiB. The board checks the Host header and, when supplied, Origin and
Sec-Fetch-Site. The header is public and the web pages have no login. By
default anyone who can reach the board and satisfy the guard can use the HTTP
API. A client can carry an [access key](#access-keys), which limits it to what
the owner chose. The MCP bridge enables discovery and previews by default. Its `local` and
`mqtt` grants independently enable the corresponding print tools.

Use `device.httpAccess` to check the board's [HTTP limits](../mcp/permissions.md).
A 404 on the capabilities route indicates older firmware. Only in that case
does the bridge request the full settings document to obtain this metadata.

## Access keys

The owner creates a key for each client on Settings → Automations and picks
its grants. Send it on every request:

```sh
curl --fail-with-body --request POST http://scribe-desk.local/api/print-local \
  --header 'X-Scribe-Request: 1' \
  --header 'X-Scribe-Key: scr_...' \
  --header 'Content-Type: application/json' \
  --data '{"message":"Milk and bread"}'
```

- A key is always held to its grants, even while keys are optional. Try a
  client with its key before the owner makes keys compulsory.
- Without a key, everything works as before until the owner turns on “Refuse
  apps and scripts without a key”. After that such a request gets 401.
- 401 means the key is missing, unknown or revoked. 403 means the key does
  not have the grant. Don't retry either, and never retry without the key.
- With a key, `GET /api/capabilities` reports `httpAccess: "access-key"` and
  its `keyGrants`. `GET /api/config` answers a short view: the revision, and
  brightness and button bindings with the `settings` or `buttons` grant. MQTT
  topics appear only as `shortMqttConfigured` and `longMqttConfigured`.
- `POST /api/config` with a key must carry `ifSettingsRevision`.
- `POST /api/print-mqtt` with a key reaches only one online printer whose name
  no other printer shares.
- A content job can be read only with the key that started it.

[What each grant opens, and what keys do not stop](../mcp/permissions.md).
Keep a key out of URLs, logs and shared files. HTTP is not encrypted, so
someone who can read your network traffic can copy it.

## Print and verify

1. Read `GET /api/capabilities` for the local printer ID, name, UTF-8 byte limit
   and print tracking support. Use `GET /api/printer` to check the local
   cached paper state, power guard and queue. A true `leftOff` blocks local
   submission. Show `printBlockedReason` and wait for a new explicit request.
2. For MQTT, use `GET /api/printers` to check the contact's advertised ID and
   name. Routing uses the name in the MQTT topic. A shared name can deliver
   the message to multiple subscribers. Use a uniquely named configured
   contact and keep the selected route if discovery fails.
3. When `device.printTracking` is true, generate a fresh UUID for a new
   print and include it as `requestId` in the POST. A successful POST
   returns an empty 200. Reuse the exact serialized payload and ID to refer
   to the same request. Once a request passes the route checks, a retained
   duplicate returns 200 without a second enqueue, and reuse for a different
   payload or route returns 409.
4. Read `GET /api/print-status?id=<UUID>` on the accepting board, including
   after an uncertain POST. `queued` means work remains pending, `sent`
   means the local write completed, `published` means the MQTT publish
   succeeded, and `failed` means the asynchronous operation failed.
   Physical printing and remote delivery remain unverified.

   The [receipt protocol](mqtt-receipts.md) is built but switched off. With it
   on, a slip for another printer can also report these states:

   | State | Known | Paper | Send again? | Can change? |
   | --- | --- | --- | --- | --- |
   | `offline` | Nothing sent | No | Only if the user asks | No |
   | `unconfirmed` | No reply in ten seconds | Might still print | Never automatically | Yes, by a late receipt |
   | `accepted` | In the other printer's queue | Not yet, or not reported | No | Yes |
   | `held` | Waiting for that printer | Not yet, or not reported | No. No action needed | Yes |
   | `full` | Nothing queued | No | Only if the user asks | No |
   | `sent` | That printer finished writing it | Physical output unknown | Only if the user asks | No |
   | `failed` | Stopped, or could not take it | Might be partial | Never automatically | No |
   | `conflict` | ID used with other content; new request rejected | Not from this request | Only if the user asks | No |

   `published` can turn into one of these in the first ten seconds.
   `POST /api/print-mqtt` then also answers 503 for a printer known to be
   offline and 400 for a heading over 100 characters. Nothing is sent.

On boards with the fresh paper check, each local job runs a sensor check
before writing print data. The board waits at least one second after the
last byte before the next job. The queue holds up to eight jobs in RAM,
including the active job. An `out` reading pauses transmission. While jobs
are waiting, the board checks every five seconds and resumes one job at a
time when paper is detected. A missing sensor response before transmission
holds the job while automatic checks back off to at most 30 seconds. A transmission failure latches a
printer fault. Require a new explicit request before printing a slip again
after a failed or uncertain transmission.

The board keeps up to 16 tracked jobs in RAM. Waiting jobs keep their
entries, and a new request can evict the oldest completed entry. Restarting
the board clears this history. An unknown ID returns 404, which leaves the
outcome uncertain after a lost response. Require a new explicit print request
after a failed or uncertain result. Legacy firmware accepts the untracked
print workflow with an empty 200 on queue acceptance.

## Check the paper sensor

`GET /api/printer` reads cached status. `out` means “Paper out or lid open.
Check the paper roll and close the lid.” `in` means paper was detected and
leaves lid closure unconfirmed. `unknown` means there is no known reading.
`error` means the printer could not be checked. A paired printer checks
automatically while idle, with a longer interval after a failed reading,
and checks again just before each print. Waiting slips resume when paper
is detected.

When `device.paperCheck` is true and the user requests a fresh reading,
explain that waiting slips can print when paper is detected and confirm
they may resume. Send `POST /api/printer/check` with `{}`. An empty 200 means the board
accepted the check. Read `GET /api/printer` about twice per second for up to
12 seconds until `checking` is false. The result reports `paper` and
`paperCheckedAtMs` in milliseconds since boot, or null when unavailable.
The manual check is available under trusted-LAN and local-print HTTP policy.
The MCP bridge requires the separate `paper-check` grant and
`confirm: true` in the tool call. After a failed
job, request each replacement print explicitly.

## Read waiting jobs

When `device.printQueue` is true, `GET /api/printer/queue` lists the source
and text of local jobs awaiting transmission. This is a private snapshot
refused by restricted builds and to an access key without `queue`. Use `GET /api/printer` for the
count. The MCP bridge exposes `list_print_queue` with the separate `queue`
grant. Handle job text as private data.

## Read sent slips

`GET /api/sent-slips` lists the last 16 slips sent to other printers, from the
page, the API and the buttons, with what became of each. It needs the receipt
protocol, which is switched off: until then it answers `"receipts": false` and
`"slips": null`. Treat `what` and `to` as private data. The MCP bridge exposes
it as `list_sent_slips`, with the `queue` grant. An access key needs that grant
too, and restricted builds refuse the list. `POST /api/sent-slips/seen`
with `{"upTo": revision}` is what the home page sends when its list is opened.
No access key may call it.

## Change settings

Read `GET /api/config`, review the intended change against the current
values, then send only the changed fields plus `ifSettingsRevision` from
`device.settingsRevision`. A stale revision receives 409. Read current
settings and review the change again before retrying. Older firmware and the
existing UI use updates without this precondition. The revision is opaque.

The response to a successful save is usually empty. When WiFi changes the
board returns `{"restart":true,"reason":"wifi_change"}` and restarts. A
configuration read exposes credential presence flags. The
[settings field registry](../src/web/config_field_registry.cpp) and
[web server notes](../src/web/CLAUDE.md) describe validation, fixed pins and
secret handling in detail.

With the MCP `settings` grant, the bridge limits writes to LED brightness
and eligible local button bindings. It redacts button MQTT destinations and
offers a reviewed preview, apply and bounded undo flow. The broader device
settings remain available in the UI.

## Read button events

Poll `GET /api/events` on the local board for up to 16 recent button
events in oldest-first order. An `AGENT_EVENT` binding emits an event
when its MQTT topic is empty. The response includes the printer ID, boot
ID, latest sequence, board uptime, and each event's sequence, button,
press and uptime.

The board returns a snapshot on each request. Start by recording its
current sequence so the listener starts with future presses. Keep that
cursor locally, detect missing sequences when the buffer rolls over, and
start a fresh baseline when the boot ID changes. The MCP `events` grant
enables `read_button_events`. See the [listener guide](../mcp/listener.md).

## Memo revision checks

When `device.memoRevisionChecks` is true, a `POST /api/memos` can carry
the current `ifSettingsRevision` alongside the changed memo template.
The writer checks the revision under the same lock as the update. A stale
request returns 409. The MCP editor requires this capability.

## Manage access keys

`GET /api/access` lists clients by name with their grants, milliseconds since
last use (null if not since the board started) and up to four recent addresses
that called without a key. It never returns a key. `POST /api/access/revoke`
with `{"name":"Shortcuts"}` stops that client at once. Both need a key with the
`access` grant. Creating a key, changing grants and making keys compulsory are
for the owner, on the Automations page. A slip the board had already queued
when a key was revoked still prints.

## Other routes used by the UI

These routes use the same HTTP guard. The table describes the device
operations beyond the core print contract. See [MCP tools and owner exceptions](../mcp/operations.md).

| Route | UI operation |
| --- | --- |
| `POST /api/content/{type}` | Start a content job for riddle, joke, quote, quiz, news, poke or user message. Some generators use an online service. The response is 202 with a job ID. |
| `GET /api/jobs/{id}` | Poll a content job for pending, done or failed. Finished results expire. |
| `GET /api/memo/{1–4}`, `GET /api/memos`, `POST /api/memos` | Read one memo, read all four or save memo templates. |
| `GET /api/diagnostics` | Read firmware, heap, flash, uptime and hardware diagnostics. |
| `GET /api/wifi-scan`, `POST /api/test-wifi` | Scan nearby WiFi networks or test joining a network. The connection test is available in setup mode. |
| `GET /api/setup`, `POST /api/setup` | Read or save initial setup in access-point mode. Saving schedules a restart. |
| `POST /api/test-mqtt` | Test broker settings. |
| `POST /api/leds/test`, `POST /api/leds/off`, `POST /api/leds/power-cycle` | Preview an LED effect, switch off the strip or queue an LED power cycle. |
| `POST /api/printer/power-cycle`, `POST /api/print-ap-details` | Power cycling disabled (409). AP slip refused during lockout (503). |
