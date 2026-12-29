# Remote print receipts

This protocol is wired into the firmware and **switched off**
(`mqttReceiptsEnabled = false` in `src/config/system_constants.h`). It has
never run on a board or against a broker. With the switch off, firmware
publishes to a name at QoS 0. Its `published` receipt only establishes that
the local publisher succeeded. The receiver can be offline, full or unable to
print.

## What is built

- [`src/core/receipt_protocol.h`](../src/core/receipt_protocol.h): the
  decisions. Topics, the ID checks, the receiver's 16 records, the sender's
  states and ten-second timeout, the printers it knows and how to reach them,
  and the check that the broker granted both subscriptions. It uses fixed RAM
  and no Arduino code.
- [`scripts/tests/mqtt_receipts.cpp`](../scripts/tests/mqtt_receipts.cpp): the
  test of that file on a computer.
- [`scripts/tests/mqtt_receipts.py`](../scripts/tests/mqtt_receipts.py): the
  reference model. It also replays 200 random scenarios through the C++ and
  fails if any answer differs.
- [`src/core/print_receipts.cpp`](../src/core/print_receipts.cpp): the wiring.

| Where | With the switch on |
| --- | --- |
| MQTT task | Checks each topic, queues a job once, takes in receipts |
| Printer task | Records `sent` or `failed` when a slip ends |
| Loop | Times out sends, marks waiting slips held, asks the worker to publish |
| Worker | Sends jobs and publishes receipts |
| Discovery | Advertises `receiptVersion: 1`. A full queue alone is not offline. Remembers printers that are offline |
| `POST /api/print-mqtt` | Answers 503 when the printer is known to be offline, and 400 for a heading over 100 characters to a known printer |
| `GET /api/print-status` | Can also answer with the states below, and says `awaitingReceipt` until the first one |
| `GET /api/sent-slips` | Lists the last 16 sends and their states. `POST /api/sent-slips/seen` marks them seen |
| Home page | Waits for the answer to its own sends, and lists sent slips |

The MCP server knows the states (`get_print_status`, `list_sent_slips`), and
still refuses a state it does not know.

## The sent-slip list

The sender keeps 16 records in RAM: the other printer's name, the kind of slip
or the start of the message, the page or button, the times, whether it waited
and whether the page has shown it. A button's slip that could not be made or
sent is listed too. A restart clears the list. A slip for a printer without
receipts is listed only when it could not be sent. When all 16 are in use, the
oldest with nothing left to tell goes first, then the oldest not yet seen, then
the oldest still open.

The home page shows a pill on the Local direct card while a slip is held, or a
result that is late or bad has not been seen: not printed, unconfirmed, or
printed after a wait. A slip that printed at once never raises it. Opening the
list marks them seen.

A refusal (offline, full, failed, conflict) that comes back while the page
waits shows as an error and keeps the draft. An unconfirmed slip clears it.

## Address and correlate one slip

Advertise `receiptVersion: 1` in discovery only after subscribing to
both of its topics:

| Topic | Published by | Subscribed to as |
| --- | --- | --- |
| `scribe-evolution/v1/jobs/<receiverId>/<senderId>` | the sender | `.../jobs/<own ID>/+` |
| `scribe-evolution/v1/receipts/<senderId>/<receiverId>` | the receiver | `.../receipts/<own ID>/+` |

The last level is always the publisher's own ID, so the broker can bind each
device to its identity. The receiver takes the sender from the topic and
refuses a message whose body disagrees. The sender does the same with a
receipt. Any other shape of topic is dropped. Display names are not identities.
Use a clean session, QoS 0 and non-retained messages. Refuse a known
offline destination before sending. For legacy devices keep the existing
name route and describe the result as delivery unconfirmed. Never send
both formats for one action.

Reuse the HTTP request UUID or generate a UUIDv4 for a new physical action.
Send `id`, `senderId`, `receiverId`, `header` and `body`. Validate IDs,
exact subscription, envelope size and rate before admission.
Use the sender ID from the job's topic to construct the receipt topic. Never
accept a caller-provided reply topic. Receipts contain only the three
IDs and `state`. Do not echo message text or credentials.

