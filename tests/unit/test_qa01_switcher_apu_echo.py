import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_switcher_apu_echo_patch as p

class EchoObserverTests(unittest.TestCase):
    def test_pinned_dispatch_unchanged(self):
        result=p.original(p.ORIG_ANCHOR)
        self.assertEqual(result.count(p.ORIG_ANCHOR),1)
        self.assertIn("ur_rf058_pc == 0x8301",result)
        self.assertNotIn("S9xGetByte",result)
        for bad in ("",p.ORIG_ANCHOR*2,result):
            with self.assertRaises(ValueError): p.original(bad)
    def test_sync_call_once_and_no_guest_changes(self):
        result=p.native(p.NATIVE_ANCHOR)
        self.assertEqual(result.count("apu_runToGuestCycle("),1)
        self.assertEqual(result.count("rtl_apu_guest_cycle()"),1)
        self.assertIn("g_snes->apu->outPorts[2]",result)
        self.assertNotIn("apu_writePortNow",result)
        for bad in ("",p.NATIVE_ANCHOR*2,result):
            with self.assertRaises(ValueError): p.native(bad)
