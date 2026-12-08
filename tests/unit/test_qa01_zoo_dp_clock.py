import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from qa01_zoo_dp_clock import configure, validate, window

class ZooDPClockTests(unittest.TestCase):
    def test_replay_only(self):
        env={"SNESRECOMP_WLOG_STATE":"unsafe"}
        self.assertIsNone(configure(env,Path("/tmp"),case="zoom-zoo",script_name="fixed-window.script"))
        self.assertNotIn("SNESRECOMP_WLOG_STATE",env)
        self.assertEqual(configure(env,Path("/tmp"),case="zoom-zoo",script_name="complete.script").name,"dp-clock-writers.log")
        self.assertEqual(env["UR_QA_ZOO_NATIVE_WRITE_FIRST"],"6055")
    def test_window(self):
        self.assertEqual(window("f >= 5695 && f <= 5790"),"f >= 6055 && f <= 6064")
    def test_missing_or_truncated_trace(self):
        for a in ("","URSWTERM_TRUNCATED"):
            with self.assertRaises(ValueError):
                validate(a,"","")
if __name__ == "__main__":
    unittest.main()
