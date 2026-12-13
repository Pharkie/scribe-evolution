# Print a briefing from a hardware button

With current firmware, open the board's **Buttons** settings page. Choose a
button and press length, select **Agent event (leave MQTT blank)** and save.
Use the printer ID reported by `list_printers` or `read_settings`. Use a
trusted local network and a board address reserved for this printer.

## Choose one source

The listener supports three ways to produce a slip. Set exactly one of the
source variables below. Try `node mcp/demo.js` for a completely offline
example with fictional data.

### Run a Mac Shortcut on each press

Create a Shortcut called **Morning slip** in Shortcuts. Use a dedicated
routine that only reads the sources you choose and returns plain text.
For example, find the next three calendar events today, get current weather
for your chosen location and find three incomplete reminders. Combine
the time and title of each event, the forecast and reminder titles in a
Text action. Return the resulting text. An optional AI summary step inside
the Shortcut can use the provider you choose. Only include information
you are willing to share with it and print on paper.

Run the Shortcut manually once to review its actions and grant any needed
permissions. Avoid prompts or interactive selections. Keep the output
within 1,000 UTF-8 bytes. A press can invoke **every action** in that
Shortcut, including actions you add later. Choose a unique name.

```sh
export SCRIBE_LISTENER_SHORTCUT='Morning slip'
export SCRIBE_ALLOW_SHORTCUT=1
node mcp/listener.js --preview
```

Preview runs the Shortcut and shows its text in the terminal without
contacting a board. The listener sends no event data to Shortcuts. It waits
up to 30 seconds for output and discards the temporary file. A timeout
stops waiting for the result. The Shortcut itself may continue. A new
board identity or reboot during generation cancels the print.

### Compose a slip from local data

Set `SCRIBE_LISTENER_SOURCES` to the absolute path of a UTF-8 JSON file
that an authorised automation updates. The listener rereads the file on
each matching press. It selects the next three meetings today in local
time, the first three outstanding tasks in file order and a short weather
summary. It rejects future updates and snapshots older than an hour.
Use timestamps with timezone offsets. Replace these example dates.

```json
{
  "updatedAt": "2026-12-14T08:15:00Z",
  "weather": "8 C, rain after lunch",
  "calendar": [{"start": "2026-12-14T09:30:00Z", "title": "Design review"}],
  "tasks": [{"title": "Book train tickets", "done": false}]
}
```

Use only these fields, up to 100 entries per list and 160 characters per
title or forecast. Run `node mcp/listener.js --preview` to see the result.

### Print a prepared text file

Set `SCRIBE_LISTENER_BRIEFING` to an absolute path for a plain UTF-8 file
up to 1,000 bytes. For either file source, write updates to a temporary
file in the same directory and rename it over the configured path. Keep
personal files outside the repository.

## Start listening

Run the listener from the repository root after `npm ci --prefix mcp`.
First configure one source above in this shell. Replace the examples with your board details, an expiry in the future and
absolute paths. The expiry includes a timezone. Keep the pause file absent
to start active.

```sh
export SCRIBE_URL='http://scribe-demo.local'
export SCRIBE_LISTENER_ENABLE=1
export SCRIBE_LISTENER_UNTIL='2027-01-15T18:00:00Z'
export SCRIBE_LISTENER_PRINTER_ID='0000a1b2'
export SCRIBE_LISTENER_BUTTON=2
export SCRIBE_LISTENER_PRESS=long
export SCRIBE_LISTENER_ROUTINE=morning-briefing
export SCRIBE_LISTENER_PAUSE_FILE='/absolute/path/morning-briefing.pause'
node mcp/listener.js
```

Keep this process running while you want the button active. It polls every
two seconds and waits for a new matching press after startup, reconnection
or board reboot. Backlogged and stale presses are dropped. A press queues
the current text on the configured local printer. The default cooldown is
60 seconds. Set `SCRIBE_LISTENER_COOLDOWN_SECONDS` to an integer from 2 to
3600 to change it. A failed request consumes that event and starts the
cooldown.

Create the pause file to suspend printing and remove it to resume. The
listener skips events while the file is present. Press Ctrl+C to stop the
listener immediately. It exits on its own at the configured expiry.