A printer heard as offline, or silent for five minutes, stays known as offline
for sending, though the pages list only printers that are online. At most ten
are known. When a new printer is online and there is no room, one that is
offline gives way first. Publish an empty retained message to
`status/<its ID>` to forget a printer that is gone for good.

## What to show

| State | Evidence and behaviour |
| --- | --- |
| offline | No send attempted. Keep the draft. |
| unconfirmed | No matching reply within ten seconds. The slip might still print. Keep the ID and do not resend. |
| accepted | The receiver reserved a place in its RAM queue. |
| held | Accepted and waiting for the printer. No action is required to release it after recovery. |
| full | The queue was full. No slip was queued. |
| sent | The receiver completed UART transmission. Physical output is unknown. |
| failed | The receiver stopped the attempt or could not take the slip. Output might be partial. Never replay it. |
| conflict | The same sender and ID were used with different content. Reject the new request. |

The sender accepts only matching IDs and the expected receiver. A late
receipt may resolve an unconfirmed result. Ignore older states after a
terminal receipt and avoid clearing a held indication on a late acceptance.
Loss of a final receipt leaves the last confirmed admission state visible.
The receiver queues receipts for the network worker, outside the printer
lock. Receipt loss must never turn into another print. A receipt
that could not be published is offered again; one lost on the way is not.

Once the topic and the IDs are verified, every slip the receiver rejects is
answered: `failed` for a heading that is too long, a memo that grows past the
limit, or a lack of memory. A message with other fields or IDs than expected,
or one over the limit of ten a minute, gets no receipt, so the sender shows
unconfirmed.

## Broker rules

Give each device its own username. Allow it only the topics below, and deny
everything else. `<me>` is its device ID, the last level of its status topic,
and `<name>` is its printer name. Every topic starts with `scribe-evolution/`.

| Action | Topic | Why |
| --- | --- | --- |
| Publish | `v1/jobs/+/<me>` | Send a slip as itself |
| Publish | `v1/receipts/+/<me>` | Answer as itself |
| Publish | `status/<me>` | Its status, and the offline message the broker sends for it |
| Publish | `print/+` | Slips by name, to printers without receipts |
| Subscribe | `v1/jobs/<me>/+` | Slips for it |
| Subscribe | `v1/receipts/<me>/+` | Receipts for it |
| Subscribe | `status/+` | Discovery |
| Subscribe | `print/<name>` | Slips by name, also from scripts and Home Assistant |

Two limits remain. Slips sent by name carry no proven sender. MQTT 3.1.1 does
not tell a device that a QoS 0 publish was refused, so a wrong publish rule
shows as unconfirmed.

## Limits

Keep at most 16 receipt records in RAM, keyed by sender and UUID with a
digest of the exact request bytes. Pin all active jobs. Reserve space
before enqueueing. Validate the content after that. Repeat the known receipt for an identical request
without enqueueing it again. Retain terminal records for at least 60 seconds,
and longer while their receipt is still to be published, so that an outage does
not lose the result. When no record is free, a new request takes the place of
the oldest one past its 60 seconds. If every record is protected, drop new requests without admission or a
receipt. The sender times out to unconfirmed. Never accept retained prints
or MQTT DUP packets. RAM loss and expiry end deduplication guarantees.
The UI, buttons and agent clients never retransmit automatically, including
after reconnect. This avoids a second backlog outside the eight-slot FIFO.

## Before it is turned on

None of this has been tried. Do it in order. Build with the switch set to
`true` in a working copy, and do not commit that change. Follow the
[bench handover guide](commissioning-handover.md); the owner flashes.

### One board and a broker

A computer with `mosquitto_pub` and `mosquitto_sub` plays a second printer,
with the made-up ID `beef`. Put its login in the tools' own options file, not
on the command line. `<me>` is the board's ID. Topics start with
`scribe-evolution/`.

