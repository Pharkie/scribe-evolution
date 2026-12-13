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

## Opening Bambu Studio

When asked to open a print project, verify the intended Bambu project
with `unzip -tq "$project"`, then use `open -a BambuStudio "$project"`
on macOS with the absolute path to the prepared .3mf. Open the complete
slicer project with its layout and settings. Leave starting the print to
the user unless explicitly asked. If only the launch is confirmed, say so.
