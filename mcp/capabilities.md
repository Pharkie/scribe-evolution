# Printer capabilities, status and layout

Call `get_capabilities` with an empty object to read the local printer's ID,
name and firmware version, its maximum input size in UTF-8 bytes, and support
for tracking prints and checking settings or memo revisions. The response
includes the tools registered and grants enabled for the current MCP session.
`paperCheck` reflects current printer availability and the board's HTTP
access policy. `printQueue` indicates whether trusted-LAN HTTP can read the
waiting slips.
The column count comes from the firmware source bundled with this checkout.
Older boards may report a null firmware version or false feature flags.

Call `get_status` with an empty object for the local printer's paper state,
power guard (`leftOff`), block reason when reported, and number of accepted
jobs awaiting transmission. This reads cached status. `paused` indicates
that the queue is held, and `checking` indicates a sensor check in progress.
`paperCheckedAtMs` timestamps the last sensor result in milliseconds since
boot, or is null when unavailable. `paperOutSinceMs` also uses milliseconds
since boot. Older firmware omits fields it cannot report. MQTT status reports whether
MQTT is enabled and connected, or is null when the board omits MQTT telemetry.
The `online` list contains the ID, name, status and paper state of each
discovered online peer. A peer's paper state may be null. Both tools are
available through the read-only MCP interface.

Use `paperMessage` to explain the raw `paper` value in status and previews.
`out` means “Paper out or lid open. Check the paper roll and close the lid.”
`in` means paper was detected. Lid closure is unconfirmed. `unknown`
means there is no known reading and `error`
means a fault or a failed check. The optional `printerFault` identifies
`temperatureOrVoltage`, `unrecoverable`, `cutter` or `statusUnavailable`.
A temperature or voltage flag cannot distinguish the two causes. A
paused queue retains unsent jobs. Do not resubmit them. The printer task
checks again automatically and requires normal error and paper replies
before each slip. A fatal safety stop requires inspection instead.

With the `paper-check` grant, call `check_printer` when the user requests
a fresh local reading. Explain that waiting slips can print if paper is
detected. The tool requires `confirm: true` to send one check and waits up
to 12 seconds for its cached result. Inspect `get_status` if the result
is uncertain.

With the `queue` grant, `list_print_queue` reads the private contents of
waiting slips on supported trusted-LAN boards. Use `get_status` for the
waiting count.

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
and one blank line. The receiver adds the sending board’s owner name, or
`MESSAGE from remote [unidentified]` when the name is absent or blank. MQTT previews mark the paper figure as a minimum
because that sender name may wrap. For the underlying rules, see the
[character mapping](../src/utils/character_mapping.cpp) and
[printer layout](../src/hardware/printer.cpp).
