"""Full RevA build manual. Run ./guide to build or ./guide --check to detect drift."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
PDF = ROOT.parent / "docs" / "assembly.pdf"
CACHE = ROOT / "out" / "manual"


def digest(paths):
    h = hashlib.sha256()
    for path in sorted(paths):
        h.update(path.name.encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def figure_key():
    return digest([*ROOT.glob("cad_*.py"), *(ROOT / f for f in (
        "guide_figures.py", "howto.py", "model.py", "params.py", "pcb_reva.json", "requirements.txt"))])


def revision():
    return hashlib.sha256((figure_key() + digest([Path(__file__), ROOT / "guide",
        ROOT / "first-base.md", ROOT.parent / "docs" / "hardware.md",
        ROOT.parent / "docs" / "a4l-commissioning.md"])).encode()).hexdigest()


def check():
    if not PDF.exists() or revision().encode() not in PDF.read_bytes():
        raise SystemExit("Assembly PDF missing or out of date. Run enclosure/guide and inspect every page.")
    print("Assembly PDF matches its sources.")


if __name__ == "__main__" and sys.argv[1:] == ["--check"]:
    check()
    sys.exit()

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

W, H = A4
INK, MUTE, RULE, BLUE = "#14263B", "#455972", "#C9D5DD", "#005FAD"
DARK = {"J2": "#AA204C", "J8": "#006D75", "J9": "#5141B4"}


class Guide:
    def __init__(self, path, data):
        self.c = Canvas(str(path), pagesize=A4, invariant=1, pageCompression=1)
        self.c.setTitle("Scribe Evolution | Rev A assembly guide")
        self.c.setAuthor("Scribe Evolution")
        self.c.setKeywords(revision())
        self.number = 0
        self.d = data

    def text(self, x, y, text, size=10.5, bold=False, colour=INK, centre=False, limit=None):
        font = "Helvetica-Bold" if bold else "Helvetica"
        width = self.c.stringWidth(text, font, size)
        if limit and width > limit:
            raise ValueError(f"Text too wide ({width:.1f} > {limit}): {text}")
        self.c.setFillColor(HexColor(colour))
        self.c.setFont(font, size)
        self.c.drawString(x - (width/2 if centre else 0), H-y, text)

    def line(self, x, y, u, v, colour=RULE, width=.7):
        self.c.setStrokeColor(HexColor(colour))
        self.c.setLineWidth(width)
        self.c.line(x, H-y, u, H-v)

    def tag(self, x, y, label, colour=INK, size=9):
        width = self.c.stringWidth(label, "Helvetica-Bold", size) + 8
        self.c.setFillColor(HexColor(colour))
        self.c.setStrokeColor(HexColor("#FFFFFF"))
        self.c.setLineWidth(.7)
        self.c.roundRect(x-width/2, H-y-size/2-2.6, width, size+5.2, 3, stroke=1, fill=1)
        self.text(x, y+size*.34, label, size, True, "#FFFFFF", True)

    def image(self, key, x, y, w, h):
        self.c.drawImage(str(CACHE / (key+".png")), x, H-y-h, w, h)

    def start(self, title, subtitle):
        n = self.c.getPageNumber()
        self.c.bookmarkPage(str(n))
        self.c.addOutlineEntry(title, str(n))
        self.text(30, 32, "SCRIBE EVOLUTION    /    REV A", 10, True, BLUE)
        self.text(455, 32, f"ASSEMBLY     {n} / 7", 10, True, MUTE)
        self.text(30, 63, title, 24, True, limit=535)
        self.text(30, 82, subtitle, 10.5, False, MUTE, limit=535)
        self.line(30, 94, 565, 94, BLUE, 1.4)

    def end(self, note):
        self.line(30, 797, 565, 797)
        self.text(30, 816, note, 9, True, MUTE, limit=535)
        self.c.showPage()

    def wrap(self, x, y, words, width, bottom, size=11):
        line = ""
        for word in words.split() + [None]:
            trial = (line + " " + (word or "")).strip()
            if word and self.c.stringWidth(trial, "Helvetica", size) <= width:
                line = trial
                continue
            if y > bottom:
                raise ValueError(f"Overflow on page {self.c.getPageNumber()}: {words}")
            self.text(x, y, line, size, limit=width)
            line = word
            y += size * 1.33

    def scene(self, name, x, y, w, h):
        view = self.d["views"][name]
        a, b = view["size"]
        scale = min(w/a, h/b)
        left, top = x+(w-a*scale)/2, y+(h-b*scale)/2
        self.image(name, left, top, a*scale, b*scale)
        used = []
        for label, (u, v) in view["marks"].items():
            px, py = left+u*a*scale, top+v*b*scale
            tx = x+16 if u < .5 else x+w-16
            ty = max(y+10, min(y+h-10, py+(14 if v > .5 else -14)))
            if any(tx == i and abs(ty-j) < 20 for i, j in used):
                ty += 24 if ty < y+h/2 else -24
            used.append((tx, ty))
            self.line(px, py, tx, ty, INK, .9)
            self.c.setFillColor(HexColor(INK))
            self.c.circle(px, H-py, 2, fill=1, stroke=0)
            self.tag(tx, ty, label, DARK.get(label, INK))

    def step(self, y, h, title, copy, x=300):
        self.number += 1
        self.tag(x+12, y+22, f"{self.number:02}", BLUE, 11)
        self.text(x+35, y+27, title, 14, True, limit=530-x)
        self.wrap(x, y+50, copy, 565-x, y+h-6)

    def rows(self, y, rows):
        h = (797-y)/len(rows)
        for key, title, copy in rows:
            if y > 95:
                self.line(30, y, 565, y)
            if key == "caps":
                size = h-18
                left = 150-size/2
                self.image(key, left, y+9, size, size)
                for i, ref in enumerate(self.d["keys"]):
                    u, v = self.d["caps"][ref]
                    self.tag(left+size*u, y+9+size*v, f"{i+1} / {ref}", INK, 8)
            else:
                self.scene(key, 30, y+6, 254, h-12)
            self.step(y, h, title, copy)
            y += h

    def inventory(self):
        self.start("Assembly manual", "Lay out the 11 printed pieces and the hardware. Leave USB and DC disconnected throughout the build.")
        self.scene("desk", 388, 121, 177, 324)
        self.text(476, 459, "ASSEMBLED   /   FRONT", 9, True, MUTE, True)
        for i, (key, code, title) in enumerate([
            ("bottom","B1","Bottom lid"), ("shell","B2","Base shell"), ("plate","C1","Switch plate"),
            ("keys","K","4 keycaps"), ("halves","H1 + H2","2 stem halves"), ("housing","A2","Head body"),
            ("cover","A1","Rear lid"), ("pcb","PCB","Controller"), ("mx","4 sets","MX + 2U stabiliser"),
            ("rocker","J2","Mini rocker"), ("printer","P","CSN-A4L"), ("clamps","L + S","2 sets fitted to P")]):
            x, y = 84+118*(i%3), 100+97*(i//3)
            self.image("part-"+key, x-44, y, 88, 66)
            self.tag(x, y+67, code, INK, 8)
            self.text(x, y+87, title, 9.3, True, INK, True, 116)
        self.line(30, 500, 565, 500)
        for i, (title, copy) in enumerate([
            ("Base hardware", "Six self-adhesive feet (10 x 3.1 mm), four plate-mount stabiliser pairs with wires and four two-wire JST-XH switch leads."),
            ("Lighting", "5 x 2.6 mm strip, 160 LEDs/m. Prepare a base run and a continuous stem and head run with a three-wire link and JST-XH input."),
            ("Harnesses", f"Label both ends: XH pairs for the rocker and printer power, an inline XH rocker joint, the five-pin PH data lead. Cut each to its whole length, slack included: J8 {self.d['cuts']['J8']} mm, J9 {self.d['cuts']['J9']}, J2 {self.d['cuts']['J2']}, LED link {self.d['cuts']['LED link']}; the rocker's own wires {self.d['cuts']['rocker wires']}."),
            ("At the bench", "PH1 screwdriver with at least 45 mm of shaft, solder kit, heat-shrink, meter, blunt tool and thermal paper (57.5 ± 0.5 mm wide, up to 30 mm across).")]):
            y = 524+55*i
            self.text(30, y, title, 11, True, BLUE)
            self.wrap(141, y, copy, 424, y+39, 10.5)
        self.text(30, 751, "BEFORE YOU START", 10, True, DARK["J2"])
        self.wrap(30, 769, "Use prepared leads with verified pinouts. Keep the A4L disconnected throughout assembly. Check the commissioning record for your board and printer before connecting either lead.", 535, 791, 10.5)
        self.end("Orange highlights the printed parts being fitted. Blue arrows show which way to move them.")

    def base(self):
        self.start("Mount the PCB", "For the base, work from behind. Keep the ports nearest you and the flat edge of the board away from you.")
        self.image("board", 45, 103, 211, 211)
        for ref, (u, v) in self.d["board"].items():
            self.tag(45+211*u, 103+211*v, ref, DARK.get(ref, INK), 8)
        self.text(150, 326, "DC       /       USB-C", 9, True, MUTE, True)
        self.step(100, 92, "Identify the headers", "Read the labels on the PCB. ROCKER and PRINTER PWR look alike. Mark both ends of each lead.")
        for i, (ref, title, plug) in enumerate([
            ("J2", "ROCKER", "XH   /   2 pins"), ("J3–J6", "BTN1 to BTN4", "XH   /   2 each"),
            ("J7","LED STRIP","XH   /   3 pins"), ("J8","PRINTER DATA","PH   /   5 pins"), ("J9","PRINTER PWR","XH   /   2 pins")]):
            y = 210+25*i
            self.tag(320, y, ref, DARK.get(ref,INK), 8.5)
            self.text(352, y+3, title, 10.5, True)
            self.text(467, y+3, plug, 10, False, MUTE)
        self.rows(340, [
            ("feet","Stick on the feet", "Turn B1 over. Clean the six shallow recesses and let them dry. Centre a clear bumper in each recess, flat adhesive face down. Turn B1 feet down on the bench."),
            ("mount","Press PCB onto B1", "Lower the four board holes over the pegs. Press at the edges beside the four hooks until they catch. Check the board rests flat on its supports. Stop if a peg binds or the board bends."),
            ("bottom","Clip B1 into B2", "Match the B arrows and line up both ports with the openings. Push the loaded lid up into the shell. Check the rim sits flush all round and both sockets are accessible.")])
        self.end("Keep USB and DC unplugged. The header colours identify routes in this manual, independent of wire colour.")

    def controls(self):
        self.start("Wire the base and fit the keys", "Keep the ports towards you. C2 is the top rim of B2. The four K caps are interchangeable.")
        self.rows(94, [
            ("ring","Seat the LED strip", "Place the J7 input by USB-C. Lower the strip into the open channel, lenses out. From the DC end take the three-wire link over the lip towards the centre. Match 5 V and GND. Link data out to the stem input."),
            ("switch","Fit four switch sets", "Clip the 2U stabilisers into C1 with wires towards the centre. Seat an MX switch between each pair with both pins towards the rim. Key 3 can hit C15 if turned. Check the stabilisers swing freely."),
            ("caps","Label the switch tails", "Use this top view before flipping C1. Wire 1/A to BTN4, 2/B to BTN3, 3/C to BTN2 and 4/D to BTN1. Solder one wire to each switch pin away from the board. Insulate and check each pair with a meter."),
            ("wired","Connect the loom", "Feed the strip up through C1 until only the link crosses it. Pass board plugs down one at a time, J8, J9, then J2. Lower B1, connect keys, J7 and J2. Park J8 and J9 insulated. Refit B1."),
            ("close","Lower C1 onto C2", "Match the C arrows. Engage the two rear tongues and lower the front until the catches seat. Leave service slack clear of clips and supports. Keep bends within 3 mm above the XH plugs. Reopen if a lead lifts a plug."),
            ("keyfit","Press on the caps", "Line up each cap with the MX stem and both stabilisers. Press evenly over all three posts. Each key should travel and return freely at the centre and both ends.")])
        self.end("Facing the paper slot, 1 is front left, 2 back left, 3 back right and 4 front right.")

    def stem(self):
        self.start("Route the cables and fit the stem", "Look down from the head towards the base. Turn H2 so its round holder is on the left. Both openings face in.")
        self.image("stem", 45, 120, 230, 230)
        for ref, (u, v) in self.d["stem"].items():
            x, y = 45+230*u, 120+230*v
            tx, ty = {"J2":(262,319), "J8":(58,315), "J9":(191,350)}[ref]
            self.line(x, y, tx, ty, DARK[ref], 1.15)
            self.tag(tx, ty, ref, DARK[ref])
        self.tag(160, 169, "LED", "#735300", 8)
        self.tag(72, 167, "H1", MUTE)
        self.tag(61, 241, "H2", MUTE)
        self.step(100, 98, "J2 first, far right", "Insert one rocker wire sideways at a time. Push each past the first chamber into the pocket against the outside wall.")
        self.step(198, 90, "J9 next, inner right", "Seat the two printer power wires in the same holder, in the chamber nearest the centre.")
        self.step(288, 100, "J8 last, round holder", "Ease the five data wires into the left holder separately. Turn H2 over to check they stay in. Keep all plugs beyond the ends.")
        self.line(30, 393, 565, 393)
        self.wrap(30, 414, f"Try one wire first. The {self.d['mouth']:g} mm opening assumes {self.d['diameter']:g} mm over the insulation. Stop if the jaws whiten or the insulation snags. Leave the middle clear.", 535, 443, 10.5)
        self.rows(449, [
            ("seam","Close H1 over H2", "Keep the link slack. Lower the strip into the open H1 tray, lenses towards the shell. Align the tongue and groove. Press along the seam for four clicks on each side. If a gap remains, reopen and check the strip, snap arms and wires."),
            ("foot","Attach the stem to C1", "F1 is the raised collar on the switch plate. F2 is the lower end of the stem. Line up the F arrows. Guide the slack clear as you press F2 straight onto F1 until it clicks. Keep the strip and plugs accessible at the top.")])
        self.end("Keep both stem joints free of glue so the head and base can be removed for servicing.")

    def head(self):
        self.start("Fit the head and lighting", "Set the rear lid A1 aside. Work through the open back of A2 before the printer occupies the centre.")
        self.rows(94, [
            ("button","Prepare the rocker", f"Solder two wires, {self.d['cuts']['rocker wires']} mm long (see Harnesses on page 1), from the inline two-pin XH header to the rocker tabs. Heat-shrink each joint separately. Pass the header up through the opening behind the socket and leave the rocker hanging below it. It is clipped in at the last step of this page."),
            ("join","Press G2 onto G1", "Support the base. Feed the loose strip and three leads up through socket G2 into the open back. Align the key on the stem top G1 with the slot in G2. Press along the tilt until it clicks. Check that nothing is trapped at the joint."),
            ("loop","Seat the head strip", "Rear view, shell shown see-through. Twist the riser a quarter turn, then bend it down to the right. Slide the leg between the fins to the stop, bend under the outer fin. Seat the strip up the right wall, across the top and down the left to the floor. Keep lenses out. Use a blunt tool beside the ribs."),
            ("harness","Join the rocker lead", "Bring J2 between the sleeve and the rocker. Check both labels before mating the inline plug. Loop the tails above the tabs. Park the joint above the lower right lid rib, clear of the screw paths. Keep J8 and J9 separate. The rocker still hangs below the head."),
            ("clip","Clip in the rocker", "With the strip pressed in and J2 joined, pull the rocker up by its wires and push it in from below, body first, long side across, until both clips catch.")])
        self.end("Move the rocker both ways with power disconnected. Check for a free click and leave it switched off.")

    def printer(self):
        self.start("Install the CSN-A4L", "Compare the actual unit and brackets with the drawings. Stop if the hardware differs or the plugs do not fit.")
        self.rows(94, [
            ("ports","Remove both brackets", "P comes with both brackets fitted. Loosen the screws and slide each bracket off towards the rear. Keep each screw with its bracket. Leave PRINTER DATA and PRINTER PWR unplugged. The colours show estimated socket positions from behind. Keep leads clear of the side grooves."),
            ("insert","Slide P in from the front", "Support A2 with one hand. With the paper door facing you, insert the back of the printer through the front opening. Slide it straight in until the bezel rests evenly against the face. Check through the open back that the leads are free."),
            ("rails","Refit the brackets", "Hold the bezel against the front. From the open rear, slide each clear bracket L and its screw S back along the side groove. The wide U-shaped end faces the bezel and the screw head faces you. A2 is hidden here to show the grooves."),
            ("clamp","Secure the printer", "Hold the bezel flat. From the open rear, use a PH1 screwdriver to snug each screw in turn. The two brackets should bear against the inside front wall, clamping it against the bezel. Stop if the wall bows. Check the printer stays put and the paper door opens freely.")])
        self.end("To remove P, support the bezel, loosen both screws, slide L out backwards and withdraw P from the front.")

    def finish(self):
        self.start("Close the case and load paper", "Leave the power cables off. Finish with a mechanical check on a flat desk.")
        self.scene("back", 30, 104, 254, 175)
        self.step(106, 176, "Clip A1 onto A2", "Check the leads once more. No wire attaches to the rear lid. Seat its top edge first, then press the bottom edge home. Check all four hooks catch and the seam sits flush. To reopen, ease the bottom notch out with a coin and release the top.")
        self.line(30, 296, 565, 296)
        self.scene("desk", 30, 312, 246, 390)
        self.step(310, 154, "Load a thermal roll", "Open the front paper door. Set in the roll with the coated side facing the print head. Bring the free end out through the slot and latch the door. Check the paper runs freely. Steady the head with one hand when tearing paper.")
        self.step(477, 181, "Check the finished unit", "Stand Scribe Evolution on its six feet with the paper slot facing you. Check the base sits level and the head is secure. Press all four keys at both ends. Check the rocker moves freely and both rear ports are clear. Confirm the printer stays seated when you open the door.")
        self.text(153, 710, "FRONT   /   READY FOR INSPECTION", 9, True, MUTE, True)
        self.line(30, 728, 565, 728)
        self.text(30, 750, "STOP BEFORE POWER-UP", 11, True, DARK["J2"])
        self.wrap(30, 769, "Check the installed firmware and the commissioning record before power-up. Older builds may print at startup. Keep unverified printers disconnected. Only the tested pairing is approved for unattended local jobs.", 535, 791, 10.5)
        self.end("Commissioning record    /    docs/a4l-commissioning.md                           Wiring reference    /    docs/hardware.md")
        self.c.save()


def main():
    import tempfile
    key = figure_key()
    stamp = CACHE / "source"
    manifest = CACHE / "figures.json"
    current = stamp.is_file() and stamp.read_text() == key and manifest.is_file()
    if current:
        views = ["board", "caps", "stem", *json.loads(manifest.read_text())["views"]]
        current = all((CACHE / (view + ".png")).is_file() for view in views)
    if not current:
        stamp.unlink(missing_ok=True)
        from guide_figures import generate
        generate(CACHE)
        stamp.write_text(key)
    data = json.loads(manifest.read_text())
    if data["keys"] != ["J6", "J5", "J4", "J3"] or data["plugs"] != {
        **{f"J{i}": ["XH", 2] for i in (2, 3, 4, 5, 6, 9)}, "J7": ["XH", 3], "J8": ["PH", 5]
    }:
        raise ValueError("Wiring changed. Review captions and mapping before publishing.")
    with tempfile.TemporaryDirectory(dir=PDF.parent) as tmp:
        path = Path(tmp) / PDF.name
        guide = Guide(path, data)
        guide.inventory()
        guide.base()
        guide.controls()
        guide.stem()
        guide.head()
        guide.printer()
        guide.finish()
        path.replace(PDF)
    check()


if __name__ == "__main__":
    main()
