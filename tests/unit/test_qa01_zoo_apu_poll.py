import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_zoo_apu_poll as p

class PollTests(unittest.TestCase):
    def test_source_scope(self):
        b = "  L_8097_M0X0:\n    uint16 _v2 = cpu_read16_paced(cpu, cpu->DB, (uint16)(0x2140));\n  L_809C_M0X0:\n"
        x=p.native(b+b)
        self.assertEqual(x.count("URZOOPOLL_NATIVE"),2)
        self.assertEqual(x.count("cpu_read16_paced"),2)
        self.assertIn("(unsigned)_v2",x)
        with self.assertRaises(ValueError): p.native(b)
        with self.assertRaises(ValueError): p.native(x)
        self.assertIn("URZOOPOLL_ORIG",p.original(p.MARKER))
        with self.assertRaises(ValueError): p.original("")
    def test_complete_and_negative(self):
        a="URZOOPOLL_ORIG seq=1 f=6055 v=190 h=100 a=BBAA next=8097\nURZOOPOLL_ORIG seq=2 f=6056 v=100 h=200 a=BBAA next=809C\n"
        b="URZOOPOLL_NATIVE f=6055 master=100 a=BBAA value=0000\nURZOOPOLL_NATIVE f=6056 master=200000 a=BBAA value=BBAA\n"
        r=p.verify_logs(a,b)
        self.assertEqual(r["native_master_span"],199900)
        self.assertEqual(r["credit"],0)
        for x,y in [(a,b.replace("value=BBAA","value=0000")), (a.replace("seq=2","seq=3"),b),(a,b+"URZOOPOLL_TRUNCATED"),(a,b.replace("master=200000","master=50"))]:
            with self.assertRaises(ValueError): p.verify_logs(x,y)
if __name__=="__main__": unittest.main()
