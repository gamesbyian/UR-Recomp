import sys
import unittest
import subprocess
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_switcher_late_nmi_candidate as t

class LateNmiCandidate(unittest.TestCase):
    def test_edge_truth_table_compiled(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"test.c").write_text("#include <stdbool.h>\n#include <assert.h>\n"+t.PREDICATE+
                "\nint main(void){for(int i=0;i<16;i++) assert(ur_late_nmi_edge(i&1,i&2,i&4,i&8)==(i==13));return 0;}\n")
            subprocess.run(["cc","-std=c99","-Wall","-Werror",str(p/"test.c"),"-o",str(p/"test")],check=True)
            subprocess.run([str(p/"test")],check=True)
    def test_missing_and_duplicate_source_fail(self):
        for fn in (t.regs,t.header,t.bridge,t.scheduler,t.original):
            with self.assertRaises(ValueError): fn("")
        with self.assertRaises(ValueError): t.header("  bool rdnmiPending;\n"*2)
    def test_pending_is_separate(self):
        out=t.header("  bool rdnmiPending;\n")
        self.assertIn("bool rdnmiPending;",out)
        self.assertIn("bool lateNmiPending;",out)
        self.assertEqual(out.count("lateNmiPending"),1)
