# Change settings from Codex

Use current board firmware and add the `settings` grant to the MCP configuration
in the [setup instructions](README.md). For settings access alone, use
`--env 'SCRIBE_ALLOW=settings'`. To keep other grants, include them in the
same comma-separated value. Restart the Codex session to load the tools.

Ask to see the local printer's settings or to preview a specific change.
`read_settings` gives you the printer ID, LED brightness and all eight
short- and long-press bindings. It shows whether each binding has an MQTT
destination. The topic, network and credential fields stay private.

A preview shows the printer ID, the exact setting and its before and after
values. Each preview covers one button binding or LED brightness from 1 to 255.
For a binding you can set its action, its LED effect or both. An empty action
disables printing for that press. The `none` effect disables its lighting.
Joke, quote, quiz and news actions print locally and fetch content from public
feeds when the hardware button is pressed. Use the device settings page for
MQTT-routed bindings and Unbidden Ink bindings.

Ask Codex to apply the reviewed preview within two minutes. Applying checks the
printer identity and settings revision again before saving. Open or reload the
device's **Buttons** or **LEDs** settings page to see the saved values.

A successful apply returns a single-use undo ID valid for ten minutes. Undo
restores the previous values on the same printer while the affected setting
still matches the values applied. IDs are held in the running MCP server and
are lost when it restarts. If a request reports an unknown outcome, read the
settings before trying again.

Choose `AGENT_EVENT` for a [host briefing trigger](listener.md). The binding records a gesture and leaves printing to the host.
