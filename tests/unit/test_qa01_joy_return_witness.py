import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_joy_return_witness as w

class Tests(unittest.TestCase):
    def test_original_only_joy_returns(self):
        s=w.ORIG_ANCHOR+"\n"+w.ORIG_MANUAL+"\n"+w.ORIG_AUTO+"\ncase 0x4218: // JOY1L\n"+w.ORIG_AUTO+"\n\t\t\tdefault:\n}"
        out=w.patch_original(s)
        self.assertEqual(out.count("S9xReadJOYSERn(Address)"),1)
        self.assertEqual(out.count(w.ORIG_AUTO),1)
        with self.assertRaises(ValueError): w.patch_original(out)
    def test_native_no_extra_reads(self):
        s=w.NATIVE_ANCHOR+"\n"+w.NATIVE_MANUAL+"\n"+w.NATIVE_AUTO+"\n}"
        out=w.patch_native(s)
        self.assertEqual(out.count("joypad_read_port("),1)
        self.assertEqual(out.count("joypad_auto_read_reg_addr("),1)
        with self.assertRaises(ValueError): w.patch_native(s.replace(w.NATIVE_AUTO,""))
    def test_compare_and_reject_invalid(self):
        row="QA01JOY seq=1 f=1017 reg=4218 value=01 v=225 h=100"
        self.assertTrue(w.report(row,row)["identical_same_label_register_sequence"])
        self.assertFalse(w.report(row,row.replace("value=01","value=02"))["identical_same_label_register_sequence"])
        for invalid in ("",row+"\nQA01JOY_TRUNCATED",row.replace("seq=1","seq=2"),row.replace("reg=4218","reg=4200")):
            with self.assertRaises(ValueError): w.parse(invalid)
    def test_master_phase(self):
        o="QA01JOY seq=1 f=1020 reg=4218 value=01 v=225 h=100\nQA01JOY seq=2 f=1020 reg=4219 value=02 v=225 h=106"
        n="QA01JOY seq=1 f=1021 reg=4218 value=01 v=225 h=98 master=1000 beam=998 pb=80\nQA01JOY seq=2 f=1021 reg=4219 value=02 v=225 h=98 master=1006 beam=998 pb=80"
        phase=w.report(o,n)["phase"]
        self.assertTrue(phase["clock_fields_complete"])
        self.assertTrue(phase["ordered_frame_group_payloads_equal"])
        self.assertEqual(phase["within_reference_scanline_interval_pairs"],{"(6, 6)":1})
        self.assertEqual(phase["frame_label_offsets"],{"1":1})
        self.assertFalse(w.report(o,n.replace("value=02","value=03"))["phase"]["ordered_frame_group_payloads_equal"])
        self.assertFalse(w.report(o,o)["phase"]["clock_fields_complete"])
        self.assertFalse(phase["same_instruction_phase_proven"])
if __name__=="__main__": unittest.main()
