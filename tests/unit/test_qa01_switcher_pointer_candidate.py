import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from qa01_switcher_pointer_candidate import PAIR, TARGETS, transform

def fixture():
    return "".join("RecompReturn "+name+"(CpuState *cpu) {\n" +
        "".join("    uint16 _v%d = cpu_read16_paced(cpu, %s);\n" % (i, PAIR)
                for i in range(count))+"}\n" for name,count in TARGETS.items())

class PointerCandidate(unittest.TestCase):
    def test_eliminates_only_duplicate_paced_accesses(self):
        raw = fixture()
        outside = "RecompReturn Other(CpuState *cpu) {\n    uint16 _v1 = cpu_read16_paced(cpu, "+PAIR+");\n}\n"
        out = transform(raw+outside)
        self.assertTrue(out.endswith(outside))
        fixed = out[:-len(outside)]
        self.assertEqual(fixed.count("cpu_read8_paced("),7)
        self.assertEqual(fixed.count("cpu_read16_paced("),14)
        self.assertEqual(fixed.count("+= (uint32)cpu->Y"),7)
        self.assertNotIn(PAIR,fixed)
    def test_drift_rejected(self):
        raw = fixture()
        with self.assertRaises(ValueError): transform(raw.replace(PAIR,"changed",1))
        with self.assertRaises(ValueError): transform(transform(raw))
