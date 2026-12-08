import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from qa01_switcher_block_patch import PCS, generated, original
from qa01_switcher_block_report import compare

def orig(seq,pc,h,a=1):
    return f"URSWBLOCKORIG seq={seq} f=873 v=100 h={h} pc={pc:04X} a={a:04X} x=0002 y=0003\n"
def nat(seq,pc,m,a=1):
    return f"URSWBLOCKNATIVE seq={seq} f=873 master={m} pc={pc:04X} a={a:04X} x=0002 y=0003 memsel=1\n"

class BlockWitness(unittest.TestCase):
    def test_matching_and_residual(self):
        o=orig(1,0xB95A,100)+orig(2,0xB960,120)
        n=nat(1,0xB95A,1000)+nat(2,0xB960,1026)
        r=compare(o,n,minimum=2)
        self.assertEqual(r["residual_histograms"]["B95A->B960 memsel=1"][6],1)
        self.assertEqual(r["usa_course_credit"],0)
    def test_reject_wrong_state_and_time(self):
        o=orig(1,0xB95A,100)+orig(2,0xB960,120)
        with self.assertRaises(ValueError):
            compare(o,nat(1,0xB95A,1000)+nat(2,0xB960,1026,a=2),minimum=2)
        with self.assertRaises(ValueError):
            compare(o,nat(1,0xB95A,1000)+nat(2,0xB960,999),minimum=2)
        with self.assertRaises(ValueError):
            compare(o,nat(1,0xB95A,1000)+nat(3,0xB960,1026),minimum=2)
    def test_patch_fails_closed(self):
        s='#include "funcs.h"\n'+"\n".join(f"cpu_trace_block(cpu, 0x01{p:04X});" for p in PCS)
        g=generated(s)
        self.assertEqual(g.count("ur_sw_block_entry(cpu,"),len(PCS))
        with self.assertRaises(ValueError):
            generated(g)
        with self.assertRaises(ValueError):
            generated('#include "funcs.h"\n')
        self.assertIn("URSWBLOCKORIG",original("            const unsigned ur_early_a = Registers.A.W, ur_early_x = Registers.X.W;"))
        with self.assertRaises(ValueError):
            original("unexpected source")
