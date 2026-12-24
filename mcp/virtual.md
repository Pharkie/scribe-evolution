# Try Scribe Evolution in Codex without a printer

This test board listens on this computer only. It displays slip text in the
terminal and keeps it in memory. Use fictional messages. No request goes to a
physical printer or an MQTT broker.

## Start the board

From the repository root with Node.js 22.7 or newer, run

```sh
npm ci --prefix mcp
node mcp/virtual.js
```

Keep that terminal open. The local printer is **desk** (ID `abc1`). The
simulated remote printer is **studio** (ID `abc2`). Try this from a second
terminal in the same directory to see a slip appear immediately.

```sh
SCRIBE_URL=http://127.0.0.1:7382 node mcp/build-result.js \
  --project Example --run-id sample-1 --result passed --printer-id abc1 --send
```

Repeat the command. The same run ID returns its existing receipt. In the
first terminal, type `2 long` to record a button gesture. Type `reboot` to
clear receipts and events while keeping saved bindings, or `quit` to
discard the whole session.

To try the [receipt states](../docs/mqtt-receipts.md), which boards do not send
yet, type `receipt held` (or `unconfirmed`, `full` and so on) in the virtual
printer's terminal. Later slips for **studio** report that state, and
`offline`, `full` and `conflict` show no slip. `receipt off` returns to
`published`. `offline` makes the next send to studio fail with a 503, until
`online`.

## Connect a test client

Use a separate name to keep the test board distinct from a real device.
This command registers a persistent MCP entry until you remove it.

```sh
codex mcp add scribe-evolution-demo \
  --env 'SCRIBE_URL=http://127.0.0.1:7382' \
  --env 'SCRIBE_ALLOW=local,mqtt,settings,events' \
  --env 'SCRIBE_CONTACTS=[{"alias":"Andy","name":"studio","printerId":"abc2"}]' \
  -- "$(command -v node)" "$(pwd -P)/mcp/server.js"
```

Start a new Codex session. Ask it to use only **scribe-evolution-demo**.
Try these prompts.

- “Print a shopping list on desk and check the receipt.”
- “Send Andy a message saying ‘What are we doing for our holidays?’”
- “Assign a short press on button 1 to an agent event.” Then type
  `1 short` in the simulator and ask Codex to read the button events.
- “Undo that last button assignment.”

To test an unattended briefing, point the [listener](listener.md) at
`http://127.0.0.1:7382` with ID `abc1`. Start it before typing `2 long`.
Use a sample file rather than private calendar data.

Remove the test registration with `codex mcp remove scribe-evolution-demo`
and close the test session when finished.

## What this covers

The simulator supports discovery, paper-in status, manual paper checks, local
and named MQTT
message capture, 16 tracked receipts, the MCP settings subset and the
latest 16 button events. Transport results complete immediately. Non-event
button actions are stored but do not run. It does not emulate printer
layout, UART timing, power, real broker delivery or hardware faults.
