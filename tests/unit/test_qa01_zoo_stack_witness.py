import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from qa01_zoo_stack_witness import classify, native, reference

class StackWitness(unittest.TestCase):
    def test_no_masking(self):
        a=bytes(131072); b=bytearray(a)
        for off in (0x1df,0x1ee,0x2000): b[off]=1
        row=classify(a,b,0x1e0,0x1e1)
        self.assertEqual(row["offsets"],[0x1df,0x1ee,0x2000])
        self.assertEqual(row["below_both_stack_pointers"],[0x1df])
        self.assertEqual(row["unclassified_offsets"],[0x1ee,0x2000])
        self.assertFalse(row["raw_equal"])
    def test_boundaries_and_bad_values(self):
        a=bytes(131072)
        self.assertTrue(classify(a,a,0x1ff,0x1ff)["raw_equal"])
        for s in (-1,65536,None,True):
            with self.assertRaises(ValueError): classify(a,a,s,0x1ff)
        with self.assertRaises(ValueError): classify(a,b"",0x1ff,0x1ff)
    def test_observer_markers_fail_closed(self):
        for f in (native,reference):
            with self.assertRaises(ValueError): f("missing")
if __name__=="__main__": unittest.main()
