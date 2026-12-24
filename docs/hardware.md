# Hardware Guide

This document covers the hardware requirements, wiring, and assembly for the Scribe Evolution Thermal Printer project.

## Board

The firmware targets the **Scribe Evolution custom PCB (RevA)**: ESP32-S3-MINI-1-N8, 8MB flash, no PSRAM, with eFuse-protected printer and LED power (`s3-pcb-dev`, `s3-pcb-prod`).

ESP32-S3 Mini and ESP32-C3 Mini dev boards are no longer supported. To use one, build [release v0.2.3](https://github.com/Pharkie/scribe-evolution/releases/tag/v0.2.3), the last one that supported them; [v0.2.2](https://github.com/Pharkie/scribe-evolution/releases/tag/v0.2.2) has pre-built images for them.

### Basics

- **Scribe Evolution PCB** - see above
- **CSN-A4L thermal printer** - Thermal printing unit or compatible - similar serial thermal printers might work
- **Paper rolls** - 57.5±0.5mm width and 30mm max diameter

### Plus

- **Wires** - For connections between components
- **USB cable** - For power and programming
- **RevA board supply** - Follow the approved board power specification. J9 is a regulated output.
- **3D printed enclosure** – base, split stem and printer head.

### Components

#### 3D Printed Enclosure

For the RevA prototype, follow the [base assembly and button wiring guide](../enclosure/first-base.md). Facing the paper slot, buttons 1–4 run clockwise from the front left and connect to J6, J5, J4 and J3 respectively. The guide includes the rotated view for working from the rear.

The original Project Scribe enclosure uses different parts. Its files are available here.

- [Maker World](https://makerworld.com/en/models/1577165-project-scribe#profileId-1670812)
- [Printables](https://www.printables.com/model/1346462-project-scribe/files)

If you don't have a 3D printer, please use the original PCBWay affiliate link: https://pcbway.com/g/86cN6v

#### Electronic Components

The components might be slightly different as listings change. It's difficult to provide links for products available in different markets/locations. Check specs before purchase.

| Component                         | Amazon US               | Amazon UK                 | AliExpress                 |
| --------------------------------- | ----------------------- | ------------------------- | -------------------------- |
| Thermal Printer (CSN-A4L)         | https://amzn.to/4kr5ksq | -                         | https://is.gd/ZZoRLk       |
| Paper Rolls, BPA-free (57.5x30mm) | https://amzn.to/4kpOREP | https://amzn.to/44nqGCg   | -                          |

For EU e.g. Germany, this AliExpress link may work better for the printer:
https://is.gd/kyWcfD

For the AliExpress printer, order the variant "Color: White TU 5-9V" (i.e. TTL not RS232 and 5-9v not 12v)

**Check the interface for the specific printer and board.** RevA connects
TXD and DTR directly to 3.3 V GPIOs. Record existing designer test evidence
and the owner's confirmation before requesting more checks. For an unknown
unit, verify both outputs against ground and the cable mapping before
connection. A TTL label alone can also describe 5 V signals.

For the CSN-A4L under test on 17 December, the owner reports 3.3 V signalling
and prior bench testing by the PCB designer. The owner accepted the remaining
uncertainty for local printing, including unattended jobs. No individual
TXD or DTR voltage readings were recorded for this unit. This decision applies
only to this pairing. See the [commissioning record](a4l-commissioning.md).

**Separate QR204 incident.** In Dec 2026 a printer sold, boxed and labelled "TTL" (a QR204)
measured −6 V on TX and +6 V on DTR. With its data cable on the board, the
board restarted every 6 s, the moment it switched the printer on, and the
printer stalled. Its self-test page said "RS232" and was right. An RS232
printer needs a TTL-to-RS232 converter (a MAX3232 module) between it and the
board. Since then the board leaves the printer off for one boot after such a
restart, and the home page says why.

### Thermal Paper

#### BPA-free paper recommended

Standard thermal paper (like grocery receipts) contains BPA. For this project, choose BPA‑free paper for health safety.

Look for "phenol‑free" paper. Safe alternatives contain:

- Ascorbic acid (vitamin C)
- Urea-based Pergafast 201
- Blue4est

#### Archival considerations

Some thermal paper is treated against fading and can last 35+ years. If using Scribe Evolution for archival purposes, consider ink longevity when selecting paper rolls.

## Pin-out and Wiring

RevA has fixed signals. From the ESP32, GPIO43 transmits to the printer,
GPIO44 receives and GPIO15 observes DTR. J8 carries data and J9 supplies
the printer. The 11 October 2025 RevA production design uses U7, U10
and the output filter for the nominal 9 V printer rail. The owner and
electrical engineer have checked this design for the 5–9 V TTL A4L.
Do not apply the printer rail voltage to logic pins or use it to infer
the barrel input voltage.

## CSN-A4L Printer

> [!WARNING]
> Keep unverified units disconnected. Check the [commissioning record](a4l-commissioning.md)
> and installed firmware first. Older images can print at startup. On the
> tested pairing, saved startup power can enable the printer when the rocker
> supplies DC. The setting stays on the board if you swap printers.

One plain-text slip printed from the ESP32 through PRINTER DATA (J8) at
9600 baud on 17 December 2026. This pairing accepts unattended local jobs.
Check the roll and latch the lid when loading paper. The sensor can detect
paper with the lid slightly open. Neither a paper reading nor a successful
transmission proves the slip printed or rules out a jam or overheating.

### Fit of the white TTL + USB unit

The body behind the front lip measures approximately 77 mm wide, 53 mm
high and 41 mm deep, excluding brackets and cables. The 77.8 × 53.8 mm
opening leaves about 0.4 mm per side when centred. It also accommodates
the larger 77.4 × 53.4 mm body in the maker’s drawing.

Fit the printer with the paper slot at the top and the feed button at the
upper right. From behind, power is at the upper right and data at the upper
left above USB. Allow at least 3 mm beyond the back face for seated plugs
before bending the wires. A 4 mm gap gives more room and 5 mm is preferred.
The model reserves 9 mm for both plugs and straight wire. The exact plug
depths, socket centres and screw positions still need checking. Check both
brackets grip the 3 mm wall evenly during the first fit.

### Printer manual

https://www.manualslib.com/manual/3035820/Cashino-Csn-A4l.html

## Assembly Instructions

[Print the RevA assembly manual](assembly.pdf) for the parts inventory and
numbered build sequence from the bare board to the installed CSN-A4L, rear
lid and paper roll. The drawings use the full enclosure. Keep both printer
leads disconnected pending [A4L commissioning](a4l-commissioning.md).
See the
[regeneration instructions](../enclosure/build.md#illustrated-assembly-guide)
when changing the design.

Disconnect USB and DC power before fitting the wiring. Leave the printer unplugged.
Follow the [RevA base guide](../enclosure/first-base.md) to mount the board and route the leads
through the switch plate. Leave enough slack to lower the lid for servicing.
Insulate solder joints, check continuity and check for shorts before applying power.
Label the two-wire pairs at both ends before fitting them.

### Routing the split stem

Look down **H2 (back half) from the head end towards the base**. Turn it until the
round holder is on the left and the double holder is on the right. Both openings
face the centre. The LED strip goes in **H1 (front half)**.

| Left to right in this view | What goes there |
| --- | --- |
| Round holder | J8 · five printer data wires |
| Centre | Leave clear of loose wires so the halves can close |
| Right chamber nearest the centre | J9 · two printer power wires |
| Right chamber nearest the outside wall | J2 · two rocker switch wires |

**Fit the rocker pair first.** Both right chambers share one opening.

1. Press the two J2 wires sideways through the opening, one at a time. Guide each
   past the nearer chamber into the far chamber against the outside wall.
2. Press the two J9 wires into the nearer chamber. Check the pairs are separate.
3. Press the five J8 wires individually into the round holder on the left.
   Leave the connector housings beyond the ends of the stem.
4. Lay the strip in H1 with the rounded lenses facing the front shell and the flat
   back facing H2. Keep the wires clear of the strip backing, snap arms and seam.
5. Align the tongue and groove. Press the halves together along the seam. Check
   both sides sit flush with no trapped wires. If the seam resists, reopen and
   check the routing before pressing again.

**Check the fit on the short H1/H2 samples first.** Each opening is designed at
0.9 mm for an assumed 1.1 mm insulated wire diameter. Measure over the insulation.
AWG alone does not tell you the outside diameter. Test one wire before loading
all nine. Stop if the jaws whiten or crack, the insulation catches or the wire
needs force. Check that the wires stay in place when you turn H2 over.

### Joining the enclosure

Keep the wire ends and strip accessible. Match the alignment arrows, one on the
sloped foot in the middle of the base and one on the key of the stem's bottom
end, and click the assembled stem down into the foot. Then press the key caps
on. Feed the wires and strip through the head socket into the open back, then click the head onto the stem. Leave these
joints unglued for servicing. Check the J2 rocker and J9 printer power labels
again before connecting anything. Test the LED previews with the printer disconnected.

### Tools Required

- Soldering iron and solder
- Wire strippers
- Heat shrink tubing or electrical tape
- Multimeter (for continuity testing)
- Small files or sandpaper (for fit adjustments)

## Troubleshooting Hardware Issues

### Two printers burnt out on 8 December 2026

Two CSN-A4L printers burnt out that day, both the same way. The roll ran
out, prints waited, and a new roll went in. Within 1.3 s Scribe Evolution
then sent a "paper back" message and the two waiting prints, and asked the
printer for its status before and after each one while it was still
printing the one before. The first line of the message printed. Then the
head heated without the paper moving, burnt the paper, and was destroyed.
About 10 s later the second printer reported a temperature or voltage fault.
That status bit does not distinguish the two causes.

The cause remains unresolved. Suspected contributors include status requests
during printing, closely spaced jobs after reloading and the undocumented
ESC 7 heat command. The [offline review](a4l-review.md) records earlier
mitigations. The paired firmware checks paper before each job and omits
ESC 7, startup slips, paper-back messages, retries, remote power cycling and
idle polling.

The failed heads fed blank paper even on their own self-tests, with the
coated side facing a clean head and a 5 V bench supply. A damaged head
can heat up by itself. Keep suspect units disconnected.

- If paper stalls, the head heats unexpectedly or a slip fails to appear,
  switch off and disconnect power. Investigate before any further attempt.
- **Reloading can restart printing.** The paired printer checks for paper
  every five seconds while idle. Missing or invalid replies lengthen the
  interval up to 30 seconds. Guide the paper freely through the slot and latch
  the lid. Waiting jobs resume automatically when paper is detected.
- A fully open lid and an empty roll both gave `0x72`. A slightly open lid
  with paper covering the sensor gave `0x12`. Neither reading identifies
  lid position.

### Power Issues

**Printer not powering on:**

- Check the installed image, saved startup preference and boot guard
- Verify power connector wiring
- Test power supply voltage under load

**ESP32 not responding:**

- Ensure only one power source is connected
- Check USB cable and connection
- Try different USB port or power supply

### Communication Issues

**No printing output:**

- Check connection from ESP32 GPIO to printer TTL RX
- Test with serial monitor

**Garbled print output:**

- Indicates floating voltage/signal on the data line from ESP32
- Check ground connections
- Inspect for loose connections

### Mechanical Issues

**Paper feeding problems:**

- Check for obstructions in paper path
- Verify paper roll is the right way around

**Assembly fit issues:**

- Check 3D print quality and dimensional accuracy
- File or sand contact surfaces for better fit
- Consider reprinting problematic parts
