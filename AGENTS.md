# Working on Scribe Evolution with Codex

Read CLAUDE.md for project conventions. Check the Scribe Evolution Beads
queue and active worktrees before editing. Claim assigned beads before
starting work and keep Claude's checkout and in-progress changes intact.

## Model selection

- Use **Astra 6.3 at Standard speed** for complex modelling, mechanical
  design and demanding geometric reasoning, including fit and motion.
- Use **Sol** for routine code changes, refactoring, documentation and
  straightforward fixes.
- If the session cannot switch models or speed, flag the recommended
  setting to the user. Never claim a switch without confirmation.

## Printer commissioning

Follow the [bench handover guide](docs/commissioning-handover.md) before
requesting wiring changes or flashing a diagnostic. Match the image to
the requested result, carry forward approvals and confirmed connections,
and give the next action after each check or interruption.

## Opening Bambu Studio

When asked to open a print project, verify the intended Bambu project
with `unzip -tq "$project"`, then use `open -a BambuStudio "$project"`
on macOS with the absolute path to the prepared .3mf. Open the complete
slicer project with its layout and settings. Leave starting the print to
the user unless explicitly asked. If only the launch is confirmed, say so.

## Build123D enclosure

Follow [the enclosure build guide](enclosure/build.md) and Plynth's
`docs/build123d.md` for modular builds. Keep one module per printed part
and bought dummy. Track inputs to shapes and named checks. Verify a real
parameter edit in a fresh process and run all checks before merging.

## Queue history for Codex

For a check piped to an interpreter, set a stable descriptive key and, when
you know it, a size (light under 2 min, medium 2 to 10, heavy over 10), e.g.
`RUN_WORK=scb-3vuv RUN_KEY="verify paired UART" RUN_SIZE=light ~/.claude/bin/queue scribe verify python3 -`.
(`HEAVY_KEY` and `HEAVY_WORK` still work.) Reuse the key for that same check.
Give different checks distinct keys. Prefer a named script when available.
Run PlatformIO and `enclosure/py` directly as described in CLAUDE.md: they set
`RUN_KEY` and `RUN_SIZE` themselves, from the table in `scripts/queue_history.py`
(a key or size you set yourself wins). Without a size the queue estimates one
from that key's last 5 runs.
