import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from baldosa_decode_symbol_cycle_patch import (PAIR, TARGETS, transform, repair_internal_budget, LEDGERS,
    HUFF_TARGETS, HUFF_CYCLE, HUFF_CHARGE, repair_huff_bb10)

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

    def test_instruction_ledger_restores_only_missing_internal_cycles(self):
        def block(label):
            total, fetch, bus, old, count = LEDGERS[label]
            return (f"  L_{label}_M0X0:\n"
                    f"    cpu->cycles += {total};\n"
                    f"    cpu->master_cycles += {fetch} * ((g_memsel && (cpu->PB & 0x80)) ? 6 : 8) + {old};\n")
        raw = "".join(f"RecompReturn {name}(CpuState *cpu) {{\n" +
                      (block("BA2A") if "BA2A" in name else block("BA2C") if "BA2C" in name else "") +
                      block("BA35") + "}\n" for name in TARGETS)
        outside = "RecompReturn Other(CpuState *cpu) {\n" + block("BA35") + "}\n"
        fixed = repair_internal_budget(raw + outside)
        self.assertTrue(fixed.endswith(outside))
        self.assertEqual(fixed[:-len(outside)].count("+ 36;"), 3)
        self.assertEqual(fixed.count("+ 30;"), 1)
        self.assertEqual(fixed.count("+ 18;"), 2)
        self.assertEqual(fixed.count("cpu->cycles +="), 6)
        with self.assertRaises(ValueError):
            repair_internal_budget(raw.replace("cpu->cycles += 26;", "cpu->cycles += 25;", 1))
        with self.assertRaises(ValueError):
            repair_internal_budget(fixed)
        with self.assertRaises(ValueError):
            repair_internal_budget(raw.replace("L_BA2C_M0X0:", "L_BA2D_M0X0:"))

    def test_failed_ledger_does_not_write_partial_pointer_repair(self):
        import tempfile
        from unittest.mock import patch
        from baldosa_decode_symbol_cycle_patch import main
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "bank01_part07_v2.c"
            original = fixture()
            target.write_text(original)
            with patch.object(sys, "argv", ["patch", str(target)]):
                with self.assertRaises(ValueError):
                    main()
            self.assertEqual(target.read_text(), original)

    def test_huff_exact_five_and_unchanged_cycle_charges(self):
        def block(fn):
            return (f"RecompReturn {fn}(CpuState *cpu) {{\n  L_BB10_M0X0:\n"
                    + HUFF_CYCLE + "\n" + HUFF_CHARGE + "\n"
                    + "    if (cpu->D & 0xFF) { cpu->cycles += 1; cpu->master_cycles += 6; }  /* D.l != 0 */\n"
                    + "    uint16 _v1 = cpu_read16_paced(cpu, " + PAIR + ");\n"
                    + "    if (cpu->_flag_Z == 0) { cpu->cycles += 1; cpu->master_cycles += 6; goto L_BB60_M0X0; }\n}\n")
        raw = "".join(block(fn) for fn in HUFF_TARGETS)
        outside = block("Unrelated")
        result = repair_huff_bb10(raw + outside)
        self.assertTrue(result.endswith(outside))
        fixed = result[:-len(outside)]
        self.assertEqual(fixed.count("cpu_read8_paced("), 5)
        self.assertEqual(fixed.count("cpu_read16_paced("), 10)
        self.assertNotIn(PAIR, fixed)
        for line in (HUFF_CYCLE, HUFF_CHARGE, "D.l != 0", "goto L_BB60_M0X0"):
            self.assertEqual(fixed.count(line), 5)
        for bad in (raw.replace(HUFF_CYCLE, "    cpu->cycles += 10;", 1),
                    raw.replace(HUFF_CHARGE, "    cpu->master_cycles += 24;", 1),
                    raw.replace("D.l != 0", "changed", 1),
                    raw.replace(PAIR, "changed", 1), fixed,
                    raw.replace("L_BB10_M0X0:", "L_BB11_M0X0:", 1)):
            with self.assertRaises(ValueError):
                repair_huff_bb10(bad)

if __name__ == "__main__":
    unittest.main()
