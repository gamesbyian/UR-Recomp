"""Synthetic witness-contract tests; no gameplay or acceptance credit."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import qa01_zoo_stack_witness as w

class Tests(unittest.TestCase):
    def test_raw_differences_not_masked(self):
        a = bytes(131072)
        b = bytearray(a)
        for i in (0x63, 0x100, 0x1ef, 0x1f0, 0x200, 0x1ffff):
            b[i] = 1
        r = w.classify(a,b,0x1ef,0x1f1)
        self.assertEqual(r["offsets"], [0x63,0x100,0x1ef,0x1f0,0x200,0x1ffff])
        self.assertEqual(r["below_both_stack_pointers"], [0x100,0x1ef])
        self.assertEqual(r["unclassified_offsets"], [0x63,0x1f0,0x200,0x1ffff])
        self.assertFalse(r["raw_equal"])
        self.assertTrue(w.classify(a,a,0x1ef,0x1ef)["raw_equal"])

    def test_invalid_raw_or_stack(self):
        a = bytes(131072)
        for b,sa,sb in [(a[:-1],0x1ff,0x1ff),(a,True,0x1ff),(a,-1,0x1ff),(a,0x1ff,65536),(a,0x1ff,None)]:
            with self.subTest(sa=sa,sb=sb), self.assertRaises(ValueError):
                w.classify(a,b,sa,sb)

    def test_observer_marker_drift(self):
        for f in (w.native,w.reference):
            with self.assertRaises(ValueError):
                f("unrelated source")
        self.assertEqual(w.once("a b", "a", "x"), "x b")
        with self.assertRaises(ValueError):
            w.once("a a", "a", "x")

    def test_report_requires_paired_named_anchors(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            for side in ("ref","native"):
                d=root/side
                d.mkdir()
                for tag in ("race-entered","result-onset","result-stable","zoo-next-bowl-entered"):
                    (d/(tag+".wram.bin")).write_bytes(bytes(131072))
                    (d/(tag+".regs.json")).write_text(json.dumps({"guest_s":511,"guest_d":0}))
            self.assertEqual(len(w.report(root)),4)
            extra=root/"native"/"extra.wram.bin"
            extra.write_bytes(bytes(131072))
            with self.assertRaisesRegex(ValueError,"unpaired"):
                w.report(root)
            extra.unlink()
            for side in ("ref","native"):
                (root/side/"zoo-next-bowl-entered.wram.bin").unlink()
            with self.assertRaisesRegex(ValueError,"missing next-course"):
                w.report(root)

if __name__ == "__main__":
    unittest.main()
