"""Negative controls for the Zoo A/B input rebase and source-horizon preflight."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from qa01_zoo_pointer_ab import relative_native_input

class ZooPointerABTests(unittest.TestCase):
    def test_entry_rebase_preserves_masks(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/"a", Path(tmp)/"b"
            a.write_text("101:4:080\n110:2:100\n")
            b.write_text("103:4:080\n112:2:100\n")
            self.assertEqual(relative_native_input(a,100), relative_native_input(b,102))
            b.write_text("103:4:081\n112:2:100\n")
            self.assertNotEqual(relative_native_input(a,100), relative_native_input(b,102))
            b.write_text("104:4:080\n112:2:100\n")
            self.assertNotEqual(relative_native_input(a,100), relative_native_input(b,102))

    def test_invalid_intervals_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"input"
            for row in ("", "99:4:080", "100:0:080", "100:4:1000", "100:4:000", "100:4:080\n102:2:100", "104:1:080\n103:1:100"):
                with self.subTest(row=row):
                    p.write_text(row)
                    with self.assertRaises(ValueError):
                        relative_native_input(p,100)

    def test_zoo_experiment_uses_producer_default_horizon(self):
        script = (ROOT/"experiments/run.sh").read_text()
        self.assertNotIn("--source-horizon", script)

if __name__ == "__main__":
    unittest.main()
