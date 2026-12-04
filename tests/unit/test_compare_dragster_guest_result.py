"""ROM-free adversarial tests for actual original/native Dragster checkpoint comparison."""
import copy
import tempfile
import unittest
from pathlib import Path

from tools.compare_dragster_guest_result import (
    OFFSETS, TAGS, WRAM_BYTES, compare_progression, read_dump
)


class DragsterGuestPairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.orig = Path(self.tmp.name) / "original"
        self.native = Path(self.tmp.name) / "native"
        self.orig.mkdir()
        self.native.mkdir()
        self.menus = (0x99, 0xF6, 0x16, 0x00)
        for target in (self.orig, self.native):
            for tag, menu in zip(TAGS, self.menus):
                data = bytearray(WRAM_BYTES)
                data[OFFSETS["menu"]] = menu
                data[OFFSETS["track"]] = 0
                data[OFFSETS["race"]] = 0
                data[OFFSETS["selection"]] = 0
                (target / f"{tag}.wram.bin").write_bytes(data)

    def set_byte(self, directory, tag, offset, value):
        path = directory / f"{tag}.wram.bin"
        data = bytearray(path.read_bytes())
        data[offset] = value
        path.write_bytes(data)

    def test_valid_original_native_progression(self):
        result = compare_progression(self.orig, self.native)
        self.assertTrue(result["pass"])
        self.assertTrue(result["result_seen_on_both"])
        self.assertTrue(result["both_left_results"])
        self.assertTrue(result["selected_guest_states_match"])
        self.assertEqual(len(result["stages"]), 4)
        self.assertEqual(result["usa_course_credit"], 0)
        self.assertEqual(result["release_gate_credit"], 0)

    def test_guest_state_differences_fail_even_when_full_dump_exists(self):
        for name, offset in OFFSETS.items():
            with self.subTest(field=name):
                self.set_byte(self.native, TAGS[2], offset, 0x55)
                result = compare_progression(self.orig, self.native)
                self.assertFalse(result["pass"])
                self.assertFalse(result["selected_guest_states_match"])
                self.set_byte(self.native, TAGS[2], offset, self.menus[2] if name == "menu" else 0)

    def test_results_marker_missing_or_not_exited_fails(self):
        self.set_byte(self.native, TAGS[0], OFFSETS["menu"], 0x00)
        self.assertFalse(compare_progression(self.orig, self.native)["result_seen_on_both"])
        self.set_byte(self.native, TAGS[0], OFFSETS["menu"], 0x99)
        for target in (self.orig, self.native):
            self.set_byte(target, TAGS[1], OFFSETS["menu"], 0x99)
        result = compare_progression(self.orig, self.native)
        self.assertFalse(result["pass"])
        self.assertFalse(result["both_left_results"])

    def test_truncated_or_missing_or_linked_dump_fails_closed(self):
        path = self.native / f"{TAGS[1]}.wram.bin"
        path.write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "byte count"):
            compare_progression(self.orig, self.native)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            compare_progression(self.orig, self.native)
        path.symlink_to(self.orig / f"{TAGS[1]}.wram.bin")
        with self.assertRaisesRegex(ValueError, "linked"):
            compare_progression(self.orig, self.native)

    def test_reject_same_original_and_native_directory(self):
        with self.assertRaisesRegex(ValueError, "separate"):
            compare_progression(self.orig, self.orig)

    def test_real_runner_passes_comparator_flags_in_one_shell_command(self):
        runner = (Path(__file__).resolve().parents[2] /
                  "tests/native/run_dragster_paired_progression.sh").read_text()
        call = ('python3 "$GITHUB_WORKSPACE/tools/compare_dragster_guest_result.py" '
                '--original "$OUT/dumps" --native "$OUT/native" '
                '--out "$OUT/paired-progression.json"')
        self.assertIn(call, runner)

    def test_nonselected_difference_is_visible_but_not_claimed_as_parity(self):
        self.set_byte(self.native, TAGS[2], 0x1000, 0x55)
        result = compare_progression(self.orig, self.native)
        self.assertTrue(result["pass"])
        self.assertEqual(result["stages"][2]["different_wram_bytes"], 1)
        self.assertNotEqual(result["stages"][2]["original_sha256"], result["stages"][2]["native_sha256"])
        self.assertIn("Four source-bound", result["scope"])


if __name__ == "__main__":
    unittest.main()
