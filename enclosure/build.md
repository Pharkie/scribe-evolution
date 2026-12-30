# Building one part of Scribe Evolution

Run from the repository root with the project Beads environment set. The
first run needs the normal reference files, RevA STEP and Plynth setup.

```sh
enclosure/py enclosure/model.py
enclosure/py enclosure/model.py --only head
enclosure/py enclosure/check_build.py
enclosure/py enclosure/test_slicecheck.py
```

`enclosure/py` and `plate_fit.py` queue themselves through `~/.claude/bin/queue`
(fleet `scribe`, waiting its turn like every other project) when run bare; a caller that still wraps queue around
them takes no second place.

A local run keeps to its share of the cores: `SCRIBE_CORES`, else the queue's
`QUEUE_CORES`, else 4; CI sets none. `enclosure/py` decides it and
`occ_share/sitecustomize.py` holds OCC's thread pool to it, halved in the export phase
while the slicechecks run beside it (a share of 1 runs both, so 2 processes).

A full run goes to GitHub Actions, not the local queue: `scripts/ci-build enclosure
[--ref BRANCH] [--download DIR]` waits for the push or pull-request run of the pushed
branch's head commit (it fails with "push first" if the commit is not on origin) and,
with `--download`, MERGES the artefact (print files, GLBs, `build.log`) into DIR, by
default `enclosure/out`; a file only in DIR stays. A relative DIR is relative to where
you ran it. The download never replaces an existing `assembly.glb`, `viewer.json`, STL or
3MF: CI's assembly has no board look, and its test pieces' labels use the runner's
font (not the Mac's Arial), so print files for printing come from a local build.
The local queue is for `--only` part builds.

CI runs `enclosure/model_ci.py` (model.py unchanged, with four readers replaced), which
skips, with one printed line each: the PCB RevA look group (its STEP is the board layout,
kept out of this public repo), the deviation notes against the Fusion 3MFs, the Urban
Circles reference meshes, and stage 23's `test_howtos` (it needs the `plynth` CLI). So
CI is not the whole pre-merge build: `test_howtos` also checks that each test plate's
piece matches its print file, that every joint is on a test plate and that no label is
hidden. A change to test pieces, joints or labels also needs a local
`RUN_SIZE=medium enclosure/py enclosure/model.py --only test` before merging. A local
`model.py` run still stops on a missing file. `waiting_checks` needs `BEADS_DIR` and
`bd` on the runner: an OPEN, NOT_GATED or TEST_HELD entry that cites a bead turns CI red.

On CI the full run is five jobs (scb-3amo): four `shard` jobs each run their share of the
check groups, and the `build` job reads their results and does everything after the checks, so
`build.log` and the artefact are a serial run's. Which group is in which shard is `SHARDS` in
`ci_shard.py`: add a new check group there, or every job stops and says so. A manual run with
arguments (`--only head`) is the one `build` job, with no shards.

A full run executes every geometry check, even on a warm cache. Run it
before merging. It also refreshes the assembly, viewer, print files,
test pieces, drawings, deviation checks and assembly sheets.

For an edit, use the matching selection. Each part selection writes its
own GLB and the following print files in enclosure/out, in STL and 3MF.
It runs the print checks on those files and leaves other outputs alone.
The combined assembly and plates still reflect the last full run.

| Selection | Print names |
| --- | --- |
| base | base |
| lid | lid |
| plate | switch_plate |
| buttons | cap_1 through cap_4 |
| stem | stem_h1 and stem_h2 |
| head | head_body and head_lid |

The stem's sloped foot is part of the switch plate, and the stem clicks down into it, so a
change to the foot needs both `--only plate` and `--only stem`. `cad_stem_joints.py` holds
the foot and the crush ribs, and `cad_stem_play.py` the check that the foot and the head hold
the two halves together. `STEM_RIB_BITE` in params.py is the ribs' size (0.2, decided from the
printed halves); `stem_test_pieces.py build` makes test pieces with it and with the other size
tried, 0.1 (`TEST_STEM_BITE`).

