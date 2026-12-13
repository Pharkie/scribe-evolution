# Scribe Evolution • RevA base fit test

Print the base shell, underside lid, switch plate and four identical caps in white PLA. Leave the head and stem off. Use four MX switches, four stabiliser pairs with their wires, four two-pin JST-XH switch leads and the RevA board. Keep USB and DC disconnected during fitting.

## Dry fit before wiring

1. Set the shell upright with the USB and DC openings towards you at 6 o’clock. The front support arrow points away at 12. Keep that orientation for the key map below.
2. Set the PCB on the underside lid with its ports towards 6 and its flat edge towards 12. Align the holes with the pegs before pressing at the edges near the four hooks. Check the board sits flat on its bosses without flexing. Stop if a peg binds.
3. Match the B arrows and offer the loaded lid up from below. Check USB and barrel plug access with disconnected cables. To reopen, use the shallow coin notch under the ports. Keep the ballast pockets empty.
4. On the loose plate, fit the stabilisers with their wires towards the centre. Fit all four switches with **both pins towards the outer rim**. A quarter or half turn on key 3 can hit C15. Try each cap on the loose plate and check both ends return freely. Remove the caps for assembly.

## Wire the plate

Use the embossed C arrow at 12 o’clock, looking down. These are the CAD key numbers and physical headers. Confirm software actions separately.

| Position | Key | Header | Modelled path | With 40 mm service slack |
|---|---|---|---:|---:|
| Upper right | 1 | J6 | 48 mm | 88 mm |
| Upper left | 2 | J3 | 49 mm | 89 mm |
| Lower left | 3 | J4 | 55 mm | 95 mm |
| Lower right | 4 | J5 | 60 mm | 100 mm |

These lengths are starting estimates per wire. Lay out the actual tails before trimming. Solder and insulate each switch pair away from the board. Dry-route the slack so the lid can lower for unplugging. The model checks the nominal runs and leaves the extra slack for you to arrange.

Connect the pairs while the plate is loose. If fitting the LED ring, seat it before closing the base and route its input to J7. For a loom rehearsal, bring the free ends for J2 (rocker), J8 (printer data) and J9 (printer power) through the centre. Leave them disconnected from power. Keep leads off the clips, plate supports and moving parts. Aim for at most 3 mm of rise above the XH housings. The plate leaves 3.16 mm. Stop if it presses on the wires or lifts a plug.

## Close and test

Match both C arrows at 12. Tilt the front up slightly, slide both rear tongues into their slots, then lower the plate. Press beside each of the three catches. Verify all six arms engage and the plate sits level. Fit the caps, engaging the centre and both stabilisers together. Press each at the centre and both ends. Check for full travel, free return and no neighbouring movement. Check the lid can still lower without pulling on the connectors.

To release the plate, remove the caps, ease the front pair of arms inward, lift the front, release the other arms and draw the plate forward. Avoid pulling on the centre spigot.

## Regenerate the plate

After building the enclosure, run `enclosure/py enclosure/first_base.py` from the project root with Plynth on the path. It uses the current production meshes, places the four caps together beside the round parts and checks the Bambu slice. Open `enclosure/out/first-base/plates/white-pla.3mf` as a project to keep the layout and settings.
