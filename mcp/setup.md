# Connect Scribe Evolution to an AI client

Use Node.js 22.7 or later on a computer that can reach the board on your
trusted network. Run the commands below from the repository root in a
shell such as Bash or Zsh. Keep the checkout in place. Your client will
launch the MCP server from this folder.

```sh
npm ci --prefix mcp
```

Replace `http://scribe-desk.local` in your client's commands with your board's
URL. On macOS, `node mcp/setup.js find` lists compatible boards on the local
network using Bonjour. On any platform, you can pass a known URL to
`node mcp/setup.js find http://scribe-desk.local` to check it without saving a
profile. For a virtual board, use `http://127.0.0.1:7382`.

Choose your client's setup below. You can set up multiple clients with
separate profiles, each with its own grants, contacts, routines and history.

## Claude Code

Install the Claude Code CLI before running these commands.

```sh
profile="$HOME/.config/scribe-evolution/claude-code/profile.json"
SCRIBE_PROFILE="$profile" node mcp/setup.js connect http://scribe-desk.local
claude mcp add --env "SCRIBE_PROFILE=$profile" --transport stdio --scope user \
  scribe-evolution -- "$(node -p 'process.execPath')" "$PWD/mcp/server.js"
```

Start a new Claude Code session and use `/mcp` to check that
`scribe-evolution` is connected. [Claude Code MCP setup](https://code.claude.com/docs/en/mcp)

## Claude Desktop

Create a profile and print the JSON for the local server.

```sh
profile="$HOME/.config/scribe-evolution/claude-desktop/profile.json"
SCRIBE_PROFILE="$profile" node mcp/setup.js connect http://scribe-desk.local
node -e '
  const { resolve } = require("node:path");
  const server = {
    command: process.execPath,
    args: [resolve("mcp/server.js")],
    env: { SCRIBE_PROFILE: process.argv[1] }
  };
  console.log(JSON.stringify({ mcpServers: { "scribe-evolution": server } }, null, 2));
' "$profile"
```

In Claude Desktop, open **Settings → Developer → Edit Config**. Add the
generated `scribe-evolution` entry inside `mcpServers`. If the configuration
is empty, paste the whole generated object. Keep any other server entries and
settings. Save the configuration, quit Claude Desktop fully, and reopen it.
Check that the Scribe Evolution tools appear in the tool picker.
[Claude Desktop local MCP setup](https://modelcontextprotocol.io/docs/develop/connect-local-servers)

## Codex

Install the Codex CLI before running these commands.

```sh
SCRIBE_PROFILE="" node mcp/setup.js connect http://scribe-desk.local
codex mcp get scribe-evolution
```

This uses the default profile and registers the server with Codex.
On macOS you can omit the URL if Bonjour finds exactly one compatible board.
Start a new Codex session after registration.
[Codex MCP setup](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

## Gemini CLI

Install Gemini CLI before running these commands.

```sh
profile="$HOME/.config/scribe-evolution/gemini/profile.json"
SCRIBE_PROFILE="$profile" node mcp/setup.js connect http://scribe-desk.local
gemini mcp add -e "SCRIBE_PROFILE=$profile" --transport stdio --scope user \
  scribe-evolution "$(node -p 'process.execPath')" "$PWD/mcp/server.js"
```

Start a new Gemini CLI session and use `/mcp` to check that
`scribe-evolution` is connected. [Gemini CLI MCP setup](https://geminicli.com/docs/tools/mcp-server/)

## Other local stdio clients

Create a profile and generate the launch settings.

```sh
profile="$HOME/.config/scribe-evolution/other/profile.json"
SCRIBE_PROFILE="$profile" node mcp/setup.js connect http://scribe-desk.local
node -e '
  const { resolve } = require("node:path");
  const server = {
    command: process.execPath,
    args: [resolve("mcp/server.js")],
    env: { SCRIBE_PROFILE: process.argv[1] }
  };
  console.log(JSON.stringify({ mcpServers: { "scribe-evolution": server } }, null, 2));
' "$profile"
```

In your client's MCP settings, add a local **stdio** server named
`scribe-evolution`. If it accepts `mcpServers` JSON, merge the new entry into
that object. Otherwise enter the generated `command`, `args` and `env`
values in the client's format. Keep the absolute paths and the
`SCRIBE_PROFILE` environment variable. Restart the client and check its
server or tool list.
[MCP stdio transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports#stdio)

## Try a preview

In a new session with your client, ask “Find my Scribe Evolution and tell me
what you can do. Preview a shopping list without printing.” A new profile
enables discovery, status, capabilities, preview and print receipt queries.
See [how layout and paper estimates work](capabilities.md).

## Choose what the agent may do

Run these commands yourself from the repository root. Set `profile` to the
path registered with the client you want to change. For the default Codex
profile, use `profile=""`. For another client, copy the matching `profile=`
line from its setup above.

```sh
SCRIBE_PROFILE="$profile" node mcp/setup.js show
SCRIBE_PROFILE="$profile" node mcp/setup.js allow local
SCRIBE_PROFILE="$profile" node mcp/setup.js revoke local
SCRIBE_PROFILE="$profile" node mcp/setup.js history
```

Run `allow` when you want to grant a permission, or `revoke` when you want
to withdraw it. Each profile change invalidates previous managed sessions
using that profile. Start a new client session and restart any listener
that uses it. A request the board has already accepted may still complete.

| Grant | What it enables |
| --- | --- |
| local | Print a preview on this board |
| paper-check | Run a local paper sensor check with confirmation that waiting jobs may resume |
| queue | Read the private contents of waiting slips, and the list of slips sent to other printers, on a trusted-LAN board |
| mqtt | Send a preview to a saved contact |
| events | Read gestures configured as agent events |
| buttons | Read settings and change eligible local button bindings |
| settings | Read settings and adjust LED brightness |
| memos | Read and edit memo templates |
| leds | Play or stop LED effects |
| content | Generate built-in content, including online feeds |
| access | List the board's access keys and revoke one. Needs an access key with this grant |

Older profiles can still be loaded. The retired `paid` grant is ignored.

Use a trusted network. Local permissions govern this managed MCP server.
They do not limit other programs that call the board. An access key does.
A process with local profile write access can change grants. See the
[permission design](permissions.md) and [route coverage](operations.md).

## Use an access key

An [access key](permissions.md#access-keys) makes the board itself hold this
client to what you allow, and is needed once the board refuses clients without
one. On the board's Settings → Automations page, create a key with the same
grants as the profile. Copy it, then run this with your board's URL. The key
is read from standard input, so it stays out of your shell history. On macOS:

```sh
pbpaste | SCRIBE_PROFILE="$profile" node mcp/setup.js connect http://scribe-desk.local --key
```

Elsewhere, replace `pbpaste` with your clipboard command. This checks the key
against the board and saves it in the profile, which only your account can
read. It works for a new or an existing profile. The key belongs to that address: if
the board's URL changes, run the command again with the key. `show` reports whether a key
is saved, never the key. `node mcp/setup.js forget-key` removes it.

Programs set up by environment variables, such as the
[standalone listener](listener.md) and [build results](build-result.md), read
the key from `SCRIBE_KEY`.

## Save a contact

Use `node mcp/setup.js find` on macOS, or pass the URL of your local board, for
the current online list. Verify the intended printer with its owner. Use its
exact advertised ID. For example, the virtual board advertises studio as
abc2. Keep using the `profile` selected above.

```sh
SCRIBE_PROFILE="$profile" node mcp/setup.js contact Andy abc2
SCRIBE_PROFILE="$profile" node mcp/setup.js allow mqtt
```

Try “Preview a message to Andy asking what we're doing for our holidays.”
Unknown, offline, renamed or duplicate destinations are refused. To remove
the contact, run `SCRIBE_PROFILE="$profile" node mcp/setup.js forget Andy`.
The MQTT topic uses a name, so every subscriber to the same topic can
receive a message.

## Run a time-limited briefing

Assign the **Agent event** action on the board to the desired button and
gesture. Leave its MQTT topic blank. The following example creates a paused
two-hour routine using a prepared text file. Check the path and details
before resuming. Use an existing plain UTF-8 file of up to 1,000 bytes.

```sh
SCRIBE_PROFILE="$profile" node mcp/setup.js allow local events
SCRIBE_PROFILE="$profile" node mcp/setup.js routine 2 long /absolute/path/briefing.txt 2
SCRIBE_PROFILE="$profile" node mcp/setup.js show
SCRIBE_PROFILE="$profile" node mcp/setup.js resume
SCRIBE_PROFILE="$profile" node mcp/listener.js --profile
```

Keep the listener running. To stop it, set the same `profile` in another
terminal and run `SCRIBE_PROFILE="$profile" node mcp/setup.js pause`.
To restart, resume and launch the listener again. Use
`SCRIBE_PROFILE="$profile" node mcp/setup.js remove-routine` to forget it.
Each profile stores one managed file routine at a time, for 1 to 24 hours.
For on-demand Shortcuts or local calendar, weather and task summaries use the
[standalone listener](listener.md).

## Local files and removal

The default profile lives in
`~/Library/Application Support/Scribe Evolution/profile.json` on macOS or
`~/.config/Scribe Evolution/profile.json` elsewhere. For any profile, the
adjacent history records time, tool name and outcome. It rotates at 64 KiB
and keeps one previous file. It omits arguments, slip text and memo contents.

With `SCRIBE_PROFILE` set to an absolute path, `connect` prepares the
selected profile and you handle registration. To register a custom profile
with Codex specifically, use `SCRIBE_PROFILE="$profile" node mcp/setup.js register`.
This command refuses to replace an existing entry.

To disconnect a client, remove its registration and end its running
sessions. Stop any listeners using the profile when you no longer need them.

- Claude Code. Run `claude mcp remove scribe-evolution --scope user`.
- Claude Desktop. Remove the `scribe-evolution` entry under `mcpServers`
  and restart the app.
- Codex. Run `codex mcp remove scribe-evolution`.
- Gemini CLI. Run `gemini mcp remove scribe-evolution --scope user`.
- Other clients. Remove the server entry from the client's MCP settings.

Removing a registration leaves its local profile and history files in place.
Removing the profile invalidates any running managed server using it.
