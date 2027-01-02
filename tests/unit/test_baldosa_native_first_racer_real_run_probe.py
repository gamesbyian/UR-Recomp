#!/usr/bin/env python3
"""Admission tests for three-process first-user -> real 1P -> Records chain.

The logs here are synthetic and NEVER confer original/native gameplay credit.
The actual Windows executable and source-run artifact are mandatory in CI.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import baldosa_native_first_racer_real_run_probe as chain
from baldosa_native_1p_records_probe import (
    native_records_reopened,
    source_finish_script,
    source_result_published,
)


def genuine_log(profile: str = "mike") -> str:
    return (
        "UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c\n"
        "UR_BALDOSA_NATIVE_RUN CAPTURED=1 mode=race-1p "
        f"profile={profile} course=course:01 "
        "input_frames=2253 inputs=5 path=run.urrun\n"
        "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p "
        "race_host=1910 result_host=4163 finish_ticks60=1679 "
        "input_frames=2253 input_runs=5 published=1\n"
    )


def records_log(profile: str = "mike") -> str:
    return (
        f"UR_BALDOSA_NATIVE_PROFILE APPLIED profile={profile} "
        f"root=saves/profile-{profile}\n"
        "UR_BALDOSA_MODERN_ROOT records_opened=1 "
        "profile=selected validated=1 unavailable=0\n"
    )


class FirstRacerPlayedRecordAcceptance(unittest.TestCase):
    def test_reuses_real_source_drive_and_profile_bound_admission(self):
        self.assertIn("until16 0053 == 8610", source_finish_script())
        self.assertIn("until 0E1F != 00", source_finish_script())
        self.assertIn("press right 1200", source_finish_script())
        source_result_published(genuine_log(), profile="mike")
        source_result_published(genuine_log("native-ci-rider"))
        for broken in (
            genuine_log("native-ci-rider"),
            genuine_log().replace("published=1", "published=0"),
            genuine_log().replace("result_host=4163", "result_host=1200"),
            genuine_log().replace("finish_ticks60=1679", "finish_ticks60=0"),
            genuine_log().replace("course=course:01", "course=course:02"),
            genuine_log().replace("CAPTURED=1", "CAPTURED=0"),
            genuine_log() + genuine_log(),
            genuine_log() + "UR_BALDOSA_NATIVE_RUN SAVE_PENDING=1\n",
        ):
            with self.subTest(broken=broken[-120:]):
                with self.assertRaises(ValueError):
                    source_result_published(broken, profile="mike")

    def test_source_movie_word_segments_preserve_exact_neutral_gaps(self):
        self.assertEqual(chain.exact_movie_words([
            {"start": 2, "duration": 3, "mask": "0x080"},
            {"start": 5, "duration": 1, "mask": "0x081"},
        ], 8), "holdword 000 2\nholdword 080 3\nholdword 081 1\nholdword 000 2\n")
        for invalid in (
            [{"start": 0, "duration": 9, "mask": "0x080"}],
            [{"start": 0, "duration": 2, "mask": "0x1000"}],
            [{"start": 0, "duration": 2, "mask": "0x080"},
             {"start": 1, "duration": 2, "mask": "0x081"}],
        ):
            with self.assertRaises(ValueError):
                chain.exact_movie_words(invalid, 8)

    def test_tour_qualification_requires_win_live_save_and_cold_typed_row(self):
        seed = dict(flags=[0] * 5, medal=0, continuation="", generation=1)
        played = dict(profile="mike", rider=0, medal=0, flags=[1, 0, 0, 0, 0],
                      raw_typed_match=True, continuation="0:0:0:10000",
                      p1_cs=1505, cpu_cs=2000, generation=2,
                      live_tour_saves=[
                          "UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=5000"])
        cold = dict(played, live_tour_saves=[])
        chain.verify_earned_tour(seed, played, cold)
        for bad in (dict(played, p1_cs=2000),
                    dict(played, live_tour_saves=[]),
                    dict(played, continuation=""),
                    dict(played, raw_typed_match=False)):
            with self.assertRaises(ValueError):
                chain.verify_earned_tour(seed, bad, cold)
        with self.assertRaises(ValueError):
            chain.verify_earned_tour(seed, played, dict(cold, continuation=""))

    def test_tour_restart_requires_live_commit_before_settlement(self):
        before = dict(profile="mike", rider=0, medal=0, flags=[1, 0, 0, 0, 0],
                      continuation="0:0:0:10000", generation=2, raw_typed_match=True,
                      medal_table_sha256="medals", other_flags_sha256="other")
        after = dict(before, flags=[0] * 5, continuation="", generation=3)
        opened = "UR_BALDOSA_NATIVE_TOUR play_actions_opened=1\n"
        request = "UR_BALDOSA_NATIVE_TOUR route_requested=restart rider=0 row=0\n"
        live = "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=mike status=committed\n"
        settled = "UR_BALDOSA_NATIVE_TOUR route_settled=restart menu=f6 rider=0 row=0\n"
        quit_line = "script f=4800 quit\n"
        valid = opened + request + live + settled + quit_line
        chain.verify_tour_action(valid, "restart", before, after)
        for bad in (opened + request + settled + quit_line + live,
                    opened + request + settled + live + quit_line,
                    valid.replace("menu=f6", "menu=6d"),
                    valid.replace("rider=0 row=0", "rider=1 row=0")):
            with self.assertRaises(ValueError):
                chain.verify_tour_action(bad, "restart", before, after)
        with self.assertRaises(ValueError):
            chain.verify_tour_action(valid, "restart", before, before)
        for corrupted in (dict(after, medal_table_sha256="changed"),
                          dict(after, other_flags_sha256="changed")):
            with self.assertRaises(ValueError):
                chain.verify_tour_action(valid, "restart", before, corrupted)

    def test_declined_tour_keeps_exact_durable_baseline(self):
        before = dict(profile="mike", rider=0, medal=0, flags=[1, 0, 0, 0, 0],
                      continuation="0:0:0:10000", generation=2, raw_typed_match=True,
                      medal_table_sha256="medals", other_flags_sha256="other",
                      raw_sha256="raw", typed_sha256="typed")
        prefix = ("UR_BALDOSA_NATIVE_TOUR play_actions_opened=1\n"
                  "UR_BALDOSA_TOUR_WITNESS mode=45 edge=5 panel=0\n"
                  "script f=4800 quit\n")
        preserved = ("UR_BALDOSA_NATIVE_TOUR frontend_baseline_preserved=1 "
                     "discarded_background_delta=1 raw_write_skipped=1\n")
        chain.verify_tour_action(prefix + preserved, "decline", before, dict(before))
        for bad in (dict(before, raw_sha256="changed"),
                    dict(before, typed_sha256="changed"),
                    dict(before, generation=3), dict(before, rider=7)):
            with self.assertRaises(ValueError):
                chain.verify_tour_action(prefix + preserved, "decline", before, bad)
        with self.assertRaises(ValueError):
            chain.verify_tour_action(prefix, "decline", before, before)

    def test_interrupted_confirmed_restart_keeps_exact_earned_state(self):
        before = dict(profile="mike", rider=0, medal=0, flags=[1, 0, 0, 0, 0],
                      continuation="0:0:0:10000", generation=3, raw_typed_match=True,
                      medal_table_sha256="medals", other_flags_sha256="other",
                      raw_sha256="raw", typed_sha256="typed")
        prefix = "UR_BALDOSA_NATIVE_TOUR "
        request = prefix + "route_requested=restart rider=0 row=0\n"
        reject = prefix + "route_rejected=cancelled snapshot_retained=1\n"
        valid = (prefix + "play_actions_opened=1\n" + request + reject +
                 "UR_BALDOSA_TOUR_WITNESS mode=47 edge=5 panel=0\n"
                 "script f=4800 quit\n" + prefix + "shutdown_snapshot_restored=1\n" +
                 prefix + "frontend_baseline_preserved=1 raw_write_skipped=1\n")
        chain.verify_tour_action(valid, "interrupt_restart", before, dict(before))
        for bad in (valid.replace("requested=restart", "requested=resume"),
                    valid.replace("mode=47 edge=5", "mode=46 edge=3"),
                    valid.replace(reject, ""),
                    valid.replace(request + reject, reject + request),
                    valid.replace(reject, reject + prefix + "route_settled=restart menu=f6 rider=0 row=0\n"),
                    valid.replace(reject, reject + "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=mike status=committed\n")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    chain.verify_tour_action(bad, "interrupt_restart", before, before)
        for after in (dict(before, flags=[0] * 5, continuation=""),
                      dict(before, typed_sha256="changed"),
                      dict(before, raw_sha256="changed"), dict(before, generation=4)):
            with self.assertRaises(ValueError):
                chain.verify_tour_action(valid, "interrupt_restart", before, after)

    def test_profile_switch_preserves_owner_progress_and_inactive_bytes(self):
        before = dict(profile="mike", rider=0, medal=0, flags=[1, 0, 0, 0, 0],
                      continuation="0:0:0:10000", generation=3, raw_typed_match=True,
                      medal_table_sha256="medals", other_flags_sha256="other",
                      raw_sha256="raw", typed_sha256="typed")
        chain.verify_profile_switch_isolation(before, dict(before), inactive=True)
        changed = dict(before, generation=4, raw_sha256="new", typed_sha256="new")
        chain.verify_profile_switch_isolation(before, changed, inactive=False)
        for bad in (changed, dict(before, raw_sha256="new"),
                    dict(before, typed_sha256="new"), dict(before, generation=4)):
            with self.assertRaises(ValueError):
                chain.verify_profile_switch_isolation(before, bad, inactive=True)
        for bad in (dict(before, profile="andrew"), dict(before, rider=1),
                    dict(before, flags=[0]*5), dict(before, continuation=""),
                    dict(before, raw_typed_match=False), dict(before, generation=2),
                    dict(before, medal_table_sha256="new"),
                    dict(before, other_flags_sha256="new")):
            for inactive in (True, False):
                with self.assertRaises(ValueError):
                    chain.verify_profile_switch_isolation(before, bad, inactive=inactive)

    def test_zoo_rank_snapshot_checks_checksum_and_other_courses(self):
        raw = bytearray(8192)
        before = chain.circuit_rank_snapshot(raw)
        self.assertTrue(before["checksum_valid"])
        raw[0x424:0x426] = (2510).to_bytes(2, "little")
        self.assertFalse(chain.circuit_rank_snapshot(raw)["checksum_valid"])
        raw[0x54e:0x550] = (2510).to_bytes(2, "little")
        after = chain.circuit_rank_snapshot(raw)
        self.assertTrue(after["checksum_valid"])
        self.assertEqual(after["zoo_ranks"][0], [2510, 0])
        self.assertEqual(before["unrelated_rank_sha256"], after["unrelated_rank_sha256"])
        raw[0x422] = 1
        self.assertNotEqual(after["unrelated_rank_sha256"],
                            chain.circuit_rank_snapshot(raw)["unrelated_rank_sha256"])

    def test_zoo_requires_both_real_live_publications_and_cold_continuation(self):
        before = dict(profile="mike", rider=0, medal=0, flags=[1,0,0,0,0],
                      continuation="0:0:0:10000", generation=3, raw_typed_match=True,
                      medal_table_sha256="m", other_flags_sha256="f")
        played = dict(before, flags=[1,1,0,0,0], continuation="0:0:0:11000", generation=5)
        cold = dict(played, live_tour_saves=[], live_circuit_saves=[])
        r0 = dict(zoo_ranks=[[60000,0],[60000,0],[60000,0]], checksum_valid=True,
                  unrelated_rank_sha256="other")
        r1 = dict(r0, zoo_ranks=[[2510,0],[60000,0],[60000,0]])
        log = ("UR_BALDOSA_NATIVE_TOUR play_actions_opened=1\n"
               "UR_BALDOSA_NATIVE_TOUR route_requested=resume rider=0 row=0\n"
               "UR_BALDOSA_NATIVE_TOUR route_settled=resume menu=f6 rider=0 row=0\n"
               "UR_BALDOSA_LIVE_CIRCUIT_SAVE status=committed host_frame=7000\n"
               "UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=7100\n"
               "script f=7200 quit\n")
        chain.verify_second_event(log,before,played,cold,r0,r1,r1)
        for bad in (log.replace("LIVE_CIRCUIT_SAVE", "NOT_CIRCUIT_SAVE"),
                    log.replace("LIVE_TOUR_SAVE", "NOT_TOUR_SAVE"),
                    log.replace("route_settled=resume", "route_settled=restart")):
            with self.assertRaises(ValueError):
                chain.verify_second_event(bad,before,played,cold,r0,r1,r1)
        with self.assertRaises(ValueError):
            chain.verify_second_event(log,before,played,dict(cold, flags=[1,0,0,0,0]),r0,r1,r1)
        with self.assertRaises(ValueError):
            chain.verify_second_event(log,before,played,cold,r0,r1,r0)

    def test_bowl_rank_snapshot_checks_checksum_and_other_courses(self):
        raw = bytearray(8192)
        before = chain.bowl_rank_snapshot(raw)
        self.assertTrue(before["checksum_valid"])
        raw[0x426:0x428] = (764).to_bytes(2, "little")
        self.assertFalse(chain.bowl_rank_snapshot(raw)["checksum_valid"])
        raw[0x54e:0x550] = (764).to_bytes(2, "little")
        after = chain.bowl_rank_snapshot(raw)
        self.assertTrue(after["checksum_valid"])
        self.assertEqual(after["bowl_ranks"][0], [764, 0])
        self.assertEqual(before["unrelated_rank_sha256"], after["unrelated_rank_sha256"])
        raw[0x424] = 1
        self.assertNotEqual(after["unrelated_rank_sha256"],
                            chain.bowl_rank_snapshot(raw)["unrelated_rank_sha256"])

    def test_bowl_requires_real_live_publication_and_cold_continuation(self):
        before = dict(profile="mike", rider=0, medal=0, flags=[1,1,0,0,0],
                      continuation="0:0:0:11000", generation=3, raw_typed_match=True,
                      medal_table_sha256="m", other_flags_sha256="f")
        played = dict(before, flags=[1,1,1,0,0], continuation="0:0:0:11100", generation=5)
        cold = dict(played, live_tour_saves=[], live_circuit_saves=[])
        r0 = dict(bowl_ranks=[[0,0],[0,0],[0,0]], checksum_valid=True,
                  unrelated_rank_sha256="other")
        r1 = dict(r0, bowl_ranks=[[764,0],[0,0],[0,0]])
        log = ("UR_BALDOSA_NATIVE_TOUR play_actions_opened=1\n"
               "UR_BALDOSA_NATIVE_TOUR route_requested=resume rider=0 row=0\n"
               "UR_BALDOSA_NATIVE_TOUR route_settled=resume menu=f6 rider=0 row=0\n"
               "UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=7100\n"
               "script f=7200 quit\n")
        chain.verify_third_event(log,before,played,cold,r0,r1,r1)
        for bad in (log.replace("script f=7200 quit", "UR_BALDOSA_LIVE_CIRCUIT_SAVE status=committed host_frame=7150\nscript f=7200 quit"),
                    log.replace("LIVE_TOUR_SAVE", "NOT_TOUR_SAVE"),
                    log.replace("route_settled=resume", "route_settled=restart")):
            with self.assertRaises(ValueError):
                chain.verify_third_event(bad,before,played,cold,r0,r1,r1)
        with self.assertRaises(ValueError):
            chain.verify_third_event(log,before,played,dict(cold, flags=[1,1,0,0,0]),r0,r1,r1)
        with self.assertRaises(ValueError):
            chain.verify_third_event(log,before,played,cold,r0,r1,r0)

    def test_switcher_requires_live_owned_result_and_fourth_flag(self):
        before = dict(profile="mike", rider=0, medal=0, flags=[1,1,1,0,0],
                      continuation="0:0:0:11100", generation=8, raw_typed_match=True,
                      medal_table_sha256="m", other_flags_sha256="f")
        played = dict(before, flags=[1,1,1,1,0], continuation="0:0:0:11110",
                      generation=10, p1_cs=6881, cpu_cs=7400)
        cold = dict(played, live_tour_saves=[], live_circuit_saves=[])
        rank = dict(switcher_ranks=[[60000,0],[60000,0],[60000,0]],
                    checksum_valid=True, unrelated_rank_sha256="other")
        log = ("UR_BALDOSA_NATIVE_TOUR play_actions_opened=1\n"
               "UR_BALDOSA_NATIVE_TOUR route_requested=resume rider=0 row=0\n"
               "UR_BALDOSA_NATIVE_TOUR route_settled=resume menu=f6 rider=0 row=0\n"
               "UR_BALDOSA_NATIVE_RUN CAPTURED=1 mode=race-1p profile=mike course=course:04 record=x\n"
               "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p race_host=1200 result_host=5900 finish_ticks60=4128 input_frames=4700 input_runs=20 published=1\n"
               "UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=6000\n"
               "script f=6200 quit\n")
        chain.verify_fourth_event(log, before, played, cold, rank, rank, rank)
        for bad in (log.replace("course:04", "course:01"),
                    log.replace("published=1", "published=0"),
                    log.replace("LIVE_TOUR_SAVE", "NOT_TOUR_SAVE"),
                    log.replace("route_settled=resume", "route_settled=restart")):
            with self.assertRaises(ValueError):
                chain.verify_fourth_event(bad, before, played, cold, rank, rank, rank)
        for bad in (dict(played, p1_cs=7500),
                    dict(played, continuation="0:0:0:11100")):
            with self.assertRaises(ValueError):
                chain.verify_fourth_event(log, before, bad, cold, rank, rank, rank)
        with self.assertRaises(ValueError):
            chain.verify_fourth_event(log, before, played, cold, rank, rank,
                                      dict(rank, unrelated_rank_sha256="changed"))

    def test_switcher_records_must_preserve_prior_sidecars_and_reopen_new_run(self):
        before = {"one.urrun": "a", "one.urrun.urghost": "b"}
        played = dict(before, **{"two.urrun": "c"})
        chain.verify_switcher_records(before, played, played)
        for bad in (dict(played, **{"one.urrun.urghost": "changed"}), before,
                    dict(played, **{"three.urrun": "d"})):
            with self.assertRaises(ValueError):
                chain.verify_switcher_records(before, bad, bad)
        with self.assertRaises(ValueError):
            chain.verify_switcher_records(before, played, before)

    def test_monster_motion_diagnostic_is_bounded_and_scalar_only(self):
        script = chain.monster_attempt_script()
        self.assertIn("until 009F == BC 1200\n", script)
        words = [line.split()[1:] for line in script.splitlines()
                 if line.startswith("holdword ")]
        # Repeat the first complete circuit at an estimated flying-lap phase.
        circuit = ([["080", "60"]] * 4 +
                         [["040", "60"]] * 2 + [["080", "60"]] * 2 +
                         [["080", "20"], ["040", "40"], ["040", "60"],
                          ["040", "20"], ["080", "40"], ["080", "60"]] +
                         [["080", "40"], ["040", "20"]] +
                         [["040", "60"]] * 6 +
                         [["040", "20"], ["080", "40"],
                          ["080", "40"], ["040", "20"]] +
                         [["040", "60"]] * 3 +
                         [["040", "30"], ["080", "30"]] +
                         [["080", "60"]] * 3)
        lap2_circuit = circuit[:22] + [["040", "60"], ["040", "40"]] + circuit[22:]
        self.assertEqual(words, [["080", "180"]] + circuit +
                         [["080", "70"]] + lap2_circuit +
                         [["080", "70"]] + circuit +
                         [["080", "300"]] * 2 + [["080", "200"], ["080", "40"]])
        self.assertIn("dump monster-lap2-lower-07\nholdword 040 60\n"
                      "dump monster-lap2-west-extension-01\nholdword 040 40\n"
                      "dump monster-lap2-west-extension-02\nholdword 040 20\n", script)
        self.assertEqual(sum(int(frames) for _, frames in words), 6300)
        self.assertIn("dump monster-drive-04\nholdword 040 60\n"
                      "dump monster-drive-05\nholdword 040 60\n"
                      "dump monster-drive-06\nholdword 080 60\n", script)
        self.assertIn("dump monster-drive-08\nholdword 080 20\n"
                      "holdword 040 40\ndump monster-drive-09\n"
                      "holdword 040 60\ndump monster-drive-10\n"
                      "holdword 040 20\nholdword 080 40\n"
                      "dump monster-drive-11\n", script)
        self.assertIn("dump monster-drive-12\nholdword 080 40\n"
                      "holdword 040 20\ndump monster-lower-01\n", script)
        self.assertIn("dump monster-lower-07\nholdword 040 20\n"
                      "holdword 080 40\ndump monster-lower-08\n"
                      "holdword 080 40\nholdword 040 20\n"
                      "dump monster-lower-09\n", script)
        self.assertIn("dump monster-lower-12\nholdword 040 30\n"
                      "holdword 080 30\ndump monster-lower-13\n", script)
        labels = [line.split()[1] for line in script.splitlines()
                  if line.startswith("dump ")]
        self.assertEqual(len(labels), len(set(labels)))
        for lap in (2, 3):
            self.assertIn(f"monster-lap{lap}-start", labels)
            self.assertIn(f"monster-lap{lap}-lower-16", labels)
        self.assertTrue(script.endswith("quit\n"))
        with tempfile.TemporaryDirectory() as tmp:
            dumps = Path(tmp)
            raw = bytearray(0x20000)
            raw[0x00CE] = 4
            raw[0x0313] = 1
            raw[0x0411:0x0413] = (1234).to_bytes(2, "little")
            raw[0x0EF1:0x0EF3] = (3).to_bytes(2, "little")
            raw[0x04B7:0x04B9] = (-123).to_bytes(2, "little", signed=True)
            (dumps / "monster-active.wram.bin").write_bytes(raw)
            (dumps / "unrelated.wram.bin").write_bytes(b"not a sample")
            report = chain.monster_motion_summary(dumps)
            self.assertFalse(report["raw_dumps_retained"])
            self.assertEqual(set(report["samples"]), {"monster-active"})
            row = report["samples"]["monster-active"]
            self.assertEqual(row["track_id"], 4)
            self.assertEqual(row["p1_world_xy"], [1234, 0])
            self.assertEqual(row["p1_laps_remaining"], 3)
            self.assertEqual(row["p1_velocity_xy"], [-123, 0])

    def test_monster_geometry_is_bounded_authenticated_and_aggregate_only(self):
        raw = bytearray(0x20000)
        # Synthetic 8192 x 8192 world, every coarse sector selects record 0.
        raw[0x1000d:0x1000f] = bytes((32, 32))
        raw[0x1800f:0x1802f] = bytes((2, 0)) * 16
        raw[0xc001] = 7
        identity = dict(stream_index=5, full_payload_verified=True, fine_record_count=1)
        result = chain.monster_local_contact_summary(bytes(raw), [0, 0], identity)
        self.assertEqual(result, dict(cell_count=9, selector_present_count=9,
                                     center_behavior_code=7,
                                     selector_present_west=0, selector_present_east=6,
                                     selector_present_north=0, selector_present_south=6))
        self.assertEqual(chain.monster_local_contact_summary(
            bytes(raw), [7776, 880], identity)["cell_count"], 25)
        for invalid in (dict(identity, stream_index=4),
                        dict(identity, full_payload_verified=False)):
            with self.assertRaises(ValueError):
                chain.monster_local_contact_summary(bytes(raw), [0, 0], invalid)
        with self.assertRaises(ValueError):
            chain.monster_local_contact_summary(bytes(raw), [8192, 0], identity)

    def test_monster_requires_real_result_bronze_and_cold_retirement(self):
        before = dict(profile="mike", rider=0, medal=0, flags=[1,1,1,1,0],
                      continuation="0:0:0:11110", generation=10, raw_typed_match=True,
                      other_medals_sha256="m", other_flags_sha256="f",
                      other_ranks_sha256="r", rank_checksum_valid=True,
                      medal_checksum_valid=True,
                      monster_ranks=[[60000,0],[60000,0],[60000,0]])
        played = dict(before, medal=1, flags=[0]*5, continuation="", generation=12,
                      monster_ranks=[[2500,0],[60000,0],[60000,0]])
        cold = dict(played, live_tour_saves=[], live_circuit_saves=[],
                    live_tour_completions=[])
        log = ("UR_BALDOSA_NATIVE_TOUR play_actions_opened=1\n"
               "UR_BALDOSA_NATIVE_TOUR route_requested=resume rider=0 row=0\n"
               "UR_BALDOSA_NATIVE_TOUR route_settled=resume menu=f6 rider=0 row=0\n"
               "script f=1200 dump monster-active\n"
               "UR_BALDOSA_LIVE_TOUR_COMPLETION status=committed rider=0 tour=0 host_frame=7100\n"
               "script f=7200 dump monster-result\n"
               "UR_BALDOSA_LIVE_CIRCUIT_SAVE status=committed\n"
               "script f=7900 dump monster-post-result\n"
               "script f=7901 quit\n")
        chain.verify_monster_completion(log, before, played, cold)
        for bad in (log.replace("monster-active", "wrong-track"),
                    log.replace("LIVE_CIRCUIT_SAVE", "NOT_CIRCUIT_SAVE"),
                    log.replace("LIVE_TOUR_COMPLETION", "NOT_TOUR_COMPLETION"),
                    log.replace("status=committed rider=0", "status=refused rider=0"),
                    log.replace("committed rider=0 tour=0", "committed rider=1 tour=0"),
                    log.replace("route_settled=resume", "route_settled=restart"),
                    log + "UR_BALDOSA_LIVE_TOUR_COMPLETION status=committed rider=0 tour=0 host_frame=7902\n"):
            with self.assertRaises(ValueError):
                chain.verify_monster_completion(bad, before, played, cold)
        for bad in (dict(played, medal=0), dict(played, flags=[1]*5),
                    dict(played, continuation=before["continuation"]),
                    dict(played, other_medals_sha256="changed"),
                    dict(played, medal_checksum_valid=False),
                    dict(played, monster_ranks=before["monster_ranks"])):
            with self.assertRaises(ValueError):
                chain.verify_monster_completion(log, before, bad, cold)
        with self.assertRaises(ValueError):
            chain.verify_monster_completion(log, before, played,
                                            dict(cold, continuation=before["continuation"]))
        with self.assertRaises(ValueError):
            chain.verify_monster_completion(log, before, played,
                                            dict(cold, live_tour_completions=["unexpected"]))

    def test_records_tree_includes_sidecars_and_refuses_redirected_owners(self):
        with tempfile.TemporaryDirectory() as temp:
            user = Path(temp)
            root = user / "runs" / "mike"
            self.assertEqual(chain.records_tree(user, "andrew"), {})
            root.mkdir(parents=True)
            (root / "played.urrun").write_bytes(b"run")
            (root / "played.urghost").write_bytes(b"ghost")
            before = chain.records_tree(user, "mike")
            self.assertEqual(set(before), {"played.urrun", "played.urghost"})
            (root / "played.urghost").write_bytes(b"changed")
            self.assertNotEqual(before, chain.records_tree(user, "mike"))
            try:
                (root / "redirect").symlink_to(root / "played.urrun")
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaises(ValueError):
                    chain.records_tree(user, "mike")

    def test_earned_live_and_shutdown_publications_are_distinct(self):
        committed = "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=mike status=committed\n"
        unchanged = committed.replace("committed", "unchanged")
        live = ("UR_BALDOSA_LIVE_TOUR_SAVE status=committed "
                "rider=0 tour=0 host_frame=4316\n")
        quit_line = "script f=4508 quit\n"
        for final in (committed, unchanged):
            self.assertEqual(
                chain.earned_tour_shutdown_log(committed + live + quit_line + final),
                quit_line + final)
        for broken in (
            live + quit_line + committed,
            committed + live + quit_line,
            committed + live + quit_line + committed + committed,
            committed + live + committed + quit_line + unchanged,
            committed + quit_line + live + unchanged,
            live + committed + quit_line + unchanged,
            unchanged + live + quit_line + committed,
            committed + live.replace("rider=0", "rider=1") + quit_line + committed,
            committed + live + quit_line + unchanged.replace("mike", "other"),
            committed + live + quit_line + unchanged.replace("unchanged", "refused"),
            committed + live + quit_line + quit_line + committed,
        ):
            with self.subTest(broken=broken):
                with self.assertRaises(ValueError):
                    chain.earned_tour_shutdown_log(broken)

    def test_records_require_same_new_player_and_earned_run(self):
        native_records_reopened(records_log(), profile="mike")
        native_records_reopened(records_log("native-ci-rider"))
        for broken in (
            records_log("native-ci-rider"),
            records_log().replace("validated=1", "validated=0"),
            records_log().replace("unavailable=0", "unavailable=1"),
            records_log() + records_log(),
            records_log() + "UR_BALDOSA_NATIVE_RESULT observed=1\n",
            records_log() + "UR_BALDOSA_NATIVE_RUN CAPTURED=1\n",
        ):
            with self.subTest(broken=broken[-120:]):
                with self.assertRaises(ValueError):
                    native_records_reopened(broken, profile="mike")

    def test_real_first_racer_boot_fingerprint_accepts_exact_mike_only(self):
        from baldosa_windows_native_pause_route import (
            fnv32, verify_named_profile_boot_bytes,
        )
        raw = bytes(range(256)) * 32
        log = (
            "UR_BALDOSA_NATIVE_PROFILE APPLIED profile=mike "
            "root=saves/profile-mike\n"
            "UR_BALDOSA_NATIVE_PROFILE BOOT_SRAM profile=mike "
            f"bytes=8192 fnv={fnv32(raw)}\n"
        )
        self.assertEqual(
            verify_named_profile_boot_bytes(log, raw, profile_id="mike")["bytes"],
            8192)
        for bad in (
            log.replace(fnv32(raw), "12345678"),
            log.replace("profile=mike ", "profile=other ", 1),
            log + log,
            log.replace("bytes=8192", "bytes=8191"),
        ):
            with self.subTest(bad=bad[-100:]):
                with self.assertRaises(ValueError):
                    verify_named_profile_boot_bytes(bad, raw, profile_id="mike")
        with self.assertRaises(ValueError):
            verify_named_profile_boot_bytes(log, raw, profile_id="unsupported")

    def test_archive_admission_refuses_empty_duplicates_or_redirects(self):
        with tempfile.TemporaryDirectory() as temp:
            user = Path(temp)
            root = user / "runs" / "mike"
            root.mkdir(parents=True)
            with self.assertRaises(ValueError):
                chain.assert_exact_one_named_run(user, "mike")
            record = root / "played.urrun"
            record.write_bytes(b"native original controlled result")
            path, digest = chain.assert_exact_one_named_run(user, "mike")
            self.assertEqual(path, record)
            self.assertEqual(len(digest), 64)
            (root / "duplicate.urrun").write_bytes(b"extra")
            with self.assertRaises(ValueError):
                chain.assert_exact_one_named_run(user, "mike")
            (root / "duplicate.urrun").unlink()
            record.write_bytes(b"")
            with self.assertRaises(ValueError):
                chain.assert_exact_one_named_run(user, "mike")
            record.unlink()
            record.write_bytes(b"safe")
            if hasattr(Path, "symlink_to"):
                redirect = user / "redirection"
                try:
                    redirect.write_bytes(b"redirected run")
                    record.unlink()
                    record.symlink_to(redirect)
                except (OSError, NotImplementedError):
                    pass
                else:
                    with self.assertRaises(ValueError):
                        chain.assert_exact_one_named_run(user, "mike")

    def test_three_separate_games_are_strict_real_processes_not_repackaged_fixture(self):
        body = (ROOT / "tools/baldosa_native_first_racer_real_run_probe.py"
                ).read_text(encoding="utf-8")
        for part in (
            'output / "new_user_creates_first_racer"',
            'output / "fresh_named_player_completes_race"',
            'output / "new_game_reopens_earned_records"',
            "source_finish_script()",
            "source_result_published(race, profile=P1)",
            "native_records_reopened(fresh, profile=P1)",
            "verify_native_profile_checkpoint(fixture, user, P1, race, timeout)",
            "assert_exact_one_named_run(user, P1)",
            '"release_gate_credit": 0',
        ):
            self.assertIn(part, body)
        self.assertNotIn("RtlWriteSram(", body)
        self.assertNotIn("source_result_published(genuine_log", body)


if __name__ == "__main__":
    unittest.main()
