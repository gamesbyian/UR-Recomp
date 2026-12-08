import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_switcher_entry_trace_patch as p

class TracePatchTests(unittest.TestCase):
    def test_exact_marker(self):
        self.assertEqual(p.once("one two","two","three"),"one three")
        for bad in ("one","two two"):
            with self.assertRaises(ValueError):
                p.once(bad,"two","three")
    def test_original_dispatch_count_and_window(self):
        source=p.rf058.PINNED+"\n"+p.rf044.NMI_OLD
        result=p.original(source)
        self.assertEqual(result.count(p.rf058.PINNED),1)
        self.assertIn("ur_rf058_frame >= 1073u && ur_rf058_frame <= 1083u",result)
        self.assertIn("(unsigned)ICPU.Frame>=1073u && (unsigned)ICPU.Frame<=1083u",result)
        with self.assertRaises(ValueError):
            p.original(result)
    def test_targeted_writer_filter_before_capacity(self):
        source=p.writer.MARKER+'\n    fprintf(g_wlog_addr_fp, "f%-6d %02X:%04X=%0*X w%d %s%s%s",'
        patched=p.targeted_writer(source)
        self.assertEqual(patched.count("URSWDECOMPCLK"),1)
        self.assertIn("g_cpu.master_cycles",patched)
        with self.assertRaises(ValueError): p.targeted_writer(p.writer.MARKER)
        self.assertLess(patched.index("UR_SWITCHER_TARGET_BYTES"),
                        patched.index("g_wlog_addr_n++"))
        for target in ("0x9f","0x83","0x6f"):
            self.assertIn("addr <= "+target,patched)
            self.assertIn("addr + width > "+target,patched)
        with self.assertRaises(ValueError):
            p.targeted_writer(patched)

    def test_native_source_drift(self):
        with self.assertRaises(ValueError):
            p.beam("#include <stdint.h>\n")
