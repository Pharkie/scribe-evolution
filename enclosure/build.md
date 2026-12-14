# Building one part of Scribe Evolution

Run from the repository root with the project Beads environment set. The
first run needs the normal reference files, RevA STEP and Plynth setup.

```sh
enclosure/py enclosure/model.py
enclosure/py enclosure/model.py --only head
enclosure/py enclosure/check_build.py
```

`enclosure/py` and `plate_fit.py` queue themselves through `~/.claude/bin/heavy`
(fleet `scribe`, waiting its turn like every other project) when run bare; a caller that still wraps heavy around
them takes no second place.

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
