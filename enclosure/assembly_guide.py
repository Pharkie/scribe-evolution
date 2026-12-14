"""Two A4 bench sheets. Run ./guide to build or ./guide --check to detect drift."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
PDF = ROOT.parent / "docs" / "assembly.pdf"
CACHE = ROOT / "out" / "guide"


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
        ROOT / "first-base.md", ROOT.parent / "docs" / "hardware.md"])).encode()).hexdigest()


def check():
    if not PDF.exists() or revision().encode() not in PDF.read_bytes():
        raise SystemExit("Assembly PDF missing or out of date. Run enclosure/guide and inspect both pages.")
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
        self.c.setTitle("Scribe Evolution | RevA assembly guide")
        self.c.setAuthor("Scribe Evolution")
        self.c.setKeywords(revision())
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

    def start(self, number, title, subtitle):
        self.text(30, 32, "SCRIBE EVOLUTION    /    REV A", 10, True, BLUE)
        self.text(451, 32, f"ASSEMBLY     {number} / 2", 10, True, MUTE)
        self.text(30, 63, title, 24, True)
        self.text(30, 82, subtitle, 10.5, False, MUTE, limit=535)
        self.line(30, 94, 565, 94, BLUE, 1.4)

    def row(self, index, key, title, lines):
        y = 393 + index*101
        self.line(30, y, 565, y)
        width, height = 132, 132*440/620
        for x, state in [(29, "apart"), (164, "home")]:
            self.image(key+"-"+state, x, y+3, width, height)
        placed = []
        for label, (px, py) in self.d["joints"][key].items():
            x, yy = 29 + px*width/620, y + 3 + py*height/440
            # Place labels outside the coloured parts, with a leader to
            # the actual engraved mark projected by the joint renderer.
            tx = 43 if x < 95 else 147
            ty = max(y+14, min(y+86, yy + (-15 if yy < y+50 else 15)))
            if key in ("B", "C"):
                tx = 43 if label.endswith("1") else 147
            if any(abs(tx-a) < 22 and abs(ty-b) < 16 for a, b in placed):
                raise ValueError(f"Overlapping joint labels on {key}")
            placed.append((tx, ty))
            self.line(x, yy, tx, ty, INK, .8)
            self.c.setFillColor(HexColor(INK))
            self.c.circle(x, H-yy, 1.6, fill=1, stroke=0)
            self.tag(tx, ty, label, "#924700" if label.endswith("1") else MUTE, 8)
        self.tag(316, y+21, key, BLUE, 10)
        self.text(333, y+25, title, 13, True, limit=232)
        for i, line in enumerate(lines):
            self.text(307, y+43+13.3*i, line, 10, limit=258)

    def joints(self, rows):
        for x, t in [(30,"ALIGN"), (166,"SEATED"), (307,"JOINT INDEX   /   BLUE ARROW = PUSH")]:
            self.text(x, 385, t, 8.8, True, BLUE)
        for i, row in enumerate(rows):
            self.row(i, *row)
        self.line(30, 797, 565, 797)
        self.text(30, 816, "Joint labels identify the test pieces. Match the arrows on the full parts.", 9, False, MUTE)
        self.text(474, 816, "REV A   /   FIT TRIAL", 8.5, True, MUTE)
        self.c.showPage()

    def base(self):
        self.start(1, "Wire the board and fit the base",
                   "Disconnect USB and DC. Look down from above, with both ports nearest you and the paper slot away.")
        self.text(30, 113, "01   /   RevA board", 12, True)
        self.image("board", 37, 120, 232, 232)
        for ref, (u, v) in self.d["board"].items():
            self.tag(37+232*u, 120+232*v, ref, DARK.get(ref, INK), 8)
        self.text(153, 362, "DC       /       USB-C", 9, True, MUTE, True)
        self.text(297, 113, "02   /   Switch plate", 12, True)
        self.image("caps", 301, 124, 138, 138)
        for i, ref in enumerate(self.d["keys"]):
            u, v = self.d["caps"][ref]
            self.tag(301+138*u, 124+138*v, str(i+1), INK, 9)
            self.text(453, 154+23*i, f"{i+1}   {chr(65+i)}   /   {ref}", 11, True)
        self.text(453, 134, "KEY     HEADER", 8.5, True, MUTE)
        self.text(297, 278, "Fit each switch with its pins towards the rim.", 10.5)
        self.text(297, 292, "Point the stabiliser wires towards the centre.", 10.5)
        for i, (ref, name) in enumerate([("J7","Base LED input"), ("J8","Printer data"),
                                        ("J9","Printer power"), ("J2","Rocker switch")]):
            y = 309 + i*16
            kind, count = self.d["plugs"][ref]
            self.tag(309, y, ref, DARK.get(ref,INK), 8.5)
            self.text(330, y+3, name, 10, True)
            self.text(450, y+3, f"JST-{kind}   /   {count} wires", 9.5, False, MUTE)
        self.joints([
            ("D", "Mount the board", [
                "D1 shows the underside lid. Align all four holes",
                "with the pegs. Press near the hooks until the",
                "board sits flat. Keep the ports facing you."]),
            ("E", "Check a tight peg", [
                "Optional test only. Try the marked gauge on",
                "two board holes if the fit is tight. Stop if the",
                "board flexes. Leave the gauge out of the build."]),
            ("B", "Clip in the lid", [
                "Match the B arrows. Push the loaded lid B1",
                "up into shell B2. Check both ports are clear.",
                "Seat the LED ring with its lenses facing out.",
                "Fit each labelled lead to its matching header."]),
            ("C", "Lower the switch plate", [
                "Feed J2, J8, J9 and the strip through the centre.",
                "Match the C arrows. Engage the rear tongues",
                "of plate C1 in shell C2. Lower the front, check",
                "for trapped wires and fit the four caps."])])

    def stem(self):
        self.start(2, "Route the stem and attach the head",
                   "Look down from the head towards the base. Turn H2 until its round holder is on the left.")
        self.text(30, 113, "03   /   Stem cross-section", 12, True)
        self.image("stem", 45, 120, 230, 230)
        for ref, (u, v) in self.d["stem"].items():
            x, y = 45+230*u, 120+230*v
            tx, ty = {"J2":(262,319), "J8":(58,315), "J9":(191,350)}[ref]
            self.line(x, y, tx, ty, DARK[ref], 1.15)
            self.tag(tx, ty, ref, DARK[ref])
        self.tag(160, 169, "LED", "#735300", 8)
        self.tag(72, 167, "H1", "#924700")
        self.tag(61, 241, "H2", MUTE)
        self.text(297, 113, "04   /   Load H2 one wire at a time", 12, True)
        for i, (ref, title, lines) in enumerate([
            ("J2", "Rocker first", ["Push both wires through the right opening",
                                    "into the far chamber against the outer wall."]),
            ("J9", "Printer power", ["Seat both wires in the same holder, in the",
                                     "chamber nearest the centre."]),
            ("J8", "Printer data", ["Press the five wires sideways into the left",
                                   "round holder. Keep the centre clear."])]):
            y = 137 + 54*i
            self.tag(309, y, ref, DARK[ref])
            self.text(330, y+4, title, 11, True)
            for j, line in enumerate(lines):
                self.text(297, y+19+13*j, line, 10.5, limit=268)
        self.line(297, 287, 565, 287)
        self.text(297, 305, "Check one wire on the short sample first", 11, True)
        self.text(297, 322, f"Jaw opening {self.d['mouth']:g} mm   /   Assumed wire diameter {self.d['diameter']:g} mm", 10, True, BLUE)
        self.text(297, 338, "Measure over the insulation. Stop if the jaws turn", 10.5)
        self.text(297, 352, "white or the insulation catches. Never force a wire.", 10.5)
        self.joints([
            ("H", "Close the stem", [
                "Seat the LED strip in H1, lenses towards the",
                "shell and flat back towards H2. Keep plugs past",
                "the ends. Align tongue and groove, then press",
                "the seam shut. Check both sides sit flush."]),
            ("F", "Attach the foot", [
                "Match the F arrows on the plate spigot F1 and",
                "stem foot F2. Keep the strip and wires clear.",
                "Press the foot onto the spigot until it clicks."]),
            ("G", "Attach the head", [
                "Fit the rocker. Feed leads and strip through G2.",
                "Align the key on G1 with the slot in sleeve G2.",
                "Press together along the tilt. Guide the strip",
                "through the hairpin and around the head."]),
            ("A", "Connect and close", [
                "Connect J2 to the rocker. With the printer out,",
                "connect J8 data and J9 power. Slide it in",
                "back first. Secure both brackets. Clear the",
                "wires. Clip A1 to A2, top edge first."])])
        self.c.save()


def main():
    import tempfile
    key = figure_key()
    stamp = CACHE / "source"
    views = ["board", "caps", "stem"] + [
        f"{j}-{state}" for j in "ABCDEFGH" for state in ("apart", "home")]
    complete = (CACHE / "figures.json").is_file() and all(
        (CACHE / (view + ".png")).is_file() for view in views)
    if not complete or not stamp.exists() or stamp.read_text() != key:
        stamp.unlink(missing_ok=True)
        from guide_figures import generate
        generate(CACHE)
        stamp.write_text(key)
    data = json.loads((CACHE / "figures.json").read_text())
    if data["keys"] != ["J6", "J5", "J4", "J3"] or data["plugs"] != {
        **{f"J{i}": ["XH", 2] for i in (2, 3, 4, 5, 6, 9)}, "J7": ["XH", 3], "J8": ["PH", 5]
    }:
        raise ValueError("Wiring changed. Review captions and mapping before publishing.")
    with tempfile.TemporaryDirectory(dir=PDF.parent) as tmp:
        path = Path(tmp) / PDF.name
        guide = Guide(path, data)
        guide.base()
        guide.stem()
        path.replace(PDF)
    check()


if __name__ == "__main__":
    main()
