# Print a build result

The example converts a project name, a stable build run ID and a passed or
failed result into one short print. It accepts these fields as command-line
arguments. It does not read build logs or artifacts.

Install the MCP dependencies with `npm ci --prefix mcp` and run the example
from the repository root. The default mode previews the exact text without
contacting a printer.

```sh
node mcp/build-result.js --project 'Example firmware' --run-id ci-42-1 --result passed
```

To queue a print, use a trusted connection to a board running firmware that
supports print tracking. Get its ID from `list_printers` or `read_settings`.
Set `SCRIBE_URL` to the board origin and supply the matching ID and `--send`.

```sh
SCRIBE_URL='http://scribe-demo.local' \
  node mcp/build-result.js --project 'Example firmware' --run-id ci-42-1 \
  --result passed --printer-id 0000a1b2 --send
```

Use the same project name and run ID for all invocations about one build.
Use a new ID for a separate build attempt. A CI job ID combined with its
attempt number works well. The helper checks whether the printer already
tracks this ID before it writes. It returns a receipt for the local queue.
Tracking history is limited and resets on reboot. For an uncertain send,
check the receipt with `get_print_status` before deciding whether to send
again. An unknown receipt can also mean a record expired.

## Hook it into an existing build

Run this as a shell script from the repository root. Set `BUILD_RUN_ID` to
the current pipeline's unique run and attempt ID. For live printing, also
set `SCRIBE_URL` and `SCRIBE_PRINTER_ID` in that job, then add
`--send --printer-id "$SCRIBE_PRINTER_ID"` to the helper command.

```sh
if npm run build; then
  build_status=0
  result=passed
else
  build_status=$?
  result=failed
fi

node mcp/build-result.js --project 'Example firmware' \
  --run-id "$BUILD_RUN_ID" --result "$result" ||
  printf '%s\n' 'Could not report the build result.' >&2

exit "$build_status"
```
