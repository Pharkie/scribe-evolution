# Troubleshooting

Common problems with Scribe Evolution and how to fix them. For wiring and
power, see the [Hardware Guide](hardware.md).

## Nothing prints

Check `GET /api/printer` for `leftOff` and `printBlockedReason`.
Current RevA builds deliberately leave the printer disconnected during
[A4L commissioning](a4l-commissioning.md). Do not retry jobs, power cycle
or connect another printer to clear the hold.

**Then the paper.** Thermal paper only, 57.5 ± 0.5 mm wide, rolls up to 30 mm
across, printed side facing out.

**Then the connection.** RevA printer pins are fixed. See the [wiring notes](hardware.md).

## Can't connect to WiFi

- The board only sees 2.4 GHz networks.
- Check the network name and password in Settings → WiFi.
- If the board cannot join, it starts its own setup network (`Scribe-setup`)
  and shows the password in the local USB setup banner. Join it and follow the
  [Quick Start Guide](quick-start.md), Step 5.

## Can't open the web page

- Try the address in the serial log (an IP address) as
  well as `http://scribe-<name>.local`. Some networks and devices do not pass
  `.local` names; the IP address always works.
- A blank or half-loaded page after building it yourself: you uploaded the
  firmware but not the filesystem. Run `uploadfs` (see
  [Build Instructions](build-instructions.md)).
- A request refused with 403: the device only answers pages loaded from its
  own address. Open the web interface directly at the device's IP or `.local`
  name, not through a proxy or another host name. Tools such as curl or
  Shortcuts must send the header `X-Scribe-Request: 1`. A 403 that mentions an
  access key means the key lacks that permission: change it on Settings →
  Automations.
- A request refused with 401: its access key was revoked or mistyped, or the
  printer now refuses apps without one. Create a key on Settings → Automations
  and send it as `X-Scribe-Key`. The web pages never need a key.
- Every page fails with 401 after flashing: the printer refuses apps without a
  key, and its web pages are older than its firmware, so they don't say they
  are pages. Upload the matching pages with `uploadfs`. If you can't, turn the
  setting off with your printer's address:

  ```sh
  curl --fail-with-body --request POST http://scribe-desk.local/api/config \
    --header 'X-Scribe-Request: 1' --header 'X-Scribe-Client: page' \
    --header 'Content-Type: application/json' \
    --data '{"access":{"keysRequired":false}}'
  ```

- “Disabled by board HTTP policy” on the settings pages: this is a
  [restricted build](../mcp/permissions.md), which can't show or save
  settings. If apps without a key were already refused, they still are. Flash
  the standard build to manage keys or turn that off.

## Settings don't save

- The page shows the reason when a value is refused (a pin that is not safe on
  the board, a number out of range).
- Changing the WiFi network or MQTT server means typing the password again: a
  stored password never follows a changed destination.

## Remote printing (MQTT)

- Check server, port (8883 for TLS), username and password in Settings → MQTT.
- The user needs permission to publish and subscribe to the printers' topics.
- A message must be JSON with `header`, `body` and `sender`. See
  [MQTT Integration](mqtt-integration.md).
- Test from a computer with `mosquitto_pub`:

```bash
mosquitto_pub -h your-broker.example.com -p 8883 -u username -P password \
  -t "scribe-evolution/print/yourprinter" \
  -m '{"header":"MESSAGE","body":"Test from command line","sender":"CLI"}'
```

## Jokes, quotes, quizzes or news fail

These come from the internet. Check the board is online. A service may be down
or rate-limiting (the serial log shows its HTTP status).

## Buttons

- Each button's pin is in Settings → Buttons. Buttons connect the pin to
  ground (pressed reads low).
- A press under 2 seconds is a short press; longer is a long press.
- Presses are rate-limited: at least 5 seconds apart, and at most 10 a
  minute. A press while another button's action is still running is ignored.
  Both show as a `BUTTONS` warning in the serial log.
- A button with an MQTT topic sends its content to that printer instead of
  printing it here.
- Buttons that print online content do nothing while the board is offline.

## Reading the serial log

Connect the board by USB and open a serial monitor at 115200 baud (for
example `pio device monitor`). Each line has a level letter, the milliseconds
since boot, and the part of the firmware it comes from:

```text
I (  3110) WIFI: connected, IP 192.168.1.50
W (612950) API: zenquotes.io HTTP 429 after 812 ms
E (900120) MQTT: connect failed: not authorised
```

`E` is an error, `W` a warning, `I` a notice (normal events). Release
firmware shows only warnings and errors; a build from source (`s3-pcb-dev`)
shows notices too. When the board boots, it logs its firmware version, why it
restarted, and the address of its web page.

## Asking for help

Open an issue on GitHub with: the board, the power supply, the firmware
version (in your printer's details on the home page), what you did, what
happened, and the serial log. Remove passwords and API keys first.