1. **Rules.** Create the rules above for the board and for `beef`. Start the
   board. The log says `Print receipts ready`, and the retained
   `status/<me>` has `"receiptVersion":1`. Remove the board's
   `v1/jobs/<me>/+` rule and restart it. The log says the broker did not
   grant the subscription, and `receiptVersion` is absent. Put the rule back.
   As `beef`, publish to `v1/jobs/<me>/cafe`. Nothing may arrive.
2. **One slip.** Subscribe to `v1/receipts/beef/+`. Publish to
   `v1/jobs/<me>/beef`, without the retain flag:
   `{"id":"00000000-0000-4000-8000-000000000001","senderId":"beef","receiverId":"<me>","header":"TEST","body":"One"}`.
   Expect `accepted` (it can be skipped on a quick slip), then `sent`, and
   one slip.
3. **No second print.** Within a minute, publish the same bytes again. Expect
   `sent` and no paper. Change the body and keep the ID: expect `conflict` and
   no paper.
4. **Refusals.** With a new ID each time, send a `senderId` other than `beef`,
   then a retained message. Expect a log line, no paper and no receipt. Clear
   the retained message. Then send a `header` of 101 characters: expect
   `failed` and no paper.
5. **Held and full.** Take the paper out. Send nine slips with new IDs,
   within the limit of ten a minute. Expect `held` for eight and `full` for
   the ninth. The status must stay `online`. Load paper: expect eight slips
   and eight `sent`.
6. **The board as sender.** As `beef`, publish a retained `status/beef`:
   `{"name":"bench","status":"online","receiptVersion":1}`. Send to
   `scribe-evolution/print/bench` with `POST /api/print-mqtt` and a new
   `requestId`. The job must arrive on `v1/jobs/beef/<me>`, and nothing on
   `print/bench`. Leave it. After ten seconds
   `GET /api/print-status?id=<requestId>` says `unconfirmed`. Publish a
   `sent` receipt to `v1/receipts/<me>/beef`: the state becomes `sent`.
7. **Offline.** Publish `{"status":"offline"}` to `status/beef`. The same
   request with a new ID must get a 503, with nothing published. Restart the
   board with `{"name":"bench","status":"offline"}` retained on `status/beef`:
   the answer must be the same.
8. **To itself.** Send to the board's own print topic. One slip, and `sent`.
9. **Broken connection.** Take the paper out and send one slip. Expect `held`.
   Cut the board's network, load paper and let the slip print. Keep the network
   cut for at least 90 seconds, longer than a record is kept. After it returns,
   expect `sent` and no second slip. Then switch MQTT off and on in the settings: the log must say
   `Print receipts ready` again.
10. **Memory.** Fill all 16 records with the largest slip (1,000 characters).
    Compare the heap and largest block in `/api/diagnostics` with the figures
    before. Read the MQTT task's stack with a temporary
    `uxTaskGetStackHighWaterMark` log line, and keep at least 1 KB free.
11. **Slow worker.** A receipt waits behind a slow news or joke fetch. Send 20
    slips while content is fetched, and count those that pass ten seconds.

Clear the retained `status/beef` at the end.

### Two boards

The owner deferred this. Do it only when he resumes two-printer testing.

1. Send each way from the pages, a button and an agent. Compare the state with
   the paper every time.
2. Pull the receiver's power with slips waiting. Slips in its RAM are lost, and
   the sender keeps `accepted` or `held`. Restart the sender with a slip
   unconfirmed: it must not send again.
3. Stale discovery: cut the receiver's power and send before the broker notices
   (expect unconfirmed), and after (expect offline). Leave it off for ten
   minutes, then restart the sender: expect offline both times.
4. Rename a printer, give two printers one name, and put older firmware on
   one. Each must fall back to the name, without a receipt.
5. Lose the job, the acceptance and the final receipt in turn, with a broker
   rule or a cut network. No loss may print a slip twice.
