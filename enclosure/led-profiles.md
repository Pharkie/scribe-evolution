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

## Profile F trial across the assembly

Adam chose C on the white PLA print. F keeps its nominal 4.2 mm at the
base lens centre and extends the backing from 3 to 5 mm with a bevel at
the mouth. The wall is locally thinner near L1 to clear the board. The
5 × 2.6 mm envelope is measured. The semicircular lens, 2.5 mm radius
and 0.3 mm nominal allowance are trial geometry. Do not infer grip or
diffusion from a CAD fit.

- **Base** — Set the flat side against the inner backing, lenses out.
  Feed the input tail through the gap beside USB-C to J7. Bring the
  barrel-jack end up over the backing before turning towards the stem.
  Check for pinching as the switch plate goes on.
- **Stem** — Follow the [H2 cable layout](../docs/hardware.md#routing-the-split-stem) on the short samples first.
  Lay the strip in the open front half, lenses forward.
  The rear half supplies the flat support when clipped on. Keep the
  tails clear of its feet and check that the seam closes without force.
- **Head** — Seat the hairpin in the guide first and work round from
  the open back. The cradle is shallower here to clear the bend. Check
  that the loop stays down when the head is upright and the lid is fitted.

Inspect the printed shelf for strings, check the unpowered strip can be
removed without damage and compare with C using the same light settings.
Use the installed LED count for the segment boundaries.

After building, run `./py led_sections.py` from enclosure, then open
`out/led-sections` in Plynth. The three sections use the same scale.
Hide each amber strip to see its seat. Blue shows the stem's other half.
