# Remote print receipts

This is a proposed protocol. Its decisions are built and tested, and no
firmware uses them yet. Current firmware publishes to a name at QoS 0. Its
`published` receipt only establishes that the local publisher succeeded. The
receiver can be offline, full or unable to print.

## What is built

- [`src/core/receipt_protocol.h`](../src/core/receipt_protocol.h): the ID
  checks, the receiver's 16 records, the sender's states and ten-second
  timeout, the choice between ID, name and offline, and the check that the
  broker granted both subscriptions. It uses fixed RAM and no Arduino code.
- [`scripts/tests/mqtt_receipts.cpp`](../scripts/tests/mqtt_receipts.cpp): the
  test of that file on a computer.
- [`scripts/tests/mqtt_receipts.py`](../scripts/tests/mqtt_receipts.py): the
  reference model. It also replays 200 random scenarios through the C++ and
  fails if any answer differs.

Nothing in the firmware includes the header, so receipts are off: the MQTT
messages, web API and pages are unchanged. The remaining work is to join it
to the MQTT handler, print queue, discovery and worker behind a compile-time
constant in `src/config/system_constants.h` that starts as `false`, and to
show the states in the pages and the MCP server.

## Address and correlate one slip

Advertise `receiptVersion: 1` in discovery only after subscribing to
`scribe-evolution/v1/jobs/<receiverId>` and
`scribe-evolution/v1/receipts/<senderId>` for the local device ID.
Use only validated, configured device IDs. Broker permissions must bind
each device to its own identity. Display names are not identities.
Use a clean session, QoS 0 and non-retained messages. Refuse a known
offline destination before sending. For legacy devices keep the existing
name route and describe the result as delivery unconfirmed. Never send
both formats for one action.

Reuse the HTTP request UUID or generate a UUIDv4 for a new physical action.
Send `id`, `senderId`, `receiverId`, `header` and `body`. Validate IDs,
exact subscription, envelope size, rate and content before admission.
Use the authenticated sender ID to construct the receipt topic. Never
accept a caller-provided reply topic. Receipts contain only the three
IDs and `state`. Do not echo message text or credentials.

## What to show

| State | Evidence and behaviour |
| --- | --- |
| offline | No send attempted. Keep the draft. |
| unconfirmed | No matching reply within ten seconds. The slip might still print. Keep the ID and do not resend. |
| accepted | The receiver reserved a place in its RAM queue. |
| held | Accepted and waiting for the printer. No action is required to release it after recovery. |
| full | No place was available. No slip was queued. |
| sent | The receiver completed UART transmission. Physical output is unknown. |
| failed | The receiver stopped the attempt. Output might be partial. Never replay it. |
| conflict | The same sender and ID were used with different content. Reject the new request. |

The sender accepts only matching IDs and the expected receiver. A late
receipt may resolve an unconfirmed result. Ignore older states after a
terminal receipt and avoid clearing a held indication on a late acceptance.
Loss of a final receipt leaves the last confirmed admission state visible.
The receiver queues receipts for the network worker, outside the printer
lock. Receipt loss must never turn into another print.

## Limits

Keep at most 16 receipt records in RAM, keyed by sender and UUID with a
digest of the exact request bytes. Pin all active jobs. Reserve space
before enqueueing. Repeat the known receipt for an identical request
without enqueueing it again. Retain terminal records for at least 60 seconds.
If every record is protected, drop new requests without admission or a
receipt. The sender times out to unconfirmed. Never accept retained prints
or MQTT DUP packets. RAM loss and expiry end deduplication guarantees.
The UI, buttons and agent clients never retransmit automatically, including
after reconnect. This avoids a second backlog outside the eight-slot FIFO.

## Before it is turned on

Settle one question in the design first. A job's topic names only the
receiver, and a receipt's topic names only the original sender. Broker rules
work on topics, so they cannot stop a device putting another's ID in the
message. Adding the publisher's ID to each topic
(`jobs/<receiverId>/<senderId>` and `receipts/<senderId>/<receiverId>`) would
let the broker bind both. Until then, treat `senderId` and `receiverId` as
claims.

Then verify each of these. None has been tried.

1. Broker permissions: each device can publish and subscribe only as itself,
   and a refused subscription is reported to the firmware as a refusal.
2. Heap, and the stack of the MQTT task, with the largest slip and all 16
   records in use.
3. Worker capacity: a receipt waits behind a slow news or joke fetch. Measure
   how often that alone passes ten seconds and shows unconfirmed.
4. Stale discovery: a printer that lost power, changed name, shares a name,
   or went back to older firmware. Discovery also reports a printer as offline
   while its queue is full or it has a fault, so a sender will usually see
   offline and not full.
5. Loss of each packet: the job, the acceptance and the final receipt. No loss
   may print a slip twice.
6. A restart of the receiver with slips waiting, and of the sender with slips
   unconfirmed.
7. The two-device flow, from the pages, a button and an agent. The owner
   deferred physical two-printer testing.
