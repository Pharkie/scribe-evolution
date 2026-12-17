# Check a button with a virtual slip

The check waits for one newly recorded gesture from the printer in your saved
profile. It reads the board's configuration and event history, then displays
one example slip captured in host memory. The check sends only GET requests
and exits after success, timeout or a failed verification.

## Check a physical button

Use Node.js 22.7 or newer and firmware that exposes button events. From the
repository root, install dependencies with `npm ci --prefix mcp`. If you need
to create a saved profile, follow [MCP setup](setup.md).

1. On your printer, open **Settings**, then **Button Settings**. Choose a
   button and either **Short Press** or **Long Press**. Note its current print
   action and MQTT topic so you can restore them afterward.
2. Select **Agent event (leave MQTT blank)** for that gesture, clear its MQTT
   topic if it has one and select **Save Button Settings**. Pause any other
   listener configured to act on that gesture before pressing the button.
3. Start the check with your chosen button number and press type. This example
   waits up to 60 seconds.

   ```sh
   node mcp/button-check.js --button 2 --press long
   ```

4. Wait for **Ready**, then perform the selected gesture once. The terminal
   reports the verified button and event sequence, followed by the virtual
   slip. A second matching event or a gap in the event history fails the check.
   Use `--timeout-seconds` to set a limit from 1 to 300 seconds. If the
   board restarts or becomes unavailable, start a new check and wait for
   **Ready** again.
5. Restore the previous action and MQTT topic in **Button Settings**, then
   select **Save Button Settings**. Resume any listener you paused.

## Try it with the virtual board

Start `node mcp/virtual.js` in a terminal. In another terminal, create a
temporary profile for the loopback board and run the same check.

```sh
test_profile_dir="$(mktemp -d)"
export SCRIBE_PROFILE="$test_profile_dir/profile.json"
node mcp/setup.js connect http://127.0.0.1:7382
node mcp/button-check.js --button 2 --press long
```

When the check says **Ready**, type `2 long` in the virtual board terminal.
The check terminal displays the example slip. Type `quit` in the virtual board
terminal when finished and run `unset SCRIBE_PROFILE` in the check terminal.
