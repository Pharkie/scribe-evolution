# Scribe Evolution agent API

Use the [OpenAPI 3.1 contract](agent-api.yaml) for discovery, local printing,
MQTT publication, status, settings and button events over HTTP. Use the
[MCP bridge](../mcp/README.md) to connect Codex or another MCP client.

Address the board by IP or its registered mDNS hostname. Send
`X-Scribe-Request: 1` on every API request and use
`Content-Type: application/json` for JSON bodies. Request bodies can be at
most 8 KiB. The board checks the Host header and, when supplied, Origin and
Sec-Fetch-Site. The header is public and the firmware has no login or roles.
Anyone who can reach the board and satisfy the guard can use the HTTP API.
The MCP bridge enables discovery and previews by default. Its `local` and
`mqtt` grants independently enable the corresponding print tools.

Use `device.httpAccess` to check the board's [HTTP limits](../mcp/permissions.md).
A 404 on the capabilities route indicates older firmware. Only in that case
does the bridge request the full settings document to obtain this metadata.

## Print and verify

1. Read `GET /api/capabilities` for the local printer ID, name, UTF-8 byte limit
   and print tracking support. Use `GET /api/printer` to check the local
   paper state, power guard and queue. Paper out or printer error can hold
   an accepted job in the queue.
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

The board keeps up to 16 tracked jobs in RAM. Waiting jobs keep their
entries, and a new request can evict the oldest completed entry. Restarting
the board clears this history. An unknown ID returns 404, which leaves the
outcome uncertain after a lost response. Avoid automatically sending a new
print after an uncertain outcome. Legacy firmware accepts the untracked
print workflow with an empty 200 on queue acceptance.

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

## Other routes used by the UI

These routes use the same HTTP guard. The table describes the device
operations beyond the core print contract. See [MCP tools and owner exceptions](../mcp/operations.md).

| Route | UI operation |
| --- | --- |
| `POST /api/content/{type}` | Start a content job for riddle, joke, quote, quiz, news, poke, Unbidden Ink or user message. Some generators use an online service or AI credit. The response is 202 with a job ID. |
| `GET /api/jobs/{id}` | Poll a content or AI test job for pending, done or failed. Finished results expire. |
| `GET /api/memo/{1–4}`, `GET /api/memos`, `POST /api/memos` | Read one memo, read all four or save memo templates. |
| `GET /api/diagnostics` | Read firmware, heap, flash, uptime and hardware diagnostics. |
| `GET /api/wifi-scan`, `POST /api/test-wifi` | Scan nearby WiFi networks or test joining a network. The connection test is available in setup mode. |
| `GET /api/setup`, `POST /api/setup` | Read or save initial setup in access-point mode. Saving schedules a restart. |
| `POST /api/test-mqtt` | Test broker settings. |
| `POST /api/test-chatgpt` | Test a supplied or stored OpenAI key. The response is 202 with a job ID. |
| `POST /api/leds/test`, `POST /api/leds/off`, `POST /api/leds/power-cycle` | Preview an LED effect, switch off the strip or queue an LED power cycle. |
| `POST /api/printer/power-cycle`, `POST /api/print-ap-details` | Queue a printer power cycle or print fallback access-point credentials. |
