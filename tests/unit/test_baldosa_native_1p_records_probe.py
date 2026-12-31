#!/usr/bin/env python3
"""Pure contract tests for one real Win32 source-event product probe.

These synthetic log strings ONLY test admission, never constitute an event.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import baldosa_native_1p_records_probe as probe


class NativeOnePlayerRecordsProbeTests(unittest.TestCase):
    def test_source_route_reuses_existing_guest_stock_entry(self):
        from baldosa_windows_native_pause_route import (
            native_modern_race_entry_script,
        )
        parent = native_modern_race_entry_script(1)
        script = probe.source_finish_script()
        self.assertTrue(script.startswith(parent.removesuffix("dump go\nquit\n")))
        self.assertIn("until16 0053 == 8610", script)
        self.assertIn("until 0E1F != 00", script)
        self.assertNotIn("until 009F == 99 12000", script)
        self.assertEqual(script.count("press right 1200"), 1)
        self.assertTrue(script.endswith("dump after-source-drive\nquit\n"))

    def test_real_result_requires_one_committed_guest_provenance(self):
        complete = (
            "UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c\n"
            "UR_BALDOSA_NATIVE_RUN CAPTURED=1 mode=race-1p "
            "profile=native-ci-rider course=course:01 "
            "input_frames=1300 inputs=2 path=one.urrun\n"
            "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p "
            "race_host=500 result_host=2000 finish_ticks60=740 "
            "input_frames=1500 input_runs=2 published=1\n"
        )
        probe.source_result_published(complete)
        for broken in (
            complete.replace("published=1", "published=0"),
            complete.replace("finish_ticks60=740", "finish_ticks60=0"),
            complete.replace("course=course:01", "course=course:02"),
            complete.replace("race_host=500", "race_host=2500"),
            complete + complete,
            complete + "UR_BALDOSA_NATIVE_RUN SAVE_PENDING=1\n",
            complete.replace("UR_BALDOSA_NATIVE_RUN CAPTURED=1", "MISSING"),
        ):
            with self.subTest(broken=broken[-140:]):
                with self.assertRaises(ValueError):
                    probe.source_result_published(broken)

    def test_replay_raster_requires_border_ink_and_matching_receipt(self):
        for width in (256, 342):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as temp:
                work = Path(temp)
                path = work / f"modern-native-replay-complete-{width}x224.pam"
                header = (f"P7\nWIDTH {width}\nHEIGHT 224\nDEPTH 4\nMAXVAL 255\n"
                          "TUPLTYPE RGB_ALPHA\nENDHDR\n").encode("ascii")
                pixels = bytearray(width * 224 * 4)
                left = (width - 192) // 2
                def paint(x, y):
                    offset = (y * width + x) * 4
                    pixels[offset:offset + 4] = bytes.fromhex("f8f800ff")
                for y in (193, 213):
                    for x in range(left, left + 192):
                        paint(x, y)
                def save():
                    path.write_bytes(header + pixels)
                    fnv = 1469598103934665603
                    for byte in pixels:
                        fnv = ((fnv ^ byte) * 1099511628211) & 0xffffffffffffffff
                    return ("UR_BALDOSA_MODERN_TITLE native_capture=1 stage=replay-complete "
                            f"guest_frame=123 raster={width}x224 rgba_fnv1a64={fnv:016x} "
                            f"path={path}\n")
                with self.assertRaises(ValueError):
                    probe.replay_result_raster(work, save())
                for y in range(199, 204):
                    for x in range(left + 13, left + 50):
                        paint(x, y)
                receipt = save()
                self.assertEqual(probe.replay_result_raster(work, receipt)["source_width"], width)
                with self.assertRaises(ValueError):
                    probe.replay_result_raster(work, receipt + receipt)
                with self.assertRaises(ValueError):
                    probe.replay_result_raster(work, "")

    def test_shortened_replay_preserves_prefix_and_recomputes_checksum(self):
        # Fixed URRUN codec vectors, independent of the helper's checksum loop.
        header = (b"URRUN 1\ngame uniracers-usa\nrom_sha256 " + b"0" * 64 +
                  b"\nbuild_compat native-v1\ncourse course:01\nmode race-1p\n"
                  b"elapsed_ticks60 200\n")
        source = (header + b"frame_count 200\nterminal_digest -\ninput 0 80 10 0\n"
                  b"input 100 50 20 0\ninput 160 40 40 0\nEND\n"
                  b"checksum 97567b978b7ac126\n")
        expected = (header + b"frame_count 120\nterminal_digest -\ninput 0 80 10 0\n"
                    b"input 100 20 20 0\nEND\nchecksum dcc8a54d4d502ecd\n")
        self.assertEqual(probe.shortened_replay_record(source), expected)
        for frames in (0, 200, 201):
            with self.assertRaises(ValueError):
                probe.shortened_replay_record(source, frames)
        with self.assertRaises(ValueError):
            probe.shortened_replay_record(source.replace(b"100 50", b"100 51"))

    def test_fresh_game_records_must_be_read_only_and_exact(self):
        complete = (
            "UR_BALDOSA_NATIVE_PROFILE APPLIED profile=native-ci-rider "
            "root=saves/profile-native-ci-rider\n"
            "UR_BALDOSA_MODERN_ROOT records_opened=1 "
            "profile=selected validated=1 unavailable=0\n"
        )
        probe.native_records_reopened(complete)
        for broken in (
            complete.replace("validated=1", "validated=0"),
            complete.replace("unavailable=0", "unavailable=1"),
            complete + complete,
            complete + "UR_BALDOSA_NATIVE_RUN CAPTURED=1\n",
        ):
            with self.subTest(broken=broken):
                with self.assertRaises(ValueError):
                    probe.native_records_reopened(broken)


if __name__ == "__main__":
    unittest.main()
