"""Build the seven-part base plate from the current enclosure exports."""
import json
import shutil
import subprocess
from pathlib import Path

OUT = Path(__file__).resolve().parent / "out"
# X1C bed, centres in mm from front left. Keep the four caps in two pairs.
LAYOUT = [
    ("switch_plate", 76, 190, 90),
    ("base", 187, 186, 90),
    ("lid", 187, 70, 0),
    ("cap_1", 46, 125, 0),
    ("cap_2", 115, 125, 0),
    ("cap_3", 70, 74, 90),
    ("cap_4", 103, 74, 90),
]


def build(src=OUT, dest=OUT / "first-base"):
    settings = json.loads((src.parent / "plynth.json").read_text())
    if settings["printer"] != "Bambu Lab X1 Carbon 0.4 nozzle":
        raise ValueError("This layout is for the X1 Carbon")
    parts = {p["name"]: p for p in json.loads((src / "viewer.json").read_text())["prints"]}
    prints = [parts[name] for name, *_ in LAYOUT]
    plate = {"name": "White PLA", "parts": [
        {"print": name, "x": x, "y": y, "rot": rot} for name, x, y, rot in LAYOUT]}
    viewer = {"title": "Scribe Evolution – complete base", "prints": prints, "plates": [plate]}
    dest.mkdir(parents=True, exist_ok=True)
    for p in prints:
        shutil.copy2(src / p["file"], dest / p["file"])
    shutil.copy2(src.parent / "plynth.json", dest / "plynth.json")
    (dest / "viewer.json").write_text(json.dumps(viewer, indent=2) + "\n")
    # Plynth checks the convex outlines, bed margins and keep-outs before slicing.
    result = json.loads(subprocess.check_output(["plynth", "plates", str(dest), "--json"]))
    if result["errors"] or result["unplaced"] or len(result["plates"]) != 1:
        raise ValueError(f"Expected one complete plate. {result['errors']} {result['unplaced']}")
    built = result["plates"][0]
    if sorted(part["name"] for part in built["parts"]) != sorted(name for name, *_ in LAYOUT):
        raise ValueError("The plate must contain the shell, lid, switch plate and four caps")
    sliced = built.get("slice")
    if not sliced:
        raise ValueError("Bambu Studio did not return a slice")
    warnings = built["warnings"] + sliced["warnings"]
    if warnings:
        raise ValueError(warnings)
    print(built["file"], sliced["seconds"], "seconds", sliced["filaments"])


if __name__ == "__main__":
    build()
