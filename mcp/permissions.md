# MCP permissions and board enforcement

The [managed setup](setup.md) controls which actions the local MCP server
accepts. Current firmware uses a trusted LAN model. Its request guard checks
the host, browser origin, required header and request format. A client on the
LAN can call the same firmware API directly. Keep the board on a trusted
network and keep its HTTP port off the public internet. A printer ID or local
grant does not authenticate a caller to the board.

## Proposed board permissions

Add authentication to the existing request guard and require a capability
for each protected operation. Apply the same policy to requests from
Codex, the device web interface and direct HTTP clients. Keep the existing
host, origin, body-size and rate checks. Use a separate owner identity for
pairing, network settings, device maintenance and issuing grants.

| Capability | Board API enforcement |
| --- | --- |
| Discovery | Return printer identity and limits, paper state and online status through a narrow read response. Keep general configuration, memos and diagnostics owner-only. |
| `local` | Permit `POST /api/print-local` with validated text. Require the same grant for any equivalent local text-print path. |
| `mqtt` | Permit `POST /api/print-mqtt` for owner-approved destination IDs. Resolve each ID against current discovery on the board, verify the approved name and uniqueness, then build the topic on the board. Keep raw topic publishing owner-only. |
| `buttons` | Permit an allowlisted patch to the action or effect for one press on one physical button. Require a matching settings revision and a binding with no MQTT destination. |
| `settings` | Permit a validated LED brightness patch with a matching settings revision. |
| `events` | Permit `GET /api/events`. Keep event reads independent of editing a button binding. |

For `buttons` and `settings`, provide a redacted read view of bindings and
brightness. Guard the payload of `POST /api/config` at the save boundary.
Allow scoped clients only their field paths and supported values. Reject
unknown fields, extra sections and mixed-scope patches before applying any
changes. Compare the board's current revision and enforce binding restrictions
under the same settings lock as the write.

Classify equivalent handlers by their actual side effect. In particular,
`POST /api/content/user-message` and other content routes with a print target
must use the same print capability and destination checks. Keep external
generation, `/api/print-ap-details`, memo changes, MQTT tests, AI tests,
and printer or LED power controls owner-only. Associate print tracking and
job polling with the credential that created the request, with owner visibility
for troubleshooting. Keep inbound MQTT controls separate and use broker ACLs
that limit who can publish to each printer's print topic.

## Pairing, grants and revocation

1. Bootstrap the owner through physical access, such as a one-time pairing
   code issued over USB. Bind web sessions to the owner with short expiry
   and use an authenticated, encrypted transport before issuing credentials
   over the network. If TLS terminates at a trusted gateway, isolate the board
   behind it so peers cannot reach the cleartext origin directly.
2. Let the owner issue and name a distinct, expiring credential for each
   client. Start each credential with discovery only. The owner selects
   additional capabilities and, for MQTT, each approved printer ID and
   advertised name. Show the credential once and store only its verifier
   and grant record on the board. Keep the original credential in the
   client's credential store.
3. Match the credential on every guarded action. Recheck revocation and
   destination scope at enqueue or save and before executing queued actions.
   Serialize the final authorisation and the action's start with revocation
   so nothing new starts under a revoked grant after revocation completes.
   Physical prints or publishes that have already started may still finish.
   Record the credential label, action, time and result without text, topics,
   tokens or settings values.

## Migration

Ship the new firmware and web assets together. Preserve stored settings.
Keep a visible legacy trusted-LAN mode during the upgrade window for
existing browsers, Shortcuts and listeners. Pair the owner, verify recovery
over USB, issue per-client credentials and migrate each caller to the
protected routes. MCP should require successful protected-mode discovery
and supply its credential over the authenticated connection.

Enable enforcement only after migrating the owner interface and required
clients. In enforced mode, remove anonymous access across all equivalent
routes and refuse automatic fallback to legacy calls. Re-entering legacy
mode or recovering an owner credential requires physical access. New
installations start in pairing mode. Verify owner and scoped-client flows,
entitlement failures on direct HTTP calls, and rejection of anonymous
requests, revoked credentials and equivalent routes before retiring legacy
mode.
