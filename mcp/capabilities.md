# Printer capabilities, status and layout

Call `get_capabilities` with an empty object to read the local printer's ID,
name and firmware version, its maximum input size in UTF-8 bytes, and support
for tracking prints and checking settings or memo revisions. The response
includes the tools registered and grants enabled for the current MCP session.
The column count comes from the firmware source bundled with this checkout.
Older boards may report a null firmware version or false feature flags.

Call `get_status` with an empty object for the local printer's paper state,
power guard (`leftOff`), and number of waiting jobs. When `paperOutSinceMs`
is present, it is measured from the current boot. MQTT status reports whether
MQTT is enabled and connected, or is null when the board omits MQTT telemetry.
The `online` list contains the ID, name, status and paper state of each
discovered online peer. A peer's paper state may be null. Both tools are
available through the read-only MCP interface.

`preview_print` includes the original message and its UTF-8 byte count for
validation against the board's limit. The `layout` field shows how the
included firmware's character substitutions and wrapping turn that message
into body lines. `cleanedText` is the text after substitution and
`cleanedBytes` is its UTF-8 byte count. `altered` indicates that substitution
changed the message. The line list keeps explicit blank lines. Wrapping uses
the last space within the column limit when possible and splits longer words
at the limit.

The paper estimate includes the body lines, one timestamp line and two feed
lines, at about 4 mm per line. MQTT adds the receiver's `MESSAGE` heading
and one blank line. The board appends its configured sender name to that
heading when available. MQTT previews mark the paper figure as a minimum
because that sender name may wrap. For the underlying rules, see the
[character mapping](../src/utils/character_mapping.cpp) and
[printer layout](../src/hardware/printer.cpp).
