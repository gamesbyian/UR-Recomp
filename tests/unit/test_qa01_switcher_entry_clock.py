import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from qa01_switcher_entry_clock import script_text, frame, decode, OFFSETS

class EntryClockWitness(unittest.TestCase):
    def test_fixed_route(self):
        s=script_text("press a 2\nuntil 0313 == 01 1800\ndump race-entered\n")
        self.assertEqual(s.count("dump launch-"),len(OFFSETS))
        self.assertEqual(sum(int(l.split()[1]) for l in s.splitlines() if l.startswith("wait ")),250)
        self.assertTrue(s.endswith("quit\n"))
        with self.assertRaises(ValueError):
            script_text("press a 2\nquit\n")
    def test_receipts_and_state(self):
        tag="launch-240"
        for suffix in ("ok","fb=256x224 RGB565 sram=8192 ppuw=0"):
            line=f"script f=1079 dump {tag} {suffix}\n"
            self.assertEqual(frame(line,tag),1079)
            with self.assertRaises(ValueError):
                frame(line+line,tag)
        with self.assertRaises(ValueError): frame("script f=1079 dump launch-240 failed",tag)
        with self.assertRaises(ValueError): decode(b"")
        raw=bytearray(131072);raw[0xce]=3;raw[0x313]=1
        self.assertEqual((decode(raw)["track"],decode(raw)["race"]),(3,1))
