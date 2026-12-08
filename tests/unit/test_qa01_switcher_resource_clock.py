import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_switcher_resource_clock as m

def fixture():
    s='#include "funcs.h"\n'
    for pc,count in zip(m.PCS,m.COUNTS):
        for _ in range(count):
            s += ("    cpu_trace_block(cpu, 0x02%04X);\n"%pc+
                  "    WatchdogCheck();\n"
                  "    if (interp_bridge_lle_master_deadline_reached(cpu)) {\n"
                  "      RecompStackPopYield();\n"
                  "      return interp_bridge_lle_yield_unwind(cpu, test);\n"
                  "    }\n"
                  "    cpu->coprocessor_master_cycles = cpu->master_cycles;\n")
    return s

def logs(native):
    rows=[]
    for pc in m.PCS:
        for n in range(1,33):
            clock="master=%d"%(10000+n*10) if native else "v=1 h=%d"%(n*10)
            rows.append("URSWRES%s n=%d f=5742 %s pc=%04X a=0001 x=0002 y=0003"%("NATIVE" if native else "ORIG",n,clock,pc))
    return "\n".join(rows)

class ResourceClock(unittest.TestCase):
    def test_after_yield(self):
        s=m.generated(fixture())
        self.assertEqual(s.count("    ur_res_clock(cpu,"),sum(m.COUNTS))
        self.assertIn("    }\n    ur_res_clock(cpu,",s)
    def test_missing_site_rejected(self):
        with self.assertRaises(ValueError): m.generated(fixture().replace("0x02B293","0x02B292"))
    def test_double_patch_rejected(self):
        with self.assertRaises(ValueError): m.generated(m.generated(fixture()))
    def test_parser(self):
        self.assertEqual(len(m.parse(logs(True),True)),128)
        self.assertEqual(len(m.parse(logs(False),False)),128)
    def test_missing_prefix_rejected(self):
        s=logs(True).replace("n=2 f=5742","n=3 f=5742",1)
        with self.assertRaises(ValueError): m.parse(s,True)
    def test_no_coverage_rejected(self):
        with self.assertRaises(ValueError): m.parse("",True)

    def test_offset_windows_and_same_line(self):
        pc=m.PCS[0]
        o={(pc,i+10):(100+i*20,i,i*2,i*3,5742,1) for i in range(1,10)}
        n={(pc,i):(200+i*22,i,i*2,i*3,5742,None) for i in range(1,10)}
        self.assertEqual(m.matched_intervals(o,n,pc),[(i+10,i,20,22) for i in range(1,9)])
        o[pc,15]=(200,5,10,15,5742,2)
        self.assertTrue(all(x[0] not in (14,15) for x in m.matched_intervals(o,n,pc)))
    def test_ambiguous_windows_rejected(self):
        pc=m.PCS[0]
        o={(pc,i):(100+i*20,1,2,3,5742,1) for i in range(1,10)}
        self.assertEqual(m.unique_windows(o,pc),{})
        self.assertEqual(m.matched_intervals(o,o,pc),[])
    def test_gap_after_prefix_rejected(self):
        s=logs(True).replace("n=32 f=5742","n=34 f=5742",1)
        with self.assertRaises(ValueError): m.parse(s,True)
