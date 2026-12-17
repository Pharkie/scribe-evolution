# Guiding an A4L bench session

Read the [commissioning record](a4l-commissioning.md), [bench notes](../scripts/rail-bench/README.md)
and the active Beads issue before planning work. Keep one hardware operator.
Record current facts in that issue, including changes after the handover.
A newer request can change the priority or scope.

## Resume the tested RevA pairing

On 17 December 2026 the owner saw a standalone self-test, a direct USB slip
and an ESP32 plain-text line over PRINTER DATA (J8) at 9600 baud. J8 paper
readings recovered from `0x72` to `0x12` without a reset. DLE EOT 2 and 4
both returned `0x12` even with the lid slightly open. Report paper coverage
and leave lid position unknown. See scb-3vuv for the latest live state.

The owner approved local jobs, including unattended web and MCP use, on
this pairing. There is no supervision flag, USB challenge or PCB button
confirmation for a normal local job. Check the image first. The standalone
diagnostic, earlier locked app and paired app have different capabilities.
The saved `scribe-bench/auto` flag can enable power on reboot. It cannot
identify the printer on the other end of the lead.

**Reloading can resume printing automatically.** The eight-slot RAM
queue accepts jobs while paper is out. After the startup guard, the app checks
every five seconds while idle, including when paper is out. After no valid reply,
or while a fault persists, it backs off through 5, 10, 20 and 30 seconds.
Before each job, check DLE EOT 3 for errors, then DLE EOT 4 for paper.
A fault holds the queue and stops further print data. Recheck error status
until it clears. On each query only a fresh
`0x12` lets unsent jobs resume in order. Never retry a job after transmission starts.

Read cached state with `GET /api/printer`. A manual `POST /api/printer/check`
can release jobs. Wait for `checking` to clear and `paperCheckedAtMs` to
advance before reporting a fresh result. The GET itself does not initiate a check.

Feed one blank line after every slip. The newest timestamp may sit close
to the tear edge. After UART drain wait 500 ms for a one-line message plus
timestamp, otherwise 1000 ms.
Then check faults and paper again. Never replay a job once transmission
starts. A fatal fault fails the remaining jobs. Reject retained or
duplicate MQTT print packets when MQTT is enabled. Record transmission and observed paper output separately. Cut
power for a stall, abnormal heat or reset. The DTR study concerns physical
completion and does not gate local use on this pairing. Other units remain
outside this approval.

## Before proposing another step

- Name the result the owner wants to see. A power indicator, paper from
  the printer's own test and a slip from the host are three separate results.
  Match the proposed image, trigger, duration and available equipment to
  that result **before** asking anyone to move leads or waiting for a build.
- Separate a preference from a physical dependency or documented safety
  condition. If a safety condition conflicts with the proposed setup, cite
  it once, say what remains unknown and which action it affects. Resolve
  the conflict before that action. Continue independent offline work.
- Once the owner resolves a conflict with project guidance for a specific
  test, record the scope, evidence and remaining uncertainty in the issue.
  Proceed within that scope. Reopen the decision only if relevant facts
  change. Technical prerequisites and non-waivable safety requirements
  still apply.
- Reuse explicit permission within its scope until withdrawn. A flash
  approval does not grant permission to energise a printer, change its
  startup behaviour, send data or run unattended. Check side effects of
  rebooting with saved settings. Ask only for a missing fact or decision.
- Check existing photos, prior replies and board evidence first. The
  replacement batch has TTL and USB. Whether a suitable USB cable is
  available, where it is connected and which interface the computer sees
  are separate questions. Use the PCB labels **PRINTER PWR** and
  **PRINTER DATA**. Distinguish PCB USB-C from the printer's USB socket.

Before reversing advice, check the purpose of the step already in progress.
A direct USB paper query can test the printer's response with the PCB data
lead disconnected. It cannot establish UART voltages. That limits the
conclusion about UART and leaves the USB test useful. If new evidence
changes the plan, explain why before asking the owner to abandon a step.

## Keep the live record short

| Record | Evidence to carry forward |
| --- | --- |
| Goal and scope | Requested paper result, approvals, declined methods, outstanding holds |
| Connections | Last confirmed USB endpoints, DC, rocker, PRINTER PWR, PRINTER DATA, paper and lid. Mark requested changes pending until observed or confirmed. |
| Images | Reviewed build path, digest, tested modes, write result and fresh board identity and status. Keep the previous installed version until verified or mark it unknown after a partial write. |
| Power and output | Saved setting, trigger, duration, current enable, command actually sent, physical observation. An enable pin cannot measure output voltage. |
| Next action | Who acts, what to do, expected observation, stop condition, and any active queue ID or recovery step |

## Check the standalone bench image and follow through

Use existing runtime options where they meet the goal. Group missing
capabilities into one reviewed build. Keep queued inputs stable and follow
the shared machine queue. Before flashing the isolated bench app, check
the **actual binary** for all requested modes. For example, for saved
rocker power and a later host slip use

```sh
python3 scripts/bin/check_bench_image.py "$image" rocker host
```

The modes are `pulse` (brief power check), `manual` (timed USB trigger),
`rocker` (saved startup controls) and `host` (one-line sender). Some builds
support only a subset. A missing command rules out that image for that
mode. The presence of strings alone cannot prove behaviour. Check the
sketch and simulation, then use `--sha256 "$reviewed_digest"` on the same
file at write time to detect a replacement during a queue wait.

Recheck the target and relevant physical conditions before the write. If
they change while waiting, cancel the affected operation and verify the
outcome. State the exact condition for resuming immediately. Once resolved,
continue the authorised step with the verified artifact. Distinguish queue
wait, execution, cancellation and idle time in reports.

After writing, verify the flash and live status separately. Explain whether
power needs a command or follows the rocker, whether the setting is active,
and who still has to act. An LED response cannot prove cable continuity,
data compatibility, paper state or a successful print. Never retry a
missing slip automatically.

**End each interaction with the next useful action.** For example, after
a cancelled write, “The previous image is still running. Leave PCB USB-C
connected. Tell me when DC is unplugged so I can resume the approved flash.”
If work is running, give the next check you will perform. If blocked, name
the unresolved condition and the smallest decision that would change it.

## Raw status on the paired ESP32

Use PCB USB-C for diagnostics. Leave PRINTER DATA connected. The development
application accepts `STATUS4` followed by a newline at 115200 baud with an
empty, idle queue. The printer task sends DLE EOT 1, 2, 3 and 4 over UART
at 9600 baud, in order, without sending a slip. Each line reports TX and RX
in hexadecimal. The elapsed time to the first byte is in milliseconds.
A missing, late or multiple reply or a fault on query 3 stops the sequence. A busy refusal sends
nothing. The release build has no such command.

Interpret the four bytes separately using Cashino pp. 41–43. Bit 6 in
reply 3 flags temperature or voltage. A clear bit only describes that
instant. The fourth reply supplies the normal paper reading. This manual
diagnostic does not add queries to printing or change the print policy.
