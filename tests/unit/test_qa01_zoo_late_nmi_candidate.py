import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tools"))
from qa01_zoo_late_nmi_candidate import first_stable_result, zoo_window

class ZooLateNmiTests(unittest.TestCase):
    def test_observer_window_only(self):
        self.assertEqual(zoo_window("frame >= 5695u && frame <= 5790u"), "frame >= 6150u && frame <= 6189u")
        with self.assertRaises(ValueError):
            zoo_window("frame >= 5695")
    def test_raw_result_requires_four_frames_and_inactive_guest(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            for f in range(5156,5174):
                w = bytearray(0x20000)
                if f == 5157 or f >= 5163:
                    w[0x9f] = 0xbc
                w[0x313] = int(f == 5157)
                (p/f"zoo-phase-{f:05d}.wram.bin").write_bytes(w)
            self.assertEqual(first_stable_result(p),5163)
            (p/"zoo-phase-05173.wram.bin").write_bytes(b"bad")
            with self.assertRaises(ValueError):
                first_stable_result(p)

if __name__ == "__main__":
    unittest.main()
