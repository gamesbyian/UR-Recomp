import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_switcher_terminal_trace as t

class TerminalTrace(unittest.TestCase):
    def test_original_scope_and_dispatch(self):
        fixed=t.original(t.orig.PINNED)
        self.assertEqual(fixed.count(t.orig.PINNED),1)
        self.assertIn("ur_rf058_frame >= 5695u && ur_rf058_frame <= 5790u",fixed)
        self.assertIn("ur_rf058_addr[5]={0x009fu,0x00c6u,0x00c8u,0x00ceu,0x0313u}",fixed)
        self.assertEqual(fixed.count("ur_rf058_i<5"),2)
        for bad in ("", t.orig.PINNED*2, fixed):
            with self.assertRaises(ValueError): t.original(bad)
    def test_native_filter_and_configuration(self):
        fixed=t.native(t.writer.MARKER)
        self.assertLess(fixed.index("addr <= 0x9f"),fixed.index("g_wlog_addr_n++"))
        self.assertIn("addr <= 0x313 && (unsigned)addr + width > 0x313",fixed)
        with self.assertRaises(ValueError): t.native(fixed)
        env={"SNESRECOMP_WLOG_ADDR_HALT":"1"}
        self.assertIsNone(t.configure(env,Path("/tmp"),case="switcher",script_name="calibration.script"))
        self.assertNotIn("SNESRECOMP_WLOG_ADDR_HALT",env)
        self.assertEqual(t.configure(env,Path("/tmp"),case="switcher",script_name="complete.script"),Path("/tmp/terminal-writers.log"))
        self.assertEqual(env["SNESRECOMP_WLOG_ADDR"],"009e:0313:/tmp/terminal-writers.log")
    def test_missing_coverage_rejected(self):
        with self.assertRaises(ValueError): t.validate("","")
        with self.assertRaises(ValueError): t.validate("URSWTERM_TRUNCATED","")
