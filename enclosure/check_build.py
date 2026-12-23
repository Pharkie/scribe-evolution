"""Fast regression checks for the modular enclosure build. Run with enclosure/py."""
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import build123d as cad
import cad_base
import cad_cache
import cad_checks
import cad_common
import cad_exports
import cad_groups
import cad_pcb
import cad_rocker
import model as m
import plynth_plates


class BuildTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.enterContext(patch.object(cad_common, "SHAPES", self.root / "shapes"))

    def test_channel_cover_change(self):
        # The corbels follow the band. Their feet determine the lid pockets,
        # so the lid's pin clearance must be checked again as well.
        # Cap pocket checks also report the ring length. The stem section is independent.
        def keys():
            return {f.__name__: m.cache_key(f)[0] for f in
                    (m.base_shell, m.check_ring, m.board_pin_checks, m.cap_pocket_checks,
                     m.led_stem_section)}

        before = keys()
        with patch.object(m.P, "LED_F_COVER", m.P.LED_F_COVER + .15):
            after = keys()
        self.assertEqual({name for name in before if before[name] != after[name]},
                         {"base_shell", "check_ring", "board_pin_checks", "cap_pocket_checks"})

    def test_head_change(self):
        def keys():
            return {f.__name__: m.cache_key(f)[0] for f in m.check_groups()}

        before = keys()
        with patch.object(m.P, "HEAD_BED_CHAMFER", m.P.HEAD_BED_CHAMFER + 1):
            after = keys()
        changed = {k for k in before if before[k] != after[k]}
        self.assertIn("head_checks", changed)
        self.assertIn("check_arrows", changed)
        self.assertIn("stem_overlap_checks", changed)
        self.assertNotIn("board_pin_checks", changed)
        self.assertNotIn("check_ring", changed)

    def test_helper_does_not_hash_unrelated_file_edits(self):
        # Mirror the on-disk parameter edit that a separate CLI run sees.
        cad_cache._index()  # snapshot the real definitions before pointing at the fixture
        original = (cad_cache.ROOT / "params.py").read_text()
        (self.root / "pcb_reva.json").write_text("{}")
        (self.root / "slicecheck.py").write_text("import params\nx = params.THIN_ON_PURPOSE\n")
        with patch.object(cad_cache, "ROOT", self.root):
            (self.root / "params.py").write_text(original)
            before = m.cache_key(m.board_pin_checks)
            (self.root / "params.py").write_text(original + "\nHEAD_BED_CHAMFER = 35.1\n")
            self.assertEqual(before, m.cache_key(m.board_pin_checks))
            with patch.object(m.P, "THIN_ON_PURPOSE", None):
                self.assertNotEqual(before, m.cache_key(m.board_pin_checks))

    def test_external_board(self):
        step = self.root / "look.step"
        with patch.object(cad_pcb, "PCB_LOOK_STEP", step):
            step.write_bytes(b"one")
            look, base = m.cache_key(m.pcb_look_geometry), m.cache_key(m.base_shell)
            step.write_bytes(b"two")
            self.assertNotEqual(look, m.cache_key(m.pcb_look_geometry))
            self.assertEqual(base, m.cache_key(m.base_shell))

    def test_only_passes_are_reused(self):
        calls = []

        def stack_checks():
            calls.append(1)
            return ([] if len(calls) == 1 else ["fail"]), ["note"]

        for reuse, failures in ((False, []), (True, []), (False, ["fail"]), (True, ["fail"])):
            self.assertEqual(cad_cache.checked(stack_checks, reuse), (failures, ["note"]))
        self.assertEqual(len(calls), 3)

    def test_fresh_copies_and_disk_hit(self):
        calls = []

        def plate(with_arrows=True):
            calls.append(with_arrows)
            obj = cad.Box(2, 3, 4)
            obj.label = "original"
            return [obj, {"A": (cad.Pos(4, 5, 6), cad.Vector(7, 8, 9))}]

        build = cad_cache.fresh_shape(plate)
        build()[0].label = "mutated"
        self.assertEqual(build(with_arrows=True)[0].label, "original")
        obj, markers = cad_cache.fresh_shape(plate)()
        self.assertAlmostEqual(obj.volume, 24)
        self.assertEqual(tuple(markers["A"][0].position), (4, 5, 6))
        self.assertEqual(tuple(markers["A"][1]), (7, 8, 9))
        build(False)
        self.assertEqual(calls, [True, False])

    def test_board_export(self):
        self.assertEqual(cad_groups.board_export_checks()[0], [])
        with patch.object(m.P, "PCB_FLAT", m.P.PCB_FLAT + .06):
            self.assertIn("flat", cad_groups.board_export_checks()[0][0])
        part = next(p for p in m.PCB["parts"] if p["under"] < 0)
        with patch.dict(part, under=-m.P.PCB_UNDER_MAX - .01, pin_box=[-80, -80, 80, 80]):
            self.assertEqual(len(cad_groups.board_export_checks()[0]), 2)
        with patch.dict(m.P.PCB_PIN_FIELDS, clear=True):
            self.assertTrue(cad_groups.board_export_checks()[0])

    def test_port_profiles(self):
        openings = cad_base.port_openings()
        for name, ref in (("USB-C", "J1"), ("barrel jack", "J12")):
            x0, _, z0, x1, _, z1 = cad_pcb.pcb_box(ref)
            x, width, lo, hi, run, radius = openings[name]
            self.assertAlmostEqual(x, (x0 + x1) / 2)
            self.assertAlmostEqual(lo + hi, z0 + z1)
            layer = (hi - m.P.LID_FLOOR) / m.P.PORT_LAYER
            self.assertAlmostEqual(layer, round(layer))
            self.assertGreater(width - 2 * run, 0)
            cut = cad_base.port_cut(*openings[name])
            for z in (lo, hi):
                edges = [e for e in cut.edges().filter_by(cad.Axis.X)
                         if abs(e.center().Z - z) < 1e-5]
                self.assertEqual(len(edges), 2)
                for e in edges:
                    self.assertAlmostEqual(e.length, width - 2 * run)

    def test_usb_opening_preserves_led_channel_clearance(self):
        x0, _, _, x1, _, _ = cad_pcb.pcb_box("J1")
        required = (x0 + x1 + m.P.LED_USB_KEEP_OUT) / 2 + m.P.LED_PORT_MARGIN
        self.assertGreaterEqual(cad_base.port_gap_x()[1], required)
        with patch.object(m.P, "USB_CUT", (14.8, *m.P.USB_CUT[1:])):
            self.assertAlmostEqual(cad_base.port_gap_x()[1], (x0 + x1 + 14.8) / 2 + m.P.LED_PORT_MARGIN)

    def test_jack_plug_clearance(self):
        # A rear wall section with the real production opening, near J12's face.
        # Exercise the independent plug check without constructing the base.
        x0, y, z0, x1, _, z1 = cad_pcb.pcb_box("J12")
        slab = cad.Pos((x0 + x1) / 2, y - 2, (z0 + z1) / 2) * cad.Box(30, 2, 30)
        wall = slab - cad_base.port_cut(*cad_base.port_openings()["barrel jack"])
        self.assertEqual(cad_groups.jack_plug_checks(wall)[0], [])
        with patch.object(m.P, "JACK_PLUG", (16.0, 18.0)):
            fails, _ = cad_groups.jack_plug_checks(wall)
            self.assertEqual(len(fails), 1)
            self.assertIn("DC plug overmould", fails[0])

    def test_antenna_distance_ignores_height(self):
        x0, y0, x1, y1 = cad_checks.antenna_box()
        for z in (-10, 0, 10):
            fill = cad.Pos(x1 + 15, (y0 + y1) / 2, z) * cad.Box(1, 1, 1)
            self.assertAlmostEqual(cad_checks.antenna_plan_gap(fill), 14.5)

    def test_missing_hook(self):
        # Remove just one of four hooks from the finished lid. The remaining
        # three still produce 75% of the intended total contact.
        hooks = m.lid_hooks()
        missing = hooks.solids()[0]
        fails = []
        cad_checks.fastener_contacts(fails, "lid hook", hooks, hooks - missing,
                                     hooks, 4, (0, 1000), cad.Pos(0, 0, 0), 0)
        self.assertEqual(len(fails), 1)
        self.assertIn("missing", fails[0])

    def test_bore_obstruction(self):
        from cad_wiring import bore_wire_centres
        x, y = bore_wire_centres()[0][0]
        fault = cad.Pos(x, y, 80) * cad.Box(.2, .2, .2)
        self.assertTrue(m.bore_blocked(fault, True, lanes=True)[1])

    def test_strip_bends_checked(self):
        self.assertIsNone(cad_checks.led_bend_fail())
        with patch.object(m.P, "LED_BEND_MIN", 3.3):
            fail = cad_checks.led_bend_fail()
        self.assertIn("out of the bore 3.20 (LED_BEND_R)", fail)
        self.assertIn("up behind the printer 3.20 (LED_BEND_R)", fail)
        self.assertNotIn("hairpin", fail)
        for field, name in (("LED_HAIRPIN_R", "hairpin"), ("LED_FLOOR_BEND_R", "down onto the floor"),
                            ("HEAD_R", "round the head's corners")):
            with patch.object(m.P, field, 4.0):
                self.assertIn(name, cad_checks.led_bend_fail())

    def test_only_head(self):
        with patch.object(cad_exports, "base", side_effect=AssertionError), \
                patch.object(cad_exports, "head_local", return_value=(cad.Box(1, 2, 3), cad.Box(3, 2, 1))):
            self.assertEqual([n for n, _ in m.print_parts("head")], ["head_body", "head_lid"])

    def test_first_base_cut_list(self):
        # The cut lengths in the how-to are the model's, never typed (scb-m2g1).
        text = (Path(__file__).parent / "first-base.md").read_text()
        block = text.split("<!-- cut-list -->\n")[1].split("\n<!-- /cut-list -->")[0]
        self.assertEqual(block, cad_rocker.lead_cut_markdown())

    def test_plates_refused_without_project_settings(self):
        # scb-t2tt: plynth exits 0 with its own defaults when it misses plynth.json.
        settings = plynth_plates.SETTINGS
        (self.root / "plates").mkdir()

        def run(exists=True, project=True, extra=None):
            for old in (self.root / "plates").iterdir():
                old.unlink()
            with zipfile.ZipFile(self.root / "plates/a.3mf", "w") as z:
                z.writestr("Metadata/project_settings.config" if project else "3D/3dmodel.model", "{}")
            if extra:
                (self.root / "plates" / extra).touch()
            report = {"settings_file": str(settings if exists else self.root / "plynth.json"),
                      "settings_exist": exists, "errors": [],
                      "plates": [{"name": "a", "file": "plates/a.3mf", "parts": [1]}]}
            done = subprocess.CompletedProcess([], 0, json.dumps(report), "")
            with patch.object(plynth_plates.subprocess, "run", return_value=done):
                plynth_plates.plates(self.root)

        run()
        for why, kwargs in (("did not use", {"exists": False}), ("no printer", {"project": False}),
                            ("earlier build", {"extra": "old.3mf"})):
            with self.assertRaisesRegex(plynth_plates.PlatesError, why):
                run(**kwargs)


if __name__ == "__main__":
    unittest.main()
