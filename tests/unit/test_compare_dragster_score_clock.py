"""ROM-free negative controls for score/clock evidence."""
import json
import tempfile
import unittest
from pathlib import Path

from tools.compare_dragster_score_clock import CLOCK, TAGS, compare


class DragsterScoreClockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.original, self.native = (Path(self.temp.name) / n for n in ("o", "n"))
        for root in (self.original, self.native):
            root.mkdir()
            for i, tag in enumerate(TAGS):
                w = bytearray(131072)
                w[0x313] = int(i < len(TAGS)-2)
                w[0xEF1] = w[0xEF3] = 2 if i == 0 else int(i < len(TAGS)-2)
                w[0x9F] = 0x99 if tag == "race-results" else 0
                w[CLOCK[-1]] = min(i, 9)
                s = bytearray(8192)
                value = 2856 if tag == "after-result-confirm" else 60000
                for offset in (0x422, 0x54E):
                    s[offset:offset+2] = value.to_bytes(2, "little")
                s[0x550] = 0 if value == 2856 else 16
                (root / f"{tag}.wram.bin").write_bytes(w)
                (root / f"{tag}.sram.bin").write_bytes(s)
                (root / f"{tag}.info.json").write_text(json.dumps({"frame": i*100}))

    def test_matching_score_clock_and_relative_frame(self):
        result = compare(self.original, self.native)
        self.assertTrue(result["guest_clock_and_laps_match"])
        self.assertTrue(result["earned_record_and_holder_match"])
        self.assertTrue(result["strict_result_sample_frame_match"])
        self.assertEqual(result["usa_course_credit"], 0)

    def test_valid_but_wrong_score_detected(self):
        path = self.native / "after-result-confirm.sram.bin"
        s = bytearray(path.read_bytes())
        for offset in (0x422, 0x54E):
            s[offset:offset+2] = (2857).to_bytes(2, "little")
        path.write_bytes(s)
        self.assertFalse(compare(self.original, self.native)["earned_record_and_holder_match"])

    def test_clock_mutation_detected(self):
        path = self.native / "finish-probe-10.wram.bin"
        w = bytearray(path.read_bytes())
        w[CLOCK[-1]] = 9
        path.write_bytes(w)
        self.assertFalse(compare(self.original, self.native)["guest_clock_and_laps_match"])

    def test_three_frame_delay_not_accepted_as_timing_match(self):
        path = self.native / "race-results.info.json"
        value = json.loads(path.read_text())
        value["frame"] += 3
        path.write_text(json.dumps(value))
        result = compare(self.original, self.native)
        self.assertFalse(result["strict_result_sample_frame_match"])
        self.assertEqual(result["native_result_sample_delta_frames"], 3)

    def test_bad_checksum_rejected(self):
        path = self.native / "after-result-confirm.sram.bin"
        s = bytearray(path.read_bytes())
        s[0x54E] ^= 1
        path.write_bytes(s)
        with self.assertRaisesRegex(ValueError, "checksum"):
            compare(self.original, self.native)
