"""Guide source key regressions, with no CAD or PDF dependencies."""
import ast
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from guide_fingerprint import figure_key, source_of

ROOT = Path(__file__).resolve().parent


class FigureKeyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for path in [*ROOT.glob("cad_*.py"), *(ROOT / name for name in (
                "guide_figures.py", "howto.py", "model.py", "params.py", "guide_fingerprint.py",
                "pcb_reva.json", "requirements.txt"))]:
            shutil.copyfile(path, self.root / path.name)

    def edit(self, filename, old, new):
        path = self.root / filename
        source = path.read_text()
        self.assertIn(old, source)
        path.write_text(source.replace(old, new, 1))

    def test_validation_and_shared_helpers(self):
        before = figure_key(self.root)
        self.edit("cad_common.py", "def clearances_screened(a, shapes, need, cache, slack=0.25, cap=3.0):",
                  "def clearances_screened(a, shapes, need, cache, slack=0.24, cap=3.0):")
        self.edit("cad_checks.py", "    tri_cache = {}", "    tri_cache = dict()")
        self.assertEqual(before, figure_key(self.root))
        self.edit("cad_common.py", "return 0.0 if buried(a, b) else d", "return d")
        self.assertNotEqual(before, figure_key(self.root))

    def test_model_facade_reference_reaches_validation_helper(self):
        path = self.root / "guide_figures.py"
        path.write_text(path.read_text() + "\n\ndef extra():\n    return m.lead_checks(None, None, None, None)\n")
        before = figure_key(self.root)
        self.edit("cad_checks.py", "    tri_cache = {}", "    tri_cache = dict()")
        self.assertNotEqual(before, figure_key(self.root))

    def test_dependencies_and_imports(self):
        for filename in ("cad_base.py", "params.py", "pcb_reva.json", "requirements.txt", "guide_figures.py", "howto.py"):
            with self.subTest(filename=filename):
                path = self.root / filename
                old = path.read_bytes()
                before = figure_key(self.root)
                path.write_bytes(old + b"\n")
                self.assertNotEqual(before, figure_key(self.root))
                path.write_bytes(old)
        before = figure_key(self.root)
        self.edit("cad_common.py", "import time", "import time as clock")
        self.assertNotEqual(before, figure_key(self.root))

    def test_dynamic_access_is_conservative(self):
        path = self.root / "guide_figures.py"
        path.write_text(path.read_text() + "\n\ndef extra():\n    return getattr(m, 'lead_checks')\n")
        before = figure_key(self.root)
        self.edit("cad_checks.py", "    tri_cache = {}", "    tri_cache = dict()")
        self.assertNotEqual(before, figure_key(self.root))

    def test_pr65_actual_validation_hunks(self):
        # Full clone: compare the actual landed patch. Shallow CI may not have
        # these historical Git objects, but the above tests run either way.
        def history(commit, name):
            try:
                return subprocess.check_output(["git", "show", f"{commit}:enclosure/{name}"],
                                               cwd=ROOT, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.CalledProcessError):
                self.skipTest("PR #65 Git revisions unavailable")

        def function(source, name):
            return source_of(next(n for n in ast.parse(source).body
                                  if isinstance(n, ast.FunctionDef) and n.name == name), source).encode()

        checks = self.root / "cad_checks.py"
        common = self.root / "cad_common.py"
        old_common = history("0f06dc1", common.name)
        new_common = history("e187a2b", common.name)
        checks.write_bytes(history("0f06dc1", checks.name))
        common.write_bytes(old_common)
        before = figure_key(self.root)
        checks.write_bytes(history("e187a2b", checks.name))
        common.write_bytes(new_common.replace(function(new_common, "clearance"), function(old_common, "clearance")))
        self.assertEqual(before, figure_key(self.root))
        # clearance is used by cad_base.band_reliefs in production geometry.
        common.write_bytes(new_common)
        self.assertNotEqual(before, figure_key(self.root))


if __name__ == "__main__":
    unittest.main()
