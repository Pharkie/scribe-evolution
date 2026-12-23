"""`plynth plates`, refused unless it made the plates of this project (scb-t2tt).

Plynth exits 0 when it finds no plynth.json (until its PR 2, any tree outside the home
folder) and then writes plates on its own defaults, with no printer, process or filament.

    python3 enclosure/plynth_plates.py FOLDER [--no-slice]    # make FOLDER's plates and check them
"""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / "plynth.json"


class PlatesError(Exception):
    pass


def plates(folder, *flags):
    """Run `plynth plates FOLDER --json` and return its report. Raises PlatesError."""
    folder = Path(folder).resolve()

    def fail(why):
        raise PlatesError(f"plynth plates {folder}: {why}")

    r = subprocess.run(["plynth", "plates", str(folder), "--json", *flags], capture_output=True, text=True)
    if r.returncode:
        fail("failed: " + (r.stderr or r.stdout).strip()[-400:])
    report = json.loads(r.stdout)
    used = Path(report["settings_file"])
    # Some builds copy plynth.json into their own folder: the same bytes are the same settings.
    if not report["settings_exist"] or used.read_bytes() != SETTINGS.read_bytes():
        fail(f"did not use {SETTINGS} (it names {used}, which "
             f"{'differs from it' if report['settings_exist'] else 'does not exist'}). Plynth looks for it "
             "in the folder and a few levels above it: build in a folder inside enclosure/")
    if report["errors"]:
        fail(f"reported {report['errors']}")
    written = set()
    for plate in report["plates"]:
        if not plate["parts"]:
            continue
        if not plate["file"]:
            fail(f"wrote no 3MF for {plate['name']}")
        written.add(Path(plate["file"]).name)
        with zipfile.ZipFile(folder / plate["file"]) as z:
            if "Metadata/project_settings.config" not in z.namelist():
                fail(f"{plate['file']} has no printer, process or filament settings")
    old = sorted({p.name for p in (folder / "plates").glob("*.3mf")} - written)
    if old:
        fail(f"plates of an earlier build are left in {folder / 'plates'}: {', '.join(old)}. Delete them")
    return report


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 3:
        sys.exit("usage: plynth_plates.py FOLDER [--no-slice]")
    try:
        for p in plates(*sys.argv[1:])["plates"]:
            print(p["file"])
    except PlatesError as e:
        sys.exit(str(e))
