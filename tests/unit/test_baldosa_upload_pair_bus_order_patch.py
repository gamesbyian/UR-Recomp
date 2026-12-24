import re
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from baldosa_upload_pair_bus_order_patch import patch_upload_block, patch_upload_candidate

SPEED = "((g_memsel && (cpu->PB & 0x80)) ? 6 : 8)"
POINTER = "    uint8 _v21 = cpu_read8_paced(cpu, (uint8)((((((uint32)cpu_read8_paced(cpu, 0x00, (uint16)((uint16)(cpu->D + 0x0063) + 2)) << 16) | (uint32)cpu_read16_paced(cpu, 0x00, (uint16)(cpu->D + 0x0063))) + (uint32)cpu->Y)) >> 16), (uint16)(((((uint32)cpu_read8_paced(cpu, 0x00, (uint16)((uint16)(cpu->D + 0x0063) + 2)) << 16) | (uint32)cpu_read16_paced(cpu, 0x00, (uint16)(cpu->D + 0x0063))) + (uint32)cpu->Y)));\n"

def block(bank, index=21):
    text = ("  L_82EF_M1X0:\n"
            f"    cpu_trace_block(cpu, 0x{bank}82EF);\n"
            "    cpu->cycles += 24;\n"
            f"    cpu->master_cycles += 13 * {SPEED} + 12;\n"
            "    if (cpu->D & 0xFF) { cpu->cycles += 1; cpu->master_cycles += 6; }\n"
            + POINTER +
            "    uint16 _v22 = cpu_read_a16(cpu);\n"
            "    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2143), _v22);\n"
            "    uint16 _v23 = cpu_read_a16(cpu);\n"
            "    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2142), _v23);\n"
            "    if (cpu->_flag_Z == 0) { cpu->cycles += 1; cpu->master_cycles += 6; }\n")
    return re.sub(r"_v(21|22|23)\b", lambda m: "_v"+str(index+int(m[1])-21), text)

class UploadPair(unittest.TestCase):
    def test_bus_order_and_budget(self):
        for bank in ("82", "02"):
            for index in (21, 47, 93):
                out = patch_upload_block(block(bank, index), bank)
                self.assertEqual(out.count("cpu_read16_paced("), 1)
                self.assertEqual(out.count("cpu_read8_paced("), 2)
                self.assertEqual(out.count("cpu_write8_paced("), 2)
                self.assertIn(f"uint8 _v{index} = ", out)
                gap = out[out.index("0x2143"):out.index("0x2142")]
                self.assertIn(f"1 * {SPEED} + 12;", gap)
                self.assertIn(f"3 * {SPEED};", gap)
                self.assertEqual(sum(int(n) for n in re.findall(r"master_cycles \+= (\d+) \* ", out)), 13)
                self.assertEqual(out.count("cpu->cycles += 24;"), 1)
                self.assertEqual(out.count("cpu->cycles += 1; cpu->master_cycles += 6;"), 2)
                self.assertLess(out.index("uint16 ur_upload_lo"), out.index("uint8 ur_upload_hi"))
                self.assertLess(out.index("uint8 ur_upload_hi"), out.index(f"uint8 _v{index}"))
    def test_clone_census_and_no_partial_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp)
            gen = game / "src/gen"
            gen.mkdir(parents=True)
            fast = gen / "bank82_part00_v2.c"
            slow = gen / "bank02_v2.c"
            one = block("82") + "  L_82FC_M1X0:\n"
            many = "".join(block("02", i*3+21)+"  L_82FC_M1X0:\n" for i in range(11))
            fast.write_text(one)
            slow.write_text(many.replace("0x2142", "0x2141", 1))
            with self.assertRaises(ValueError):
                patch_upload_candidate(game)
            self.assertEqual(fast.read_text(), one)
            slow.write_text(many)
            patch_upload_candidate(game)
            self.assertEqual(fast.read_text().count("uint16 ur_upload_lo"), 1)
            self.assertEqual(slow.read_text().count("uint16 ur_upload_lo"), 11)
            with self.assertRaises(ValueError):
                patch_upload_candidate(game)

if __name__ == "__main__":
    unittest.main()
