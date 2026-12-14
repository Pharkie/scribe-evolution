# Base LED channel test

Print the [four arcs](out/led-profiles/plates/led-profiles.3mf) together
using the same white PLA as the first base. The letters are recessed in
the small feet. The convex side is the outside of the enclosure.

| Sample | Wall at the LED centre | What to compare |
| --- | --- | --- |
| A | 3.0 mm | Current tapered groove, 3.0 mm wide with a 2 mm lip |
| B | 3.0 mm | Shaped groove, 3.3 mm wide with a 3 mm lip and bevelled entry |
| C | 4.2 mm | B moved 1.2 mm inward with solid PLA in front |
| D | 3.0 mm | Same backing position as C, with up to 1.2 mm of PLA removed behind the lens area to leave air |

All four sample the same front curve. The new grooves have an upright
back, a rounded lower corner on the lens side and a longer, gentler
shelf underneath. The foot is a print fixture. None of these changes
has been applied to the full base. A winning profile still needs a PCB,
wiring, port and switch clearance check around the complete ring.

## Compare

1. Keep the strip uncut. With power off, slide the same section into
   each open end, lenses towards the curved outer face. Rest the flat
   backing against the lip. Avoid the solder joint. Do not force a fit.
2. Use a steady colour and the same brightness. If using a pulse, compare
   the same point in its cycle. Keep the exposed strip out of the shot.
   Lock camera exposure and focus. Use the middle six LEDs, away from ends.
3. Compare A with B for seating, tilt and roughness under the shelf. Then
   compare B, C and D for visible dots and total brightness. Look for
   brighter valleys between LEDs while retaining a bright band. Reject
   a sample if it only dims the peaks. Try turning the strip inwards
   on the best fit as a separate comparison.
4. Record the best fit and the best light separately. At 160 LEDs/m the
   pitch is 6.25 mm. These arcs need roughly nine LEDs each.

## Rebuild

From the repository root with Plynth on PATH, run
`HEAVY_WORK=scb-e9yn ~/.claude/bin/heavy scribe build enclosure/py enclosure/led_profiles.py`.
The output includes individual meshes, the four-part STEP model and the
Bambu Studio project under `enclosure/out/led-profiles/`.
