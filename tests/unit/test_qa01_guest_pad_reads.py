import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_guest_pad_reads as q
import instrument_qa01_guest_pad_reads as p
from controller_input import ControllerRun

class PadReadsTest(unittest.TestCase):
    def test_source_release_and_shift(self):
        runs=[ControllerRun(10,2,1),ControllerRun(13,1,0x800)]
        self.assertEqual(q.byte(q.expected(runs,10),0x4219),0x80)
        self.assertEqual(q.byte(q.expected(runs,12),0x4219),0)
        self.assertEqual(q.byte(q.expected(runs,13),0x4218),0x10)
        self.assertNotEqual(q.byte(q.expected(runs,11),0x4219),q.byte(q.expected(runs,12),0x4219))
    def test_clock_and_zero_read(self):
        log="URPADHOST f=10 mask=000\nURPADREAD f=11 v=225 h=10 addr=4218 value=00 phase=00 menu=00"
        self.assertEqual(q.parse(log,True)[0]["frame"],10)
        self.assertEqual(q.parse(log,True)[0]["value"],0)
        with self.assertRaises(ValueError): q.parse(log+"\nURPADOVERFLOW",True)
        with self.assertRaises(ValueError): q.parse(log.splitlines()[1],True)
    def test_patch_fail_closed(self):
        for func,marker in ((p.original,p.ORIGINAL),(p.native,p.NATIVE),(p.frontend,p.FRONTEND)):
            patched=func(marker)
            with self.assertRaises(ValueError): func(patched)
            with self.assertRaises(ValueError): func(marker+marker)
if __name__=="__main__": unittest.main()
