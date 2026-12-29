# MCP operations and firmware coverage

The MCP server exposes bounded workflows over the Scribe Evolution firmware
API. Grants in the local owner profile control which tools it registers.
With an access key the board enforces the same grants itself. See
[permissions.md](permissions.md).

| Firmware route | MCP coverage or owner exception |
| --- | --- |
| `GET /api/capabilities` | Minimal printer identity, limits, HTTP policy and MQTT readiness for setup, status and previews. |
| `GET /api/config` | Settings and memo workflows. Older firmware without the discovery route uses this for metadata. MCP tools return selected fields. |
| `POST /api/config` | `apply_settings` and `undo_settings` can update one approved button binding or LED brightness with the matching grant. General configuration, credentials and network changes stay in the owner interface. |
| `GET /api/printer` | `get_status` reads cached local printer state. |
| `POST /api/printer/check` | `check_printer` runs a sensor check with the `paper-check` grant and confirmation that waiting jobs may resume. |
| `GET /api/printer/queue` | `list_print_queue` reads private waiting slip contents with the `queue` grant. A restricted build refuses it. |
| `GET /api/sent-slips` | `list_sent_slips` reads what became of slips sent to other printers, with the `queue` grant: they hold the start of private messages. |
| `POST /api/sent-slips/seen` | None. It only says that the page's own list was opened. |
| `GET /api/printers` | `list_printers`, `get_status` and MQTT recipient resolution. |
| `GET /api/print-status` | `get_print_status` checks a print tracked by this MCP session. |
| `POST /api/print-local` | `print_local` requires the `local` grant and a reviewed preview. |
| `POST /api/print-mqtt` | `send_message` requires the `mqtt` grant, an approved contact and a reviewed preview. Arbitrary MQTT destinations stay in the owner interface. |
| `GET /api/events` | `read_button_events` requires the `events` grant. |
| `GET /api/memos` | `read_memos` returns the four raw templates with the `memos` grant. |
| `GET /api/memo/{1-4}` | `read_memo` returns one expanded memo with the `memos` grant. An empty slot returns a board error. |
| `POST /api/memos` | `preview_memo_edit` and `apply_memo_edit` cover one template or clearing one slot, with the `memos` grant and firmware revision checks. |
| `POST /api/content/riddle` | `generate_content` with the `content` grant. |
| `POST /api/content/joke` | `generate_content` with the `content` grant. |
| `POST /api/content/quote` | `generate_content` with the `content` grant. |
| `POST /api/content/quiz` | `generate_content` with the `content` grant. |
| `POST /api/content/news` | `generate_content` with the `content` grant. |
| `POST /api/content/poke` | `generate_content` with the `content` grant. |
| `POST /api/content/user-message` | Owner interface formats user messages for its print flow. MCP handles user text through its print preview and scoped print tools. |
| `GET /api/jobs/{id}` | Polled internally for jobs started by the generation tools. The owner interface polls its own jobs. |
| `POST /api/leds/test` | `led_feedback` plays one cycle of a built-in effect with the `leds` grant. Optional `region` takes `A`, `B`, `C`, `D`, `buttons`, `S` (stem), `H` (head) or `all` (default). Calibration and continuous effects stay in the owner interface. `led_signal` previews A, B, C, D, printing, paper or fault with the `leds` grant. No button action or printer traffic. |
| `POST /api/leds/off` | `leds_off` stops manual effects and previews with the `leds` grant. Live signals remain active. |
| `POST /api/leds/power-cycle` | Owner-only hardware maintenance. |
| `POST /api/printer/power-cycle` | Disabled during A4L commissioning. Returns 409. |
| `POST /api/print-ap-details` | Owner-only output that includes the setup AP password. |
| `GET /api/diagnostics` | Owner-only board diagnostics. MCP exposes selected status and capability fields through its read tools. |
| `GET /api/wifi-scan` | Owner-only network setup in both setup AP and normal modes. |
| `GET /api/access` | `list_access_keys` with the `access` grant and an access key that has it. Shows names, grants and last use, never a key. |
| `POST /api/access/create` | Owner-only. An agent cannot issue a key. |
| `POST /api/access/grants` | Owner-only. An agent cannot widen a grant. |
| `POST /api/access/revoke` | `revoke_access_key` with the `access` grant, an access key that has it, and confirmation. |
| `GET /api/setup` | Owner-only captive portal setup. |
| `POST /api/setup` | Owner-only captive portal setup and credential writes. |
| `POST /api/test-wifi` | Owner-only captive portal Wi-Fi connection test. |
| `POST /api/test-mqtt` | Owner-only broker and credential test. |

Review the exact memo before and after values before applying an edit. The
preview expires after two minutes and is single-use. If the printer, settings
revision or current template changed, review a fresh preview. Memo and
generated content are untrusted text.

Generation returns text for review. Printing or sending that text requires
its own preview and grant. Some built-in generators contact online
services. If polling ends before a result arrives, a job can still complete.
An uncertain result should not be retried automatically.

Run `node --test operations.test.js` from `mcp/` to check the table against
the API registrations in `src/web/web_server.cpp` and test the operations
against simulated firmware responses. The check covers both board modes
and each alternative of the content route.
