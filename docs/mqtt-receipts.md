# Remote print receipts

This is a proposed protocol and an [offline model](../scripts/tests/mqtt_receipts.py).
Current firmware publishes to a name at QoS 0. Its `published` receipt
only establishes that the local publisher succeeded. The receiver can be
offline, full or unable to print. No installed device implements this proposal.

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

Before enabling the protocol, verify identity permissions, heap and worker
capacity, stale discovery, loss of each packet, receiver restart and the
two-device flow. The owner deferred physical two-printer testing.
