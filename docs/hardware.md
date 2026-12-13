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
- **5V USB power supply** - Must be capable of higher currents (2.4A+ recommended, only needed during thermal printing)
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

**Measure a new printer before its data cable goes on the board.** Power the
printer on its own and measure its TX pin against GND. TTL reads +3.3 to +5 V;
RS232 reads about −6 V (with DTR about +6 V). The board's printer pins take
0 to 3.3 V. In Dec 2026 a printer sold, boxed and labelled "TTL" (a QR204)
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

### ESP32 to CSN-A4L Printer Connection

The project uses ESP32 UART for bidirectional communication with the printer:

| Printer Pin | ESP32 Pin                        | Power Supply Pin | Description                    |
| ----------- | -------------------------------- | ---------------- | ------------------------------ |
| TTL RX      | GPIO 43 by default, configurable | -                | MCU Transmit to printer        |
| TTL TX      | GPIO 44 by default, configurable | -                | Printer status/feedback to MCU |
| TTL GND     | GND                              | GND              | Common Ground                  |
| Power VH    | -                                | 5V               | Printer VIN                    |
| Power GND   | GND                              | GND              | Printer GND                    |

**Note:** The PCB's default pins (printer TX 43, RX 44, DTR 15) are in `src/config/boards/esp32s3_custom_pcb.h`; Settings → Device can change the TX pin. The printer supports bidirectional communication for status queries and realtime feedback.

**Optional printer connections:**

- TTL NC = Not Connected should be.. not connected.
- TTL DTR (Data Terminal Ready) - optional flow control

Unused wires can be removed from the connector to reduce clutter and confusion.

### Power Requirements

> [!IMPORTANT]
> Power safety
>
> - Never power the printer directly from the ESP32 — you may damage the microcontroller.
> - Power the ESP32 from only one source at a time: either USB (during programming) OR the 5V pin (during operation).
> - Use a dedicated 5V power supply capable of 2.4A+ for the shared power rail.

### Wiring Diagram

```
5V Power Supply
├── VCC → Printer Power VH
├── GND → Common Ground Rail
│
ESP32 (the PCB has this wiring built in)
├── GND → Common Ground Rail
├── 5V ← Power Supply
├── GPIO43 (default; configurable) → Printer TTL RX
└── USB ← cable to PC when programming
│
Thermal Printer (CSN-A4L)
├── Power VH ← 5V Power Supply VCC
├── Power GND → Common Ground Rail
├── TTL RX ← ESP32 TX (GPIO43 default; configurable)
└── TTL GND → Common Ground Rail
```

## CSN-A4L Printer

> [!WARNING]
> Keep replacement A4Ls disconnected from Scribe pending [safety review and validation](a4l-review.md).
> Normal boot can print automatically. The historical test notes below are not clearance to connect a replacement.

### Power

The CSN-A4L thermal printer cannot be powered via typical USB ports on e.g. your PC because they don't provide enough power. It requires dedicated power.

- **Power connector**: 3-pin (2 pins used)
- **Voltage**: 5V
- **Current**: High current during printing is reason for 2.4A+ power supply requirement.

### Testing

To test your printer:

1. Hold down the front button
2. Apply 5V power to the POWER connector (2 pins)
3. The printer should perform a self-test and print a test pattern
4. You could use a bench power supply with crocodile clips for initial testing

### Printer manual

https://www.manualslib.com/manual/3035820/Cashino-Csn-A4l.html

## Assembly Instructions

Verify printing works before assembly.

### Assembly Process

1. **Route Power Cable**
   - Thread USB power cable through base channel
   - Leave sufficient length for internal connections

2. **Prepare Electronics**
   - Solder connections according to wiring diagram
   - Test continuity and isolation of all connections
   - Heat shrink or tape all exposed connections

3. **Test**
   - Connect power and test basic functionality
   - Print a test page to verify operation
   - Check for any shorts or connection issues

4. **Final Assembly**
   - Carefully place electronics in head unit
   - Ensure no wires are pinched or stressed
   - Secure components without permanent adhesive (in case service is needed)
   - Fit base to head unit and glue it together

### Tools Required

- Soldering iron and solder
- Wire strippers
- Heat shrink tubing or electrical tape
- Multimeter (for continuity testing)
- Small files or sandpaper (for fit adjustments)
- CA glue or epoxy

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

Nobody knows which part broke the printer: status questions while it was
printing, prints sent back to back straight after a new roll, or the heat
command Scribe Evolution sent before every print, which the printer's
manual does not list. So the firmware no longer does any of them:

- It asks the printer for its status only while it is idle, at least 30 s
  after the last print was sent. The timer cannot verify physical completion.
- It sends each print only once the one before has had time to print
  (0.4 s a line, at least 4 s), so prints never go out in a burst. After a
  new roll the "paper back" message prints alone, then the waiting prints
  one at a time.
- It sends no heat command: the printer heats as its own self-test does.
- It never prints a job twice.

How to tell a burnt-out head: the printer feeds paper but prints blank,
its own self-test included (hold the front button while switching it on),
even on a bench 5 V supply, with the coated side of the paper facing the
head and the head clean. The head may also get hot by itself. Bin it: no
command repairs it.

- If a print doesn't come out, open the lid and check the paper before you
  print anything else.
- After loading a roll, check the paper runs freely out of the slot before
  you close the lid.
- An open lid shows as out of paper: the printer never reports its cover.

### Power Issues

**Printer not powering on:**

- Check 5V supply capacity (needs 2.4A+)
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
