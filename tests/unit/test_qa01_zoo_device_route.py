import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_zoo_shipping_apu as t

class DeviceRoutePatch(unittest.TestCase):
    def test_direct_word_preserves_original_read_and_queue(self):
        source = "    hi = rtl_apu_port_observers_read(reg + 1, hi);\n    uint64_t guest_cycle = rtl_apu_guest_cycle();\n    while (!apu_schedulePortWrite(g_snes->apu, port, val, guest_cycle))"
        result=t.direct_word(source)
        self.assertEqual(result.count("rtl_apu_port_observers_read(reg + 1, hi)"),1)
        self.assertEqual(result.count("while (!apu_schedulePortWrite"),1)
        self.assertIn("URDIRECTWORD",result)
        self.assertIn("URDIRECTWRITE",result)
        self.assertLess(result.index("URDIRECTWRITE"),result.index("while (!apu_schedulePortWrite"))
        with self.assertRaises(ValueError): t.direct_word("")
        with self.assertRaises(ValueError): t.direct_word(source+source)
    def test_direct_byte_preserves_observer(self):
        source="    v = rtl_apu_port_observers_read(0x2100 + adr, v);"
        self.assertEqual(t.direct_byte(source).count(source),1)
        self.assertIn("URDIRECTBYTE",t.direct_byte(source))
        with self.assertRaises(ValueError): t.direct_byte("")
    def test_scope(self):
        e={}
        self.assertIsNone(t.configure(e,Path("."),case="bowl",script_name="complete.script"))
        self.assertNotIn("SNESRECOMP_AOTBLK",e)
        t.configure(e,Path("."),case="zoom-zoo",script_name="complete.script")
        self.assertEqual(e["SNESRECOMP_AOTBLK"],"6055-6056")

if __name__=="__main__": unittest.main()