`PART_PLATES` in cad_manifest.py places every printed part by hand. The halves stand about
120 mm tall on a small end, so they print with an 8 mm brim on a plate of their own ("Stem
halves"): Plynth's packing does not leave room for a brim. The switch plate has its own
plate, since the stem's foot is on it. "Base, head and keys" keeps clear of the front
13 mm of the bed, where the X1C draws its own lines before a print: Plynth's packing
does not know about them.

The existing test, prints, drawing, key_section and bore_section selections
remain available. A targeted run replays unchanged successful check notes.
On a cold cache all selected checks run. The explicit --fast option still
skips slow checks and has its own reduced arrow check.

## Adding geometry

Keep the CLI and public imports in model.py. Put geometry in the matching
cad_*.py module and dimensions in params.py. Use unique top-level definition
names, direct imports from other CAD modules and explicit P.FIELD reads.
Use a local import when two parts refer to each other. Avoid indirect name
lookup. Add any new external file input to cad_cache.cache_key and a test
to check_build.py. The index is rebuilt on each CLI invocation.

Add a check to cad_groups.check_groups as a named function. Its calls to
builders declare its shape inputs. Return failures and notes as two lists.
Keep validation independent of side effects of earlier checks. To inspect
a check's dependency list, call model.cache_key(model.check_arrows)[1]
from Python in enclosure/.

Cached shapes and passes live under SCRIBE_CACHE, by default
~/.cache/scribe-evolution. The binary shape archives retain colours,
labels and test assembly frames. Each caller gets a private copy for
labelling and meshing. A failed group removes its previous pass. Each
targeted run still checks the selected print meshes from scratch.

## Illustrated assembly guide

The [seven-page A4 manual](../docs/assembly.pdf) covers the complete RevA
mechanical build. The joint test plates have their own how-to sheets. Regenerate from the repository root with the enclosure prerequisites
above and uv. The build takes one shared machine slot. The check just reads
files and needs only Python 3.

```sh
enclosure/guide
enclosure/guide --check
```

The parts inventory and assembly views in `guide_figures.py` use the production
parts and bought hardware from the enclosure model. Define each scene in the
assembly frame, offset moving parts, and use model coordinates for push arrows.
The renderer in `howto.py` identifies visible surfaces for the label leaders.
The top views use the board component envelopes,
real cap positions and a cut at z = 80 mm through both stem halves, the LED
strip and all nine conductors. H1 is lifted 2 mm in the view to expose the
seat. Keep printed meshes white in the inventory, reference views and finished
assembly. Use `fitting()` for the complete moving group in each assembly step.
Only its printed parts turn orange. Hardware and wire colours identify parts
and routes independently of the insulation.

1. Change geometry and connector assignments in their owning CAD modules.
   For an enclosure change run the normal full model checks before release.
2. Update the assembly steps in `assembly_guide.py` and the relevant Markdown
   instructions. Review the mapping guard when changing a connector.
3. Run the commands above. The source fingerprint includes CAD, board data,
   drawing code, the PDF layout and the hardware, commissioning and base instructions.
   Layout-only changes reuse the illustrations under `enclosure/out/manual`.
   In the mixed CAD and validation modules, the fingerprint excludes plain
   functions only when no retained source refers to them, or to their names
   through the model facade. It follows function dependencies and retains
   all geometry module sources, import-time code, shared geometry helpers,
   aliases used by the retained code, parameters and board data. Unknown
   dynamic access conservatively retains every function. Changes to checks
   alone can reuse the figures, but a change to a shared helper such as
   `clearance` must regenerate them. The fingerprint implementation itself
   is an input, so the first build after a change to it regenerates the cache.
   Run its standard-library regression tests with
   `python3 enclosure/test_guide_fingerprint.py`.
4. Inspect all pages at print size. Check label leaders, assembly direction,
   port orientation, switch order, J2 versus J9, bracket orientation, the printer hold and step numbering. Commit
   the updated PDF with its sources. CI checks freshness without running CAD.
   A matching fingerprint cannot tell whether the prose still describes the
   design correctly.
