# Print a briefing from a hardware button

With current firmware, open the board's **Buttons** settings page. Choose a
button and press length, select **Agent event (leave MQTT blank)** and save.
Use the printer ID reported by `list_printers` or `read_settings`. Use a
trusted local network and a board address reserved for this printer.

Have your AI or another workflow write the briefing as a UTF-8 plain text
file, up to 1,000 bytes. For example, ask it to combine your calendar,
weather and tasks in a short briefing. Write the finished briefing to a
temporary file in the same directory, then rename it over the configured
file so the listener sees the complete text. The routine name identifies
the file-based workflow in the listener's output.

Run the listener from the repository root after `npm ci --prefix mcp`.
Replace the examples with your board details, an expiry in the future and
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
export SCRIBE_LISTENER_BRIEFING='/absolute/path/morning-briefing.txt'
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
