import sys
import unittest
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from qa01_bowl_clock_pair import TAGS, clocks, compare

def trace(frames):
    return "\n".join(f"script f={f} dump {tag}" for tag,f in zip(TAGS,frames))

class BowlClocks(unittest.TestCase):
    def test_reject_missing_duplicate_reversed(self):
        t=trace([1,2,3,4])
        for bad in (t.splitlines()[0],t+"\n"+t,trace([1,3,2,4])):
            with self.assertRaises(ValueError): clocks(bad)

    def test_mismatch_reported_not_normalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"reference.log").write_text(trace([1017,4279,4349,4357]))
            (p/"native.log").write_text(trace([1017,4278,4348,4356]))
            for side in ("ref","native"):
                (p/side).mkdir()
                for tag in TAGS:
                    (p/side/(tag+".wram.bin")).write_bytes(bytes(131072))
            r=compare(p)
            self.assertFalse(r["equal_tally_anchor"])
            self.assertFalse(r["equal_result_anchor"])
            self.assertEqual(r["native_minus_original"]["result-tally"],-1)
            self.assertEqual(r["tally_to_result"],{"original":70,"native":70})
            self.assertEqual(r["usa_acceptance_credit"],0)
            (p/"native"/"result-onset.wram.bin").write_bytes(b"wrong")
            with self.assertRaises(ValueError): compare(p)

if __name__=="__main__": unittest.main()
