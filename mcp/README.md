# Scribe Evolution MCP

[Schedule a local slip from your own device](schedule.md) or [connect Codex](setup.md).

Codex runs this server over standard input and output. The server talks to a
Scribe Evolution board over HTTP. Use Node.js 22.7 or later and run the setup
commands from the repository root. Replace the example URL with your board's
origin. The computer running Codex needs to be able to reach it.

## Try it without a printer

Run `npm ci --prefix mcp` and then `node mcp/demo.js`. A simulated long press
generates a morning briefing. A simulated [build completion](build-result.md)
queues another slip. Both use fictional data and an in-memory board.

For an interactive test, [start the virtual printer](virtual.md) with
`node mcp/virtual.js`. It accepts the same MCP bridge and lets you inspect
local and simulated remote slips in the terminal.

## Connect automatically

From the checkout, run `npm ci --prefix mcp` then `node mcp/setup.js connect`.
On macOS this finds the board with Bonjour and registers a read-only Codex
connection. Start a new Codex session. See [managed setup](setup.md) for
permissions, named contacts and routines.

## Manual discovery setup

```sh
npm ci --prefix mcp
repo="$(pwd -P)"
node_bin="$(command -v node)"
codex mcp add scribe-evolution \
  --env 'SCRIBE_URL=http://scribe-demo.local' \
  -- "$node_bin" "$repo/mcp/server.js"
```

Start a new Codex session and ask “Which Scribe Evolution printers are online?”
`list_printers` reports the local printer, the remote printers your board has
discovered over MQTT, configured contacts and enabled permissions. With the
configuration above, `preview_print` can show the exact text and paper status
for a local preview. Both write tools are disabled.

## Enable printing and messaging

Use discovery to get a remote printer's exact advertised name and printer ID.
Pick a contact alias and replace the fictional values in the command below.
Run this from the repository root using the same `repo` and `node_bin` variables
from above.

```sh
codex mcp remove scribe-evolution
codex mcp add scribe-evolution \
  --env 'SCRIBE_URL=http://scribe-demo.local' \
  --env 'SCRIBE_ALLOW=local,mqtt' \
  --env 'SCRIBE_CONTACTS=[{"alias":"Andy","name":"example-studio","printerId":"0000a1b2"}]' \
  -- "$node_bin" "$repo/mcp/server.js"
```

Start a new Codex session after changing the registration. Use
`SCRIBE_ALLOW=local` for local printing only or `SCRIBE_ALLOW=mqtt` for remote
messages only. Omit `SCRIBE_CONTACTS` for local-only use. The MQTT route
requires your board to be configured for MQTT and to see the contact online.
Keep contact mappings in your local Codex configuration.

Add the independent `paper-check` grant to enable an on-demand local sensor
check on supported boards. A paper-detected result can resume waiting
slips, so the check requires user confirmation. Default status reads show
the waiting count. The separate `queue` grant gives access to waiting
slip contents and the sent slips on trusted-LAN boards.
See the [paper status and check guide](capabilities.md).

Try “Print a shopping list on my local Scribe Evolution” or “Send Andy a message
saying What are we doing for our holidays?” A preview shows the target, paper
status and exact plain text. With the route enabled, the preview also supplies
a single-use ID valid for two minutes. Codex uses it with `print_local` or
`send_message` when you request the action. Text must fit the board's reported
limit in UTF-8 bytes.

An unknown alias, an offline or renamed contact, or a shared printer name
blocks an MQTT send. A local printer switched off after a fault also blocks
printing. Paper status can be unavailable for a remote printer. A print can
receive a 503 when the queue is full or the printer is blocked. Supported
boards check the sensor just before sending each job. Paper out or an open
lid pauses waiting slips until the board detects paper again. A `queued` result
means the board accepted the request. Delivery and physical printing remain
unconfirmed. If the outcome is failed or uncertain, read the receipt and
require a new explicit print request.

The receiver prints `MESSAGE from Andy` for an owner named Andy, or
`MESSAGE from remote [unidentified]` if the name is missing or blank.
A sender name is a label supplied by the publisher, not proof of identity.
MQTT routes by printer name. The bridge checks the ID and name against discovery
before sending, but other subscribers to the same topic may also receive it.
Use a trusted broker and network. Permissions here apply only to this MCP server. An
[access key](permissions.md) makes the board enforce them too.
Remove its registration with `codex mcp remove scribe-evolution` and end active
sessions to stop using it.

## Check an outcome or use the physical buttons

On firmware reporting `tracking: true`, the preview ID doubles as the print
request ID. Use `get_print_status` with that ID after a send, even when the
HTTP response was lost. The answer says whether the state is `final`, what
is `known`, whether `paper` may have come out and whether to `resend`. The
last 16 slots live in RAM. An expired or unknown
result leaves delivery uncertain. See the [HTTP contract](../docs/agent-api.md).

Add `buttons` or `settings` to `SCRIBE_ALLOW` for [button or brightness changes](settings.md).
Add `events` to read opt-in button presses with `read_button_events`. The
[briefing listener](listener.md) runs separately for unattended workflows and
needs its own explicit configuration.

For a physical gesture without a connected printer, use the
[read-only button check](button-check.md). It displays the result locally.

## Run tests

```sh
npm test --prefix mcp
```

The tests use a simulated board and require no printer or MQTT broker.
