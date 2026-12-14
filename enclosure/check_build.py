"""Fast regression checks for the modular enclosure build. Run with enclosure/py."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build123d as cad
import cad_cache
import cad_common
import cad_exports
import cad_pcb
import model as m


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

    def test_only_head(self):
        with patch.object(cad_exports, "base", side_effect=AssertionError), \
                patch.object(cad_exports, "head_local", return_value=(cad.Box(1, 2, 3), cad.Box(3, 2, 1))):
            self.assertEqual([n for n, _ in m.print_parts("head")], ["head_body", "head_lid"])


if __name__ == "__main__":
    unittest.main()
