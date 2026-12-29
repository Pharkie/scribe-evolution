# Scribe Evolution • RevA base fit test

Print the base shell, underside lid, switch plate and four identical caps in white PLA. Leave the head and stem off. Use four MX switches, four stabiliser pairs with their wires, four two-pin JST-XH switch leads and the RevA board. Keep USB and DC disconnected during fitting.

## Dry fit before wiring

1. Set the shell upright with the USB and DC openings towards you at 6 o’clock. The front support arrow points away at 12. This is the assembly view in the diagram below.
2. Set the PCB on the underside lid with its ports towards 6 and its flat edge towards 12. Align the holes with the pegs before pressing at the edges near the four hooks. Check the board sits flat on its bosses without flexing. Stop if a peg binds.
3. Match the B arrows and offer the loaded lid up from below. Check USB and barrel plug access with disconnected cables. To reopen, use the shallow coin notch under the ports. Keep the ballast pockets empty.
4. On the loose plate, fit the stabilisers with their wires towards the centre. Fit all four switches with **both pins towards the outer rim**. A quarter or half turn on key 3 can hit C15. Try each cap on the loose plate and check both ends return freely. Remove the caps for assembly.

## Wire the plate

Button numbers run clockwise from the front left **when facing the paper slot**. For assembly, rotate the base so the ports are nearest you and the C arrow points away. Both diagrams look down from above. Label the switch tails before turning the plate over.

```text
Facing the printer                 Assembly view
   USB-C and DC                      C arrow ↑
  2 / J5    3 / J4                 4 / J3    1 / J6

  1 / J6    4 / J3                 3 / J4    2 / J5
    Paper slot                      USB-C and DC
       You                              You
```

| Button | Facing the printer | Header | GPIO | Held colour | Modelled path | With 40 mm slack |
|---|---|---|---:|---|---:|---:|
| 1 / A | Front left | J6 | 8 | Hot pink | 48 mm | 88 mm |
| 2 / B | Back left | J5 | 7 | Turquoise | 60 mm | 100 mm |
| 3 / C | Back right | J4 | 6 | Violet | 55 mm | 95 mm |
| 4 / D | Front right | J3 | 5 | Soft peach | 49 mm | 89 mm |

The four printed caps are interchangeable. Each switch gets its number from the header it plugs into. In Plynth, Play follows 1 → 2 → 3 → 4. If you used the earlier guide, keep the same physical connections. Its assembly view labelled J3 and J5 in the opposite order.

These lengths are starting estimates per wire. Lay out the actual tails before trimming. Solder and insulate each switch pair away from the board. Dry-route the slack so the lid can lower for unplugging. The model checks the nominal runs and leaves the extra slack for you to arrange.

### Pass the leads through C1

<!-- cut-list -->
Cut each lead to its whole length, from the board plug's crimp to its far end: J8's five wires 296 mm, J9's two 334 mm, J2's two 235 mm and the LED link 123 mm. J8 and J9 include 45 mm of slack past the printer's plug, and J8, J9 and J2 include 40 mm for the lid to come down. The rocker's own two wires, from its plug to its tabs, are 65 mm.
<!-- /cut-list -->

1. Keep USB and DC disconnected. Seat the ring in the base. Pass the head end of the joined strip **up** through the centre of the loose plate until only the flexible three-wire link crosses the hole. Leave slack to lift the stem into F1, the sloped foot on the plate.
2. Pass the small **board ends down** through the same hole from above, one at a time. Start with J8 (five-pin PRINTER DATA), then J9 (two-pin PRINTER PWR), then the small J2 rocker plug. Keep the larger printer plugs above C1. The switch body stays at the head. Do not force a housing or pull on its wires.
3. Support B1 as you lower it from below on the service slack (allow 40 mm). Connect the four keys, LED input J7 and rocker J2. Leave the labelled printer leads disconnected and insulated until [commissioning](../docs/a4l-commissioning.md). To access their board headers later, lower B1 again with power disconnected.
4. Match the B arrows and refit B1. Keep leads off clips, supports and moving parts. Aim for at most 3 mm of rise above the XH housings. The plate leaves 3.16 mm. Stop if it presses on the wires or lifts a plug.

For the full build, follow the [split stem wiring order](../docs/hardware.md#routing-the-split-stem) before clipping the halves together.

## Close and test

Match both C arrows at 12. Tilt the front up slightly, slide both rear tongues into their slots, then lower the plate. Press beside each of the three catches. Verify all six arms engage and the plate sits level. For the full build, fit the stem before the caps: they hide the F arrow on the foot. Fit the caps, engaging the centre and both stabilisers together. Press each at the centre and both ends. Check for full travel, free return and no neighbouring movement. Check the lid can still lower without pulling on the connectors.

To release the plate, remove the caps, ease the front pair of arms inward, lift the front, release the other arms and draw the plate forward. Avoid pulling on the sloped foot in the middle.

## Check the electronics after fitting

1. With power disconnected, check the switch leads against the diagram. J2 is the rocker connection and J9 is printer power. Label them separately. The mechanical test needs neither the printer nor the head.
2. If the LED strip is installed and powered, preview each region under **Settings → LEDs**. The estimated order from the USB-C end is B → A → D → C, then stem and head. This is the strip path. The button numbers stay the same. Adjust the ends to the installed pixels and save once each preview lights the right area.
3. Check the assigned actions before pressing a button, since a press can run an automation. Hold each key briefly and compare the region and colour with the table. If the wrong input registers, check the header. If the input is right but the wrong area lights, check the LED map. Test the centre and both ends again with the lid closed.

## Regenerate the plate

After building the enclosure, run `enclosure/py enclosure/first_base.py` from the project root with Plynth on the path. It uses the current production meshes, places the four caps together beside the round parts and checks the Bambu slice. Open `enclosure/out/first-base/plates/white-pla.3mf` as a project to keep the layout and settings.
