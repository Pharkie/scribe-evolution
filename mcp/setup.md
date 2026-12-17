# Connect Scribe Evolution to Codex

On a Mac with Node.js 22.7 or later and the Codex CLI installed, open the
repository root. Keep the checkout in place. Codex will launch the server
from this folder.

```sh
npm ci --prefix mcp
node mcp/setup.js connect
```

The command looks for Scribe Evolution HTTP services using Bonjour, checks
that the capabilities and printer list agree on the local printer ID,
and registers the one matching board with Codex. For multiple boards,
pass the selected origin, for example
`node mcp/setup.js connect http://scribe-desk.local`. On other operating
systems supply the URL explicitly. Use `node mcp/setup.js find` to list
boards without saving anything. A virtual board works too, at
`http://127.0.0.1:7382`.

In a **new Codex session**, try “Find my Scribe Evolution and tell me what
you can do. Preview a shopping list without printing.” The initial profile
enables discovery, status, capabilities, preview and print receipt queries.
See [how layout and paper estimates work](capabilities.md).

## Choose what the agent may do

Run the commands below as the owner. Each profile change invalidates
previous managed sessions. Start a new Codex session to pick up the changes.
A request the board has already accepted may still complete.

```sh
node mcp/setup.js show
node mcp/setup.js allow local buttons events
node mcp/setup.js revoke buttons
node mcp/setup.js history
```

| Grant | What it enables |
| --- | --- |
| local | Print a preview on this board |
| paper-check | Run a local paper sensor check with confirmation that waiting jobs may resume |
| queue | Read the private contents of waiting slips on a trusted-LAN board |
| mqtt | Send a preview to a saved contact |
| events | Read gestures configured as agent events |
| buttons | Read settings and change eligible local button bindings |
| settings | Read settings and adjust LED brightness |
| memos | Read and edit memo templates |
| leds | Play or stop LED effects |
| content | Generate built-in content, including online feeds |

Older profiles can still be loaded. The retired `paid` grant is ignored.

Use a trusted network. Local permissions govern this managed MCP server.
The board's HTTP API and other clients remain independently accessible.
A process with local profile write access can change grants. See the
[permission design](permissions.md) and [route coverage](operations.md).

## Save a contact

Use `node mcp/setup.js find` for the current online list. Verify the intended
printer with its owner. Use its exact advertised ID. For example, the
virtual board advertises studio as abc2.

```sh
node mcp/setup.js contact Andy abc2
node mcp/setup.js allow mqtt
```

Try “Preview a message to Andy asking what we're doing for our holidays.”
Unknown, offline, renamed or duplicate destinations are refused. To remove
the contact use `node mcp/setup.js forget Andy`. The MQTT topic uses a
name, so every subscriber to the same topic can receive a message.

## Run a time-limited briefing

Assign the **Agent event** action on the board to the desired button and
gesture. Leave its MQTT topic blank. The following example creates a paused
two-hour routine using a prepared text file. Check the path and details
before resuming. Use an existing plain UTF-8 file of up to 1,000 bytes.

```sh
node mcp/setup.js allow local events
node mcp/setup.js routine 2 long /absolute/path/briefing.txt 2
node mcp/setup.js show
node mcp/setup.js resume
node mcp/listener.js --profile
```

Keep the listener running. Use `node mcp/setup.js pause` in another terminal
to stop it. To restart, resume and launch the listener again. Use
`node mcp/setup.js remove-routine` to forget it. Only one managed file routine
is stored at a time, for 1 to 24 hours. For on-demand Shortcuts or local
calendar, weather and task summaries use the [standalone listener](listener.md).

## Local files and removal

The owner profile lives in `~/Library/Application Support/Scribe Evolution/profile.json`
on macOS or `~/.config/Scribe Evolution/profile.json` elsewhere. The adjacent
history records time, tool name and outcome. It rotates at 64 KiB and keeps
one previous file. It omits arguments, slip text and memo contents.

Set `SCRIBE_PROFILE` to an alternative absolute path for a separate profile.
In this mode `connect` prepares the profile without registering it.
Use `node mcp/setup.js register` to register it. Registration refuses to
replace an existing entry. Remove the registration with
`codex mcp remove scribe-evolution`, end running sessions and stop listeners.
Removing the registration leaves local files in place. Removing the
profile invalidates the running managed server.
