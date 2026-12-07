import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from qa01_switcher_score_reload import records, earned, reload_matches, frame, shifted, state

def fixture(value=60000,holder=16):
    s=bytearray(8192)
    for i in range(150):
        s[0x422+2*i:0x424+2*i]=(60000).to_bytes(2,"little")
        s[0x550+i]=16
    s[0x428:0x42a]=value.to_bytes(2,"little")
    s[0x553]=holder
    s[0x54e:0x550]=((149*60000+value)&65535).to_bytes(2,"little")
    return s

class SwitcherWitness(unittest.TestCase):
    def test_record_and_negative(self):
        base=records(fixture()); new=records(fixture(3210,0))
        self.assertTrue(earned(base,new))
        self.assertFalse(earned(base,base))
        self.assertTrue(reload_matches(new,new))
        self.assertFalse(reload_matches(new,base))
        corrupt=fixture(3210,0);corrupt[0x54e]^=1
        self.assertFalse(earned(base,records(corrupt)))
        self.assertFalse(reload_matches(new,records(corrupt)))
        with self.assertRaises(ValueError): records(b"")
        with self.assertRaises(ValueError): state(b"")
    def test_frame_and_input(self):
        line="script f=123 dump race-entered ok\n"
        self.assertEqual(frame(line,"race-entered"),123)
        ref="script f=1079 dump race-entered fb=256x224 RGB565 sram=8192 ppuw=4\n"
        self.assertEqual(frame(ref,"race-entered"),1079)
        self.assertEqual(frame(ref.replace("\n","\r\n"),"race-entered"),1079)
        for log in ("",line+line,ref+line,ref.replace("8192","0"),
                    line.replace(" ok"," failed"),line.replace("race-entered","race-entered-other")):
            with self.assertRaises(ValueError): frame(log,"race-entered")
        self.assertTrue(shifted([(10,2,128)],[(12,2,128)],2))
        self.assertFalse(shifted([(10,2,128)],[(12,2,256)],2))
