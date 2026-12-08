import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_switcher_upload_start_patch as p

class UploadStartTests(unittest.TestCase):
    def test_original_observes_single_dispatch(self):
        result=p.original(p.ORIG)
        self.assertEqual(result.count(p.ORIG),1)
        self.assertLess(result.index("ur_upload_pc"),result.index(p.ORIG))
        self.assertNotIn("S9xGetByte",result)
        for bad in ("",p.ORIG*2,result):
            with self.assertRaises(ValueError): p.original(bad)
    def test_native_preserves_actual_return_and_sync(self):
        source=p.READ+"\n"+p.SYNC
        result=p.native(source)
        self.assertEqual(result.count("apu_runToGuestCycle("),1)
        self.assertEqual(result.count("s_apu_read_observers[i](reg, &value)"),1)
        self.assertLess(result.index("s_apu_read_observers[i](reg, &value)"),result.index("URSWUPLOADREAD"))
        self.assertEqual(result.count("return value;"),1)
        self.assertNotIn("apu_writePortNow",result)
        for bad in ("",p.READ*2+p.SYNC,p.READ+p.SYNC*2,result):
            with self.assertRaises(ValueError): p.native(bad)

    def test_sparse_origin_capture_keeps_block_transitions(self):
        result=p.original(p.ORIG)
        self.assertIn("ur_upload_frame >= 839u && ur_upload_frame <= 1058u",result)
        self.assertIn("last_dp[slot] != dp",result)
        self.assertNotIn("last_x[slot] !=",result)
        native=p.native(p.READ+"\n"+p.SYNC)
        self.assertIn("snes_frame_counter >= 839 && snes_frame_counter <= 1058",native)
        self.assertIn("last_state != state || raw != value",native)
        self.assertIn("last_state != state || !synced",native)
        self.assertNotIn("last_x != g_cpu.X",native)

    def test_early_trace_observes_all_banks_and_actual_mutation(self):
        source=p.original(p.ORIG)
        self.assertIn("ur_early_f >= 871u && ur_early_f <= 1003u",source)
        self.assertIn("after != ur_early_before",source)
        self.assertLess(source.index("ur_early_before ="),source.index(p.ORIG))
        self.assertLess(source.index(p.ORIG),source.index("URSWEARLY seq="))
        self.assertIn("Registers.PB << 16",source)
        self.assertIn("ur_early_last != ur_early_f",source)
        self.assertNotIn("S9xGetByte",source)
