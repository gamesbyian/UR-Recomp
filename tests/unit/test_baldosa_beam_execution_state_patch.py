import ast
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baldosa_beam_execution_state_patch as repair

class BeamExecutionStatePatch(unittest.TestCase):
    def make_fixture(self, root, crlf=False):
        paths = [root / "snesrecomp/runner/src/beam_frame_driver.c",
                 root / "snesrecomp/runner/src/beam_frame_driver.h",
                 root / "src/game_rtl.c"]
        texts = ["#include <stdint.h>\nstatic uint32_t s_resume_pc;\nstatic bool s_wai_halted;\n" + "  ppu_rasterRenderBegin(g_ppu);\n  dma_initHdma(g_snes->dma);\n" + repair.OLD + "\n    dma_doHdma(g_snes->dma);\n",
                 "#define SNESRECOMP_BEAM_FRAME_DRIVER_H\nvoid snes_beam_frame_driver_reset(void);\n",
                 "    .session_reset = &GameSessionReset,\n"]
        for p, s in zip(paths, texts):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(s.replace("\n", "\r\n").encode() if crlf else s.encode())
        tree = ast.parse(Path(repair.__file__).read_text())
        pins = next(ast.literal_eval(n.value) for n in ast.walk(tree)
                    if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pins" for t in n.targets))
        return paths, pins

    def test_hooks_and_windows_line_endings(self):
        for crlf in (False, True):
            with self.subTest(crlf=crlf), tempfile.TemporaryDirectory() as tmp:
                paths, pins = self.make_fixture(Path(tmp), crlf)
                with patch.object(repair, "git_blob", side_effect=pins):
                    repair.patch(Path(tmp))
                c, h, g = [p.read_text() for p in paths]
                self.assertIn(repair.NEW, c)
                self.assertNotIn(repair.OLD, c)
                self.assertLess(c.index("ppu_rasterApplyLine(g_ppu, 261);"), c.index("dma_initHdma(g_snes->dma);"))
                self.assertLess(c.index("dma_startDma(g_snes->dma, vblank_hdmaen, true);"), c.index("dma_initHdma(g_snes->dma);"))
                self.assertIn("s_resume_pc = pc;", c)
                self.assertIn("s_wai_halted = b[4] != 0;", c)
                self.assertIn("if (!pc && b[4]) return 0;", c)
                self.assertIn("if (b[0] != 1u || b[4] > 1u) return 0;", c)
                for name in ("bound", "save", "load"):
                    self.assertIn("snes_beam_frame_driver_exec_" + name, h)
                    self.assertIn(".exec_state_" + name + " = &snes_beam_frame_driver_exec_" + name, g)
                self.assertIn(".hardware_reset = &snes_beam_frame_driver_reset", g)

    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths, pins = self.make_fixture(Path(tmp))
            before = [p.read_bytes() for p in paths]
            with self.assertRaises(ValueError):
                repair.patch(Path(tmp))
            self.assertEqual(before, [p.read_bytes() for p in paths])
            paths[2].write_text("missing session reset")
            before = [p.read_bytes() for p in paths]
            with patch.object(repair, "git_blob", side_effect=pins):
                with self.assertRaises(ValueError):
                    repair.patch(Path(tmp))
            self.assertEqual(before, [p.read_bytes() for p in paths])

if __name__ == "__main__":
    unittest.main()
