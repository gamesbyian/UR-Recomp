import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_p1_latch_policy as q

class LatchPolicyTests(unittest.TestCase):
    def test_patch_exact_and_idempotence_guard(self):
        s="#include <string.h>\n"+q.MARKER
        t=q.patch(s)
        self.assertIn("mode ? latched : live",t)
        for invalid in (s+q.MARKER,t,""):
            with self.assertRaises(ValueError): q.patch(invalid)
    def test_policy_and_negative_controls(self):
        a="URLATCH f=2 reg=4218 live=40 latched=00 valid=1 selected=40\n"
        b="URLATCH f=2 reg=4219 live=80 latched=80 valid=1 selected=80\n"
        self.assertEqual(len(q.parse(a+b,False)),2)
        self.assertEqual(len(q.parse(a.replace("selected=40","selected=00")+b,True)),2)
        for bad in (a+b+"URLATCHOVERFLOW",a+b+"URLATCH invalid",a,a+b.replace("f=2","f=1")):
            with self.assertRaises(ValueError): q.parse(bad,False)
        with self.assertRaises(ValueError): q.parse(a+b,True)
