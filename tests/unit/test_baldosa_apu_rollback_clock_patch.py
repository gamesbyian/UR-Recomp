import ast
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baldosa_apu_rollback_clock_patch as repair

class RollbackClockPatch(unittest.TestCase):
    def fixture(self):
        # Exercise the exact checked edits, with a distinct persistent path.
        tree = ast.parse(Path(repair.__file__).read_text())
        anchors = [ast.literal_eval(n.args[0]) for n in ast.walk(tree)
                   if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                   and n.func.id == "once"]
        return "\n".join(anchors) + "\nvoid RtlSaveExecutionState(void) { /* v6 bytes */ }\n"

    def test_private_tail_and_restore(self):
        raw = self.fixture()
        fixed = repair.transform(raw)
        self.assertIn("tail.clock = g_apu_frame_clock;", fixed)
        self.assertIn("g_apu_frame_clock = tail.clock;", fixed)
        self.assertIn("if (tail.magic != RTL_RB_CLOCK_MAGIC) return false;", fixed)
        self.assertIn("exec + sizeof(RtlRollbackResidue) + sizeof(RtlRollbackClockTail)", fixed)
        self.assertNotIn("getenv", fixed)
        self.assertTrue(fixed.endswith("void RtlSaveExecutionState(void) { /* v6 bytes */ }\n"))
        with self.assertRaises(ValueError):
            repair.transform(fixed)

    def test_windows_checkout_line_endings(self):
        raw = self.fixture().encode()
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "common_rtl.c"
            p.write_bytes(raw.replace(b"\n", b"\r\n"))
            with patch.object(repair, "PIN", repair.git_blob_sha(raw)):
                repair.apply(p)
            self.assertEqual(p.read_bytes(), repair.transform(raw.decode()).encode())

    def test_fail_closed_no_partial_write(self):
        raw = self.fixture().replace("rtl_rb_residue_apply(&residue);", "changed();")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "common_rtl.c"
            data = raw.encode()
            p.write_bytes(data)
            with self.assertRaises(ValueError):
                repair.apply(p)
            with patch.object(repair, "PIN", repair.git_blob_sha(data)):
                with self.assertRaises(ValueError):
                    repair.apply(p)
            self.assertEqual(p.read_bytes(), data)

if __name__ == "__main__":
    unittest.main()
