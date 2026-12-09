import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_zoo_shipping_apu as a

class ShippingApu(unittest.TestCase):
    def test_interpreter_routes(self):
        source=a.BYTE+"\n"+a.WORD
        result=a.interp(source)
        self.assertEqual(result.count(a.BYTE),1)
        self.assertEqual(result.count(a.WORD),1)
        self.assertEqual(result.count("cpu_read8("),1)
        self.assertEqual(result.count("cpu_read16("),1)
        self.assertIn("route=interp-byte",result)
        self.assertIn("route=interp-word",result)
        for bad in (a.BYTE,source+"\n"+a.WORD,result):
            with self.assertRaises(ValueError): a.interp(bad)

    def test_regenerated_aot_routes(self):
        block="  L_8097_M0X0:\n    cpu->master_cycles += 24;\n    uint16 _v1 = cpu_read16_paced(cpu, cpu->DB, (uint16)(0x2140));\n  L_809C_M0X0:\n"
        result=a.aot(block+block)
        self.assertEqual(result.count("cpu_read16_paced("),2)
        self.assertEqual(result.count("route=aot"),2)
        self.assertEqual(result.count("cpu->master_cycles += 24;"),2)
        with self.assertRaises(ValueError): a.aot(block)
        with self.assertRaises(ValueError): a.aot(result)

    def test_capture_scope(self):
        env={"SNESRECOMP_WLOG_ADDR":"old"}
        self.assertIsNone(a.configure(env,Path("."),case="switcher",script_name="complete.script"))
        self.assertNotIn("SNESRECOMP_WLOG_ADDR",env)
        self.assertEqual(a.configure(env,Path("."),case="zoom-zoo",script_name="complete.script"),Path("shipping-dp-writers.log"))
        self.assertEqual(env["UR_QA_ZOO_NATIVE_WRITE_FIRST"],str(a.FIRST))
        with self.assertRaises(ValueError): a.validate("URSHIP_TRUNCATED","","")
        with self.assertRaises(ValueError): a.validate("","","")

if __name__=="__main__": unittest.main()
