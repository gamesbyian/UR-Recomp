"""QA-01 full-result producer: synthetic contract tests, NEVER real witnesses."""
from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import probe_original_event_complete as target


def source_states(entry: int, result: int, track: int, menu: int, tally: bool = False):
    out = {}
    for f in range(entry - 1, result + 16):
        m = menu if f >= result else 0x16
        if tally and result - 60 <= f < result:
            m = 0x2F
        # Archived Bowl results observe 7E:0313 == 0x3C in the
        # 2F tally phase, not the active-race value 1.
        race_state = (0x3C if tally and result - 60 <= f < result
                      else (1 if entry <= f < result - 30 else 0))
        out[f] = {"track": track, "in_race": race_state, "menu": m}
    return out


def capture(menu=0xBC, text=None):
    if text is None:
        text = ["PLAYER", "TOTAL", "MIKE", "1:16.46"]
    return {"samples": [
                {"relative_frame": 0, "p1_x": 20, "p1_laps": 4},
                {"relative_frame": 218, "p1_x": 40, "p1_laps": 3},
                {"relative_frame": 1721, "p1_x": 80, "p1_laps": 2},
            ],
            "result": {"menu": menu, "in_race": 0x3D, "p1_laps": 0},
            "onset": {"menu": menu, "in_race": 0x3D, "p1_laps": 0},
            "result_text": {"final": text, "onset": text}}


class CompleteEventProducerTests(unittest.TestCase):
    def test_cold_record_requires_earned_rank_and_valid_checksum(self):
        def snapshot(value, holder, valid=True):
            return {
                "crawler_record_three_ranks": [
                    {"rank": 0, "value_word": value, "holder_index": holder},
                    {"rank": 1, "value_word": 60000, "holder_index": 16},
                    {"rank": 2, "value_word": 60000, "holder_index": 16}],
                "record_table_checksum_matches_at_sample": valid,
                "record_table_checksum_stored": 64622,
                "all_150_record_words_sha256": "a" * 64,
                "all_150_record_holders_sha256": "b" * 64,
            }
        earned = snapshot(2510, 0)
        baseline = snapshot(60000, 16)
        check = target.validate_zoo_cold_record
        self.assertTrue(check(earned, earned, 2510, 0))
        self.assertTrue(check(baseline, baseline, 60000, 16))
        self.assertFalse(check(earned, baseline, 2510, 0))
        self.assertFalse(check(baseline, baseline, 2510, 0))
        self.assertFalse(check(earned, snapshot(2510, 1), 2510, 0))
        self.assertFalse(check(earned, snapshot(2510, 0, False), 2510, 0))
        altered = snapshot(2510, 0)
        altered["crawler_record_three_ranks"][1]["value_word"] = 1234
        self.assertFalse(check(earned, altered, 2510, 0))
        # Equal corruption in both captures must not qualify as reload parity.
        self.assertFalse(check(altered, altered, 2510, 0))
        truncated = snapshot(2510, 0)
        truncated["crawler_record_three_ranks"].pop()
        self.assertFalse(check(truncated, truncated, 2510, 0))

    def test_cold_record_rejects_checksum_neutral_unrelated_record_corruption(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ranked.sram.bin"
            raw = bytearray(8192)
            for i in range(150):
                raw[0x0422 + 2*i:0x0424 + 2*i] = (60000).to_bytes(2, "little")
                raw[0x0550 + i] = 16
            raw[0x0424:0x0426] = (2510).to_bytes(2, "little")
            raw[0x0551] = 0
            checksum = (149 * 60000 + 2510) & 0xFFFF
            raw[0x054E:0x0550] = checksum.to_bytes(2, "little")
            def decode(data):
                path.write_bytes(data)
                return target.decode_qa01_crawler_battery_sram(path, 1)
            seed = decode(raw)
            check = target.validate_zoo_cold_record
            self.assertTrue(check(seed, seed, 2510, 0))
            unrelated = bytearray(raw)
            unrelated[0] ^= 1
            self.assertTrue(check(seed, decode(unrelated), 2510, 0))
            neutral = bytearray(raw)
            neutral[0x0422:0x0424] = (59999).to_bytes(2, "little")
            neutral[0x0426:0x0428] = (60001).to_bytes(2, "little")
            loaded = decode(neutral)
            self.assertTrue(loaded["record_table_checksum_matches_at_sample"])
            self.assertEqual(seed["crawler_record_three_ranks"], loaded["crawler_record_three_ranks"])
            self.assertFalse(check(seed, loaded, 2510, 0))
            holder = bytearray(raw)
            holder[0x0550] = 3
            self.assertFalse(check(seed, decode(holder), 2510, 0))
            missing = dict(seed)
            missing.pop("all_150_record_words_sha256")
            self.assertFalse(check(missing, missing, 2510, 0))

    def test_terminal_result_is_guest_frame_bound_not_menu_alone(self):
        log = ("script f=3190 dump race-entered\n"
               "script f=8353 dump result-onset\n"
               "script f=8359 dump result-stable\n")
        self.assertEqual(target.observed_dump_frame(log, "result-onset"), 8353)
        self.assertEqual(target.observed_dump_frame(log, "result-stable"), 8359)
        with self.assertRaisesRegex(target.CompleteEventError, "exactly one"):
            target.observed_dump_frame(log, "result-tally")
        with self.assertRaisesRegex(target.CompleteEventError, "exactly one"):
            target.observed_dump_frame(log + "script f=8354 dump result-onset\n",
                                       "result-onset")

    def test_original_source_horizon_requires_actual_guest_end_dump(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "source-horizon.wram.bin"
            valid_log = "script f=48000 dump source-horizon ok\\n"
            # A trace of changed bytes might have last changed at 21000;
            # only this separately executed original guest host marker can
            # prove the requested finite horizon was really reached.
            with self.assertRaisesRegex(target.CompleteEventError, "missing or invalid"):
                target.attest_original_source_horizon(valid_log, 48000, path)
            path.write_bytes(bytes(0x20000 - 1))
            with self.assertRaisesRegex(target.CompleteEventError, "missing or invalid"):
                target.attest_original_source_horizon(valid_log, 48000, path)
            path.write_bytes(bytes(0x20000))
            observed = target.attest_original_source_horizon(valid_log, 48000, path)
            self.assertEqual(observed, {
                "original_source_horizon_host_frame": 48000,
                "original_source_horizon_wram_bytes": 0x20000,
                "original_source_horizon_observed_from_guest_dump": True,
            })
            with self.assertRaisesRegex(target.CompleteEventError, "exactly one"):
                target.attest_original_source_horizon("", 48000, path)
            with self.assertRaisesRegex(target.CompleteEventError, "exactly one"):
                target.attest_original_source_horizon(valid_log * 2, 48000, path)
            with self.assertRaisesRegex(target.CompleteEventError, "not reached"):
                target.attest_original_source_horizon(
                    "script f=22000 dump source-horizon ok\\n", 48000, path)
            with self.assertRaisesRegex(target.CompleteEventError, "invalid requested"):
                target.attest_original_source_horizon(valid_log, True, path)

    def test_source_anchors_come_from_real_state_change_not_guess(self):
        event = target.source_event(source_states(3190, 8353, 1, 0xBC),
                                    1, 0xBC)
        self.assertEqual(event["original_entry_frame"], 3190)
        self.assertEqual(event["original_result_frame"], 8353)
        self.assertEqual(event["source_active_frames_to_result"], 5163)
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(source_states(3190, 8353, 1, 0xBC), 3, 0x99)
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(source_states(3190, 8353, 1, 0xBC), 1, 0x99)

    def test_dragster_original_2014_race_a_is_an_archived_source_only_event(self):
        self.assertEqual(target.CASES["dragster"], (1, 0, 0x99, "race-a"))
        # Source-original Snes9x has independently observed first race entry
        # at movie 794 and authentic MIKE 0:25.08 Race A result at 2874.
        # No synthetic source test can certify a new fresh native pair.
        original = source_states(794, 2874, 0, 0x99)
        event = target.source_event(original, 0, 0x99)
        self.assertEqual(event["original_entry_frame"], 794)
        self.assertEqual(event["original_result_frame"], 2874)
        self.assertEqual(event["source_active_frames_to_result"], 2080)
        self.assertIsNone(event["original_only_transient_handoff"])
        source_probe = json.loads((ROOT / "analysis/generated/result-screens-probe.json")
                                  .read_text(encoding="utf-8"))
        race = next(row for row in source_probe["result_runs"]
                    if row["start"] == 2874)
        self.assertEqual(race["menu"], "0x99")
        self.assertEqual(race["dump_frame"], 2883)
        self.assertIn("DRAGSTER", race["texts"])
        self.assertIn("MIKE", race["texts"])
        self.assertIn("0:25.08", race["texts"])
        # The same source's later Switcher Race B uses 0x99 too; a menu
        # byte is never sufficient to infer a course or source entry.
        with self.assertRaisesRegex(target.CompleteEventError,
                                    "never demonstrated"):
            target.source_event(original, 3, 0x99)
        # Inject sustained actual foreign-course play before the result.
        # This cannot silently qualify as one complete Dragster event.
        foreign = source_states(794, 2874, 0, 0x99)
        for frame in range(2000, 2020):
            foreign[frame]["track"] = 1
            foreign[frame]["in_race"] = 1
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(foreign, 0, 0x99)

    def test_transient_menu_scratch_and_inrace_result_like_values_do_not_end_event(self):
        states = source_states(3190, 8353, 1, 0xBC)
        # The stock DP $9F menu byte is reused as scratch during ordinary
        # gameplay. Even an observed 0xBC while still racing is not a result.
        states[4000]["menu"] = 0xBC
        states[4000]["in_race"] = 0
        for f in range(6200, 6220):
            states[f]["menu"] = 0xBC
            states[f]["in_race"] = 1
        event = target.source_event(states, 1, 0xBC)
        self.assertEqual(event["original_result_frame"], 8353)
        self.assertEqual(event["source_active_frames_to_result"], 5163)
        # No eight-frame settled result screen must fail closed.
        states = source_states(3190, 8353, 1, 0xBC)
        for f in range(8353, 8369):
            states[f]["menu"] = 0x16
        states[8353]["menu"] = 0xBC
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(states, 1, 0xBC)

    def test_zoo_source_original_circuit_terminal_handoff_is_frame_exact(self):
        # CI run 38169094991 independently observed the original 2014
        # Zoom Zoo course ID=0 prelude at 8314..8347, followed by the
        # same source course restored for 4 active frames before 0xBC.
        base = source_states(3190, 8353, 1, 0xBC)
        for f in range(8314, 8348):
            base[f]["track"] = 0
            base[f]["in_race"] = 1
        for f in range(8348, 8352):
            base[f]["track"] = 1
            base[f]["in_race"] = 1
        base[8352]["track"] = 1
        base[8352]["in_race"] = 0
        foreign = target.sustained_foreign_active_runs(base, 3190, 8353, 1)
        self.assertEqual(foreign, [{"start": 8314, "end": 8347, "track": 0}])
        self.assertTrue(target.proven_zoo_circuit_result_prelude(
            base, 1, 8353, foreign[0]))
        event = target.source_event(base, 1, 0xBC)
        self.assertEqual(event["original_entry_frame"], 3190)
        self.assertEqual(event["original_result_frame"], 8353)
        self.assertEqual(event["source_active_frames_to_result"], 5163)
        self.assertEqual(event["original_only_transient_handoff"],
                         "zoo_34_frame_track0_terminal_prelude")
        # No non-source Circuit ID may qualify, no earlier/later excursion,
        # no phantom second race, and no partial/stale result screen.
        cases = []
        foreign_course = {f: dict(row) for f, row in base.items()}
        for f in range(8314, 8348):
            foreign_course[f]["track"] = 2
        cases.append(foreign_course)
        early = {f: dict(row) for f, row in base.items()}
        early[8313]["track"] = 0
        cases.append(early)
        late = {f: dict(row) for f, row in base.items()}
        late[8348]["track"] = 0
        cases.append(late)
        wrong_return = {f: dict(row) for f, row in base.items()}
        wrong_return[8350]["track"] = 2
        cases.append(wrong_return)
        wrong_exit = {f: dict(row) for f, row in base.items()}
        wrong_exit[8352]["in_race"] = 1
        cases.append(wrong_exit)
        unrelated_earlier_race = {f: dict(row) for f, row in base.items()}
        for f in range(5000, 5020):
            unrelated_earlier_race[f]["track"] = 2
            unrelated_earlier_race[f]["in_race"] = 1
        cases.append(unrelated_earlier_race)
        missing_stable_result = {f: dict(row) for f, row in base.items()}
        missing_stable_result[8355]["menu"] = 0x16
        cases.append(missing_stable_result)
        for i, bad in enumerate(cases):
            with self.subTest(case=i), self.assertRaisesRegex(
                    target.CompleteEventError, "never demonstrated"):
                target.source_event(bad, 1, 0xBC)

    def test_bowl_source_course_switch_does_not_require_race_flag_deassert(self):
        states = source_states(8620, 11985, 2, 0x18, tally=True)
        # Prior Crawler course remains active through the new track-ID
        # transition: 7E:0313 stays asserted while 7E:00CE becomes Bowl.
        states[8619]["in_race"] = 1
        states[8619]["track"] = 1
        entry = target.source_event(states, 2, 0x18)
        self.assertEqual(entry["original_entry_frame"], 8620)
        self.assertEqual(entry["original_result_frame"], 11985)
        self.assertLess(entry["source_stunt_tally_frame"], 11985)
        self.assertEqual(target.source_event_diagnostic(
            states, 2, 0x18)["complete_event_qa_credit"], 0)
        # A one-frame track-ID scratch write must not count as entry.
        isolated = source_states(8620, 11985, 2, 0x18, tally=True)
        for f in range(8621, 11985):
            isolated[f]["track"] = 1
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(isolated, 2, 0x18)

    def test_original_bowl_zero_track_prelude_requires_reentry_and_real_tally(self):
        states = source_states(8620, 11985, 2, 0x18, tally=True)
        for f in range(11867, 11901):
            states[f]["track"] = 0
        event = target.source_event(states, 2, 0x18)
        self.assertEqual(event["original_entry_frame"], 8620)
        self.assertEqual(event["original_result_frame"], 11985)
        foreign = target.sustained_foreign_active_runs(states, 8620, 11985, 2)
        self.assertEqual(foreign, [{"start": 11867, "end": 11900, "track": 0}])
        self.assertTrue(target.proven_stunt_tally_prelude(
            states, 2, event["source_stunt_tally_frame"], foreign[0]))
        # Reassertion of the original active track before tally is essential.
        broken = {f: dict(row) for f, row in states.items()}
        broken[11902]["track"] = 3
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(broken, 2, 0x18)
        # A 34-frame other-course excursion cannot use Bowl's exception.
        broken = {f: dict(row) for f, row in states.items()}
        for f in range(11867, 11901):
            broken[f]["track"] = 3
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(broken, 2, 0x18)
        # Move the 34-frame zero-track interval far away from the tally.
        broken = source_states(8620, 11985, 2, 0x18, tally=True)
        for f in range(10800, 10834):
            broken[f]["track"] = 0
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(broken, 2, 0x18)

    def test_stunt_tally_must_be_stable_and_track_matched(self):
        states = source_states(8620, 11985, 2, 0x18)
        states[11800]["menu"] = 0x2F
        states[11800]["in_race"] = 0
        with self.assertRaisesRegex(target.CompleteEventError, "missing prior"):
            target.source_event(states, 2, 0x18)
        # Even a long result-looking run cannot be admitted as a tally
        # while the original course remains in the active-race state.
        active_fake = source_states(8620, 11985, 2, 0x18)
        for f in range(11870, 11915):
            active_fake[f]["menu"] = 0x2F
            active_fake[f]["in_race"] = 1
        with self.assertRaisesRegex(target.CompleteEventError, "missing prior"):
            target.source_event(active_fake, 2, 0x18)
        for f in range(11915, 11980):
            states[f]["menu"] = 0x2F
            states[f]["in_race"] = 0
        event = target.source_event(states, 2, 0x18)
        self.assertEqual(event["source_stunt_tally_frame"], 11915)

    def test_stunt_requires_two_distinct_original_result_phases(self):
        states = source_states(8620, 11985, 2, 0x18, tally=True)
        event = target.source_event(states, 2, 0x18)
        self.assertEqual(event["source_stunt_tally_frame"], 11925)
        with self.assertRaisesRegex(target.CompleteEventError, "missing prior"):
            target.source_event(source_states(8620, 11985, 2, 0x18), 2, 0x18)

    def test_stock_route_selection_uses_original_menu_and_no_guest_poke(self):
        for case, (slot, _, menu, kind) in target.CASES.items():
            script = target.stock_crawler_script(slot)
            self.assertIn(f"until 009B == {slot - 1:02X} 600", script)
            self.assertEqual(script.count("press down 2"), slot - 1)
            self.assertEqual(script.count("dump race-entered"), 1)
            self.assertNotIn("poke ", script)
            frames = target.sample_frames(case, 5163)
            self.assertIn(0, frames)
            self.assertIn(64, frames)
            if case == "switcher":
                self.assertEqual(max(frames), 5163 - 2)
                self.assertIn(5163 - 39, frames)
            else:
                self.assertLess(max(frames), 5163 - 200)
            replay = target.replay_script(slot, menu, frames, kind == "stunt")
            self.assertIn(f"until 009F == {menu:02X} 9000", replay)
            self.assertEqual(replay.count("dump result-stable"), 1)
            self.assertNotIn("poke ", replay)
        self.assertIn("dump result-tally", target.replay_script(
            3, 0x18, target.sample_frames("bowl", 3500), True))
        self.assertNotIn("dump result-tally", target.replay_script(
            2, 0xBC, target.sample_frames("zoom-zoo", 5163), False))
        with self.assertRaisesRegex(target.CompleteEventError, "only"):
            target.stock_crawler_script(5)
        # First-course original route is stock row zero, no down inputs;
        # it does not inherit one of the 2/3/4 track selection offsets.
        first = target.stock_crawler_script(1)
        self.assertIn("until 009B == 00 600", first)
        self.assertNotIn("press down 2", first)

    def test_original_movie_followthrough_script_is_opt_in_and_bounded(self):
        for case, (slot, _track, menu, kind) in target.CASES.items():
            frames = target.sample_frames(case, 5163)
            base = target.replay_script(slot, menu, frames, kind == "stunt")
            self.assertNotIn("original-follow-", base)
            followed = target.replay_script(
                slot, menu, frames, kind == "stunt",
                source_followthrough=True)
            self.assertEqual(
                [line for line in followed.splitlines()
                 if line.startswith("dump original-follow-")],
                [f"dump original-follow-{n:02d}"
                 for n in target.SOURCE_RESULT_FOLLOWTHROUGH_OFFSETS])
            self.assertIn("dump result-stable\nwait 2\ndump original-follow-08", followed)
            self.assertTrue(followed.endswith("dump original-follow-72\nquit\n"))
            self.assertEqual(
                [line for line in followed.splitlines()
                 if line.startswith("press ")],
                [line for line in base.splitlines()
                 if line.startswith("press ")])
            self.assertEqual(followed.count("until 009F"), base.count("until 009F"))
            self.assertNotIn("poke ", followed)

    def test_source_followthrough_requires_real_movie_frames(self):
        result_frame = 8353
        source = {
            result_frame + offset: {
                "menu": 0xBC, "track": 1, "in_race": 0x3D}
            for offset in target.SOURCE_RESULT_FOLLOWTHROUGH_OFFSETS
        }
        expected = target.source_followthrough_states(source, result_frame)
        self.assertEqual(set(expected), {"8", "16", "24", "32", "64", "72"})
        self.assertEqual(expected["8"]["original_movie_host_frame"], 8361)
        self.assertEqual(expected["32"]["menu"], 0xBC)
        self.assertEqual(expected["64"]["original_movie_host_frame"], 8417)
        self.assertEqual(expected["72"]["original_movie_host_frame"], 8425)
        with self.assertRaisesRegex(target.CompleteEventError, "missing original-movie"):
            target.source_followthrough_states(
                {k: v for k, v in source.items() if k != result_frame + 24},
                result_frame)
        source[result_frame + 16] = {"track": 1, "menu": "BC", "in_race": 61}
        with self.assertRaisesRegex(target.CompleteEventError, "missing original-movie"):
            target.source_followthrough_states(source, result_frame)

    def test_switcher_source_returns_after_original_result_not_at_32(self):
        # A real Snes9x source witness records Switcher 0x99 from movie
        # 17030 through 17087. The +32 pair is still on that screen,
        # so the optional +64/+72 captures are causally necessary.
        source_result = 17030
        states = {
            source_result + offset: {
                "menu": 0x99 if offset <= 32 else 0xF6,
                "track": 3, "in_race": 0}
            for offset in target.SOURCE_RESULT_FOLLOWTHROUGH_OFFSETS
        }
        observed = target.source_followthrough_states(states, source_result)
        self.assertEqual(observed["32"]["menu"], 0x99)
        self.assertEqual(observed["64"]["menu"], 0xF6)
        self.assertEqual(observed["72"]["menu"], 0xF6)
        self.assertEqual(observed["64"]["original_movie_host_frame"], 17094)
        self.assertEqual(observed["72"]["original_movie_host_frame"], 17102)
        # These are synthetic regression states: only executing the pinned
        # reference movie can assert the actual next-menu value.
        self.assertNotIn("actual_native_match", observed["72"])

    def test_followthrough_preserves_three_clock_axes_and_zero_credit(self):
        offsets = target.SOURCE_RESULT_FOLLOWTHROUGH_OFFSETS
        source = target.source_followthrough_states({
            8353 + n: {"menu": 0xBC, "track": 1, "in_race": 0x3D}
            for n in offsets}, 8353)
        def dump(menu=0xBC, track=1):
            raw = bytearray(0x20000)
            raw[0x009F] = menu
            raw[0x00CE] = track
            raw[0x0313] = 0x3D
            raw[0x1199] = 1
            raw[0x119D] = 1
            return bytes(raw)
        def log(onset):
            lines = [f"script f={onset} dump result-onset"]
            lines += [f"script f={onset + n} dump original-follow-{n:02d}"
                      for n in offsets]
            return "\n".join(lines) + "\n"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref, nat = root / "original", root / "native"
            ref.mkdir()
            nat.mkdir()
            for n in offsets:
                for path in (ref, nat):
                    (path / f"original-follow-{n:02d}.wram.bin").write_bytes(dump())
                    (path / f"original-follow-{n:02d}.sram.bin").write_bytes(bytes(8192))
            # Entries are 50 vs 52, onset is at the same absolute host 100,
            # but source-relative result phases are +50 vs +48.
            report = target.observe_source_terminal_followthrough(
                ref, nat, log(100), log(100), source, 50, 52, 50, 48, 1)
            self.assertEqual(report["release_complete_usa_event_credit"], 0)
            self.assertTrue(report["strict_event_comparator_unchanged"])
            self.assertFalse(report["original_and_native_result_phase_equal_proven"])
            self.assertFalse(report["menu_restoration_or_final_progression_proven"])
            self.assertFalse(report["post_result_sram_persistence_proven"])
            self.assertEqual(report["schema"],
                             "UR-QA01-SOURCE-ORIGINAL-NATIVE-RESULT-FOLLOWTHROUGH/2")
            self.assertEqual(report["sample_count"], 6)
            self.assertTrue(report["all_followthrough_named_pairs_equal"])
            self.assertTrue(report["all_followthrough_full_wram_pairs_equal"])
            self.assertTrue(report["all_followthrough_full_sram_pairs_equal"])
            self.assertTrue(report["all_followthrough_crawler_record_pairs_equal"])
            self.assertEqual(report["battery_sram_snapshot_bytes_per_guest"], 8192)
            self.assertFalse(report["battery_sram_cold_process_persistence_proven"])
            self.assertEqual(report["samples"][0]["fresh_guest_battery_sram"][
                "original"]["crawler_record_three_ranks"], [
                {"rank": 0, "value_word": 0, "holder_index": 0},
                {"rank": 1, "value_word": 0, "holder_index": 0},
                {"rank": 2, "value_word": 0, "holder_index": 0},
            ])
            self.assertTrue(report["samples"][0]["sram_full_bytes_equal"])

            self.assertEqual(report["samples"][0][
                "independently_observed_replay_host_frames"],
                {"original": 108, "native": 108})
            self.assertEqual(report["samples"][0]["source_original_movie"][
                "original_movie_host_frame"], 8361)

            # Matching actual result text alone cannot override a genuinely
            # different post-result course/menu guest byte.
            (nat / "original-follow-16.wram.bin").write_bytes(dump(menu=0x16))
            bad = target.observe_source_terminal_followthrough(
                ref, nat, log(100), log(100), source, 50, 52, 50, 48, 1)
            self.assertFalse(bad["all_followthrough_named_pairs_equal"])
            self.assertFalse(bad["all_followthrough_full_wram_pairs_equal"])
            self.assertEqual(bad["release_complete_usa_event_credit"], 0)
            (nat / "original-follow-16.wram.bin").write_bytes(bytes(80))
            with self.assertRaisesRegex(target.CompleteEventError, "128 KiB"):
                target.observe_source_terminal_followthrough(
                    ref, nat, log(100), log(100), source, 50, 52, 50, 48, 1)
            (nat / "original-follow-16.wram.bin").write_bytes(dump())
            # An SRAM-only change is not a WRAM gameplay mismatch. In
            # particular, a changed source-backed Crawler rank-0 record
            # must be separately observable from present score/UI.
            sram_file = nat / "original-follow-16.sram.bin"
            sram = bytearray(8192)
            sram[0x0424:0x0426] = (2510).to_bytes(2, "little")
            sram[0x0551] = 0  # first Crawler Zoo rank, MIKE
            sram_file.write_bytes(sram)
            battery = target.observe_source_terminal_followthrough(
                ref, nat, log(100), log(100), source, 50, 52, 50, 48, 1)
            self.assertFalse(battery["all_followthrough_full_sram_pairs_equal"])
            self.assertFalse(battery["all_followthrough_crawler_record_pairs_equal"])
            self.assertTrue(battery["all_followthrough_full_wram_pairs_equal"])
            self.assertEqual(battery["samples"][1]["fresh_guest_battery_sram"][
                "native"]["crawler_record_three_ranks"][0]["value_word"], 2510)
            self.assertFalse(battery["battery_sram_cold_process_persistence_proven"])
            sram_file.write_bytes(bytes(8192))
            # A non-record SRAM byte may differ without changing the real
            # three-rank course table, and it is recorded, not guessed.
            sram = bytearray(8192)
            sram[0x0700] = 17
            sram_file.write_bytes(sram)
            nonrecord = target.observe_source_terminal_followthrough(
                ref, nat, log(100), log(100), source, 50, 52, 50, 48, 1)
            self.assertFalse(nonrecord["all_followthrough_full_sram_pairs_equal"])
            self.assertTrue(nonrecord["all_followthrough_crawler_record_pairs_equal"])
            sram_file.write_bytes(bytes(100))
            with self.assertRaisesRegex(target.CompleteEventError, "8KiB"):
                target.observe_source_terminal_followthrough(
                    ref, nat, log(100), log(100), source, 50, 52, 50, 48, 1)
            sram_file.write_bytes(bytes(8192))
            with self.assertRaisesRegex(target.CompleteEventError, "course index"):
                target.decode_qa01_crawler_battery_sram(sram_file, 5)
            with self.assertRaisesRegex(target.CompleteEventError, "frame mismatch"):
                target.observe_source_terminal_followthrough(
                    ref, nat, log(100), log(101).replace(
                        "script f=117 dump original-follow-16",
                        "script f=118 dump original-follow-16"),
                    source, 50, 52, 50, 49, 1)
            with self.assertRaisesRegex(target.CompleteEventError, "clock contradiction"):
                target.observe_source_terminal_followthrough(
                    ref, nat, log(100), log(100), source, 50, 52, 50, 50, 1)
            with self.assertRaisesRegex(target.CompleteEventError, "exactly one"):
                target.observe_source_terminal_followthrough(
                    ref, nat, log(100), log(100).replace(
                        "script f=132 dump original-follow-32\n", ""),
                    source, 50, 52, 50, 48, 1)

    def test_zoo_fixed_host_phase_is_read_only_and_two_clock_axes(self):
        script = target.zoo_terminal_script(5163)
        self.assertEqual(script.count("dump zoo-phase-"), 31)
        self.assertIn("dump zoo-phase-05156", script)
        self.assertIn("dump zoo-phase-05173", script)
        self.assertIn("dump zoo-phase-05179", script)
        self.assertIn("dump zoo-phase-05180", script)
        self.assertIn("dump zoo-phase-05186", script)
        self.assertNotIn("poke ", script)
        self.assertNotIn("until 009F == BC", script)
        self.assertTrue(script.endswith("quit\n"))
        with self.assertRaisesRegex(target.CompleteEventError, "proven source"):
            target.zoo_terminal_script(5162)
        with tempfile.TemporaryDirectory() as td:
            phase = Path(td)
            ref, nat = phase / "ref", phase / "native"
            ref.mkdir()
            nat.mkdir()
            logs = []
            for side, directory, entry, first_result in (
                    ("reference", ref, 1017, 5163),
                    ("native", nat, 1019, 5162)):
                lines = [f"script f={entry} dump race-entered ok"]
                for frame in target.ZOO_TERMINAL_FRAMES:
                    tag = f"zoo-phase-{frame:05d}"
                    # The actual original source restores course 1 after
                    # +5157; both guests may legitimately display track 0
                    # during the preceding handoff.
                    w = bytearray(0x20000)
                    w[0x00CE] = 0 if frame <= 5157 else 1
                    w[0x009F] = 0xBC if frame >= first_result else 0x16
                    w[0x0313] = 0x3D if frame >= first_result else 1
                    w[0x0EF1:0x0EF3] = (0).to_bytes(2, "little")
                    (directory / f"{tag}.wram.bin").write_bytes(w)
                    lines.append(f"script f={entry+frame} dump {tag} ok")
                logs.append("\n".join(lines) + "\n")
            report = target.summarize_zoo_terminal_phase(
                phase, *logs, 1017, 1019, 5163, 5162)
            self.assertEqual(report["fixed_vs_until_result_frame_delta"],
                             {"reference": 0, "native": 0})
            self.assertEqual(report["samples_per_guest"], 31)
            self.assertEqual(report["release_complete_event_credit"], 0)
            self.assertFalse(report["original_controller_masks_modified"])
            self.assertEqual(len(report["relative_frame_comparisons"]), 31)
            self.assertFalse(report["contiguous_post_result_observation"][
                "result_onset_relative_frames_equal"])
            self.assertEqual(report["contiguous_post_result_observation"][
                "release_complete_event_credit"], 0)
            # A same-relative +5162 pair differs, but at the actual same
            # host 6180 the source has already reached result and the
            # native is still pre-result. These comparisons must not be
            # conflated or used as parity normalization.
            relative = next(r for r in report["relative_frame_comparisons"]
                            if r["relative_frame"] == 5162)
            self.assertIn("menu", relative["different_named_fields"])
            host = next(r for r in report["same_host_frame_comparisons"]
                        if r["absolute_host_frame"] == 6180)
            self.assertEqual(host["reference_relative_frame"], 5163)
            self.assertEqual(host["native_relative_frame"], 5161)
            self.assertIn("menu", host["different_named_fields"])
            self.assertFalse(host["wram_sha256_equal"])
            invalid = ref / "zoo-phase-05160.wram.bin"
            invalid.write_bytes(b"short")
            with self.assertRaisesRegex(target.CompleteEventError, "invalid Zoo"):
                target.summarize_zoo_terminal_phase(
                    phase, *logs, 1017, 1019, 5163, 5162)
            invalid.write_bytes(bytes(0x20000))
            bad_log = logs[0].replace(
                "script f=6177 dump zoo-phase-05160",
                "script f=6178 dump zoo-phase-05160")
            with self.assertRaisesRegex(target.CompleteEventError, "host relation"):
                target.summarize_zoo_terminal_phase(
                    phase, bad_log, logs[1], 1017, 1019, 5163, 5162)

    def test_zoo_post_result_return_first_observed_field_not_cpu_instruction(self):
        # Synthetic edge discrimination, NOT a genuine result or source receipt.
        # Both fresh guests reach result at +5163; corrected native leaves
        # the raw result cursor at +5179, original at +5180.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref, nat = root / "ref", root / "native"
            ref.mkdir()
            nat.mkdir()
            logs = []
            for directory, entry, leave in ((ref, 200, 5180),
                                            (nat, 202, 5179)):
                lines = [f"script f={entry} dump race-entered ok"]
                for frame in target.ZOO_TERMINAL_FRAMES:
                    tag = f"zoo-phase-{frame:05d}"
                    raw = bytearray(0x20000)
                    raw[0x00CE] = 1
                    raw[0x0313] = 1 if frame < 5163 else 0x3D
                    raw[0x009F] = (0x16 if frame < 5163 else
                                   0xBC if frame < leave else 0xF6)
                    (directory / f"{tag}.wram.bin").write_bytes(raw)
                    lines.append(f"script f={entry + frame} dump {tag} ok")
                logs.append("\n".join(lines) + "\n")
            report = target.summarize_zoo_terminal_phase(
                root, *logs, 200, 202, 5163, 5163)
            edge = report["contiguous_post_result_observation"]
            self.assertEqual(edge["frame_range_inclusive"], [5163, 5186])
            self.assertEqual(edge["frames_per_guest"], 24)
            self.assertTrue(edge["result_onset_relative_frames_equal"])
            self.assertEqual(edge["first_named_state_difference_frame"], 5179)
            self.assertEqual(edge["first_raw_text_cursor_difference_frame"], 5179)
            self.assertEqual(edge["first_full_wram_digest_difference_frame"], 5179)
            self.assertIsNone(edge["first_gameplay_field_difference_frame"])
            self.assertFalse(edge["first_divergent_cpu_instruction_or_writer_proven"])
            self.assertFalse(edge["cold_process_sram_persistence_proven"])
            self.assertEqual(edge["release_complete_event_credit"], 0)
            self.assertEqual(report["release_complete_event_credit"], 0)
            self.assertEqual(report["fixed_vs_until_result_frame_delta"],
                             {"reference": 0, "native": 0})
            matched = next(x for x in report["relative_frame_comparisons"]
                           if x["relative_frame"] == 5180)
            self.assertEqual(matched["different_named_fields"], [])
            self.assertTrue(matched["wram_sha256_equal"])

    def test_switcher_terminal_phase_samples_are_source_anchored_and_bounded(self):
        source_duration = 4703  # actually observed 2014 original Switcher
        frames = target.sample_frames("switcher", source_duration)
        lead = target.SWITCHER_TERMINAL_SOURCE_LEADS
        self.assertEqual(max(frames), 4701)
        self.assertIn(4664, frames)  # first differing paired prelude frame
        self.assertIn(4698, frames)  # original course 0 still observed
        self.assertEqual([f for f in frames if 4699 <= f <= 4701],
                         [4699, 4700, 4701])
        self.assertEqual(
            [f for f in frames if f > 2400],
            sorted(source_duration - n for n in lead))
        self.assertLess(max(frames), 4702)  # last sample pre-native result
        script = target.replay_script(4, 0x99, frames, False)
        self.assertIn("dump scene-04664", script)
        self.assertIn("dump scene-04698", script)
        self.assertIn("dump scene-04699", script)
        self.assertIn("dump scene-04700", script)
        self.assertIn("dump scene-04701", script)
        self.assertLess(script.index("dump scene-04701"),
                        script.index("until 009F == 99 9000"))
        self.assertNotIn("poke ", script)
        self.assertLess(max(target.sample_frames("zoom-zoo", 5163)), 5000)
        self.assertLess(max(target.sample_frames("bowl", 3365)), 3000)

    def test_switcher_true_same_host_script_never_rebases_controller_masks(self):
        samples = target.sample_frames("switcher", 4703)
        native_script = target.replay_script(4, 0x99, samples, False)
        reference_script = target.switcher_penultimate_reference_script(
            native_script, 4703, samples)
        self.assertEqual(reference_script.count("dump source-host-minus-one"), 1)
        self.assertIn("dump scene-04701\nwait 2\ndump source-host-minus-one\n",
                      reference_script)
        self.assertEqual(
            reference_script.replace("wait 2\ndump source-host-minus-one\n", ""),
            native_script)
        self.assertLess(
            reference_script.index("dump source-host-minus-one"),
            reference_script.index("until 009F == 99 9000"))
        for script in (reference_script, native_script):
            self.assertNotIn("poke ", script)
            self.assertEqual(script.count("press a 2"), native_script.count("press a 2"))
            self.assertEqual(script.count("press down 2"), native_script.count("press down 2"))
        with self.assertRaisesRegex(target.CompleteEventError, "observed 2014"):
            target.switcher_penultimate_reference_script(native_script, 4702, samples)
        with self.assertRaisesRegex(target.CompleteEventError, "unique native penultimate"):
            target.switcher_penultimate_reference_script(
                native_script.replace("dump scene-04701", "dump alternate"), 4703,
                samples)

    def test_switcher_true_same_host_guest_phase_is_independent_nonadmission(self):
        with tempfile.TemporaryDirectory() as td:
            ref_dir, nat_dir = Path(td) / "ref", Path(td) / "native"
            ref_dir.mkdir()
            nat_dir.mkdir()
            w = bytearray(0x20000)
            w[0x00CE] = 3   # restored true Switcher course ID
            w[0x009F] = 0x16  # next result scene before 0x99
            w[0x0313] = 0  # guest has exited the race
            (ref_dir / "source-host-minus-one.wram.bin").write_bytes(w)
            (nat_dir / "scene-04701.wram.bin").write_bytes(w)
            rl = "script f=5782 dump source-host-minus-one ok\n" \
                 "script f=5783 dump result-onset ok\n"
            nl = "script f=5782 dump scene-04701 ok\n" \
                 "script f=5783 dump result-onset ok\n"
            obs = target.observe_switcher_same_host_penultimate(
                ref_dir, nat_dir, rl, nl, 4703, 1079, 1081, b"decoder")
            self.assertEqual(obs["original_absolute_host"], 5782)
            self.assertEqual(obs["native_absolute_host"], 5782)
            self.assertEqual(obs["result_absolute_host"], 5783)
            self.assertEqual(obs["reference_guest_relative_frame"], 4703)
            self.assertEqual(obs["native_guest_relative_frame"], 4701)
            self.assertTrue(obs["same_host_named_guest_fields_equal"])
            self.assertEqual(obs["disagreeing_observed_fields"], [])
            self.assertEqual(obs["release_complete_event_credit"], 0)
            self.assertFalse(obs["original_movie_input_modified"])
            w[0x0313] = 1
            (nat_dir / "scene-04701.wram.bin").write_bytes(w)
            changed = target.observe_switcher_same_host_penultimate(
                ref_dir, nat_dir, rl, nl, 4703, 1079, 1081, b"decoder")
            self.assertFalse(changed["same_host_named_guest_fields_equal"])
            self.assertEqual(changed["disagreeing_observed_fields"], ["in_race"])
            self.assertEqual(changed["release_complete_event_credit"], 0)
            with self.assertRaisesRegex(target.CompleteEventError, "identical genuine"):
                target.observe_switcher_same_host_penultimate(
                    ref_dir, nat_dir,
                    rl.replace("f=5782", "f=5781"), nl,
                    4703, 1079, 1081, b"decoder")
            with self.assertRaisesRegex(target.CompleteEventError, "identical genuine"):
                target.observe_switcher_same_host_penultimate(
                    ref_dir, nat_dir, rl,
                    nl.replace("f=5783", "f=5784"),
                    4703, 1079, 1081, b"decoder")
            (nat_dir / "scene-04701.wram.bin").write_bytes(w[:-1])
            with self.assertRaisesRegex(target.CompleteEventError, "invalid complete"):
                target.observe_switcher_same_host_penultimate(
                    ref_dir, nat_dir, rl, nl, 4703, 1079, 1081, b"decoder")

    def test_switcher_terminal_wram_admits_only_original_course_zero_transient(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "scene-04664.wram.bin"
            with self.assertRaisesRegex(target.CompleteEventError, "missing"):
                target.load_switcher_transition_state(path, b"decoder")
            w = bytearray(0x20000)
            path.write_bytes(w[:-1])
            with self.assertRaisesRegex(target.CompleteEventError, "invalid complete"):
                target.load_switcher_transition_state(path, b"decoder")
            # Source-authentic temporary ID zero is a diagnostic only,
            # not an independently verified active guest loaded-course
            # or another Race result.
            w[0x00CE] = 0
            w[0x0313] = 1
            path.write_bytes(w)
            observed = target.load_switcher_transition_state(path, b"decoder")
            self.assertEqual(observed["observed_course_track"], 0)
            self.assertTrue(observed["source_terminal_phase_diagnostic_only"])
            self.assertEqual(observed["in_race"], 1)
            for expected in (3, 0):
                w[0x00CE] = expected
                path.write_bytes(w)
                self.assertEqual(
                    target.load_switcher_transition_state(
                        path, b"decoder")["observed_course_track"], expected)
            for foreign in (1, 2, 4, 255):
                w[0x00CE] = foreign
                path.write_bytes(w)
                with self.assertRaisesRegex(target.CompleteEventError, "foreign course"):
                    target.load_switcher_transition_state(path, b"decoder")

    def test_switcher_terminal_sample_disagreement_blocks_candidate(self):
        ref = capture(0x99, ["SWITCHER", "MIKE", "1:08.81"])
        nat = capture(0x99, ["SWITCHER", "MIKE", "1:08.81"])
        row = {"relative_frame": 4664, "in_race": 1,
               "source_terminal_phase_diagnostic_only": True}
        ref["samples"].append(dict(row, observed_course_track=0))
        nat["samples"].append(dict(row, observed_course_track=3))
        compared = target.diagnose(ref, nat, 0x99, False)
        self.assertEqual(compared["first_sample_disagreement"]["relative_frame"], 4664)
        self.assertEqual(compared["first_sample_disagreement"]["fields"],
                         ["observed_course_track"])
        self.assertTrue(compared["rendered_result_and_score_text_matched"])
        self.assertFalse(compared["paired_event_candidate"])

    def test_result_parity_requires_score_text_and_all_guest_samples(self):
        ref = capture()
        nat = capture()
        self.assertTrue(target.diagnose(ref, nat, 0xBC, False)["paired_event_candidate"])
        nat["samples"][1]["p1_laps"] = 4
        mismatch = target.diagnose(ref, nat, 0xBC, False)
        self.assertEqual(mismatch["first_sample_disagreement"]["relative_frame"], 218)
        self.assertEqual(mismatch["first_sample_disagreement"]["fields"], ["p1_laps"])
        self.assertFalse(mismatch["paired_event_candidate"])
        nat = capture(text=["MIKE", "1:17.46"])
        self.assertFalse(target.diagnose(ref, nat, 0xBC, False)["paired_event_candidate"])
        nat = capture(menu=0x99)
        self.assertFalse(target.diagnose(ref, nat, 0xBC, False)["both_reached_terminal_menu"])

    def test_settled_score_parity_does_not_gate_on_tally_animation_glyphs(self):
        original = capture(0x18, ["BOWL", "MIKE", ": 764"])
        native = capture(0x18, ["BOWL", "MIKE", ": 764"])
        original["result_text"]["tally"] = ["BOWL", "COUNTING", "MIKE", ": 500"]
        native["result_text"]["tally"] = ["BOWL", "COUNTING", "MIKE", ": 720"]
        compared = target.diagnose(original, native, 0x18, True)
        self.assertFalse(compared["intermediate_result_text_matched"])
        self.assertTrue(compared["rendered_result_and_score_text_matched"])
        self.assertTrue(compared["paired_event_candidate"])

    def test_circuit_requires_two_observed_lap_decrements(self):
        reference, native = capture(), capture()
        self.assertTrue(target.diagnose(reference, native, 0xBC, False)[
            "circuit_multiple_lap_decrements_sampled"])
        for case in (reference, native):
            case["samples"][2]["p1_laps"] = 3
        result = target.diagnose(reference, native, 0xBC, False)
        self.assertTrue(result["both_reached_terminal_menu"])
        self.assertFalse(result["circuit_multiple_lap_decrements_sampled"])
        self.assertFalse(result["paired_event_candidate"])

    def test_result_screen_does_not_substitute_for_terminal_guest_lifecycle(self):
        import copy
        original, native = capture(), capture()
        trusted = target.diagnose(original, native, 0xBC, False)
        self.assertTrue(trusted["paired_event_candidate"])
        self.assertTrue(trusted["result_outside_active_race_in_both_guests"])
        self.assertTrue(trusted["circuit_zero_remaining_laps_at_onset_and_stable"])
        # An identical printed result and two observed lap decreases can
        # still coexist with an active guest or unfinished final lap.
        for side in ("original", "native"):
            for stage in ("onset", "result"):
                for value in (1, None, True):
                    pair = {"original": copy.deepcopy(original),
                            "native": copy.deepcopy(native)}
                    pair[side][stage]["in_race"] = value
                    observed = target.diagnose(pair["original"], pair["native"],
                                               0xBC, False)
                    self.assertTrue(observed["both_reached_terminal_menu"])
                    self.assertTrue(observed["rendered_result_and_score_text_matched"])
                    self.assertFalse(observed["result_outside_active_race_in_both_guests"])
                    self.assertFalse(observed["paired_event_candidate"])
                for value in (1, 2, None, True):
                    pair = {"original": copy.deepcopy(original),
                            "native": copy.deepcopy(native)}
                    pair[side][stage]["p1_laps"] = value
                    observed = target.diagnose(pair["original"], pair["native"],
                                               0xBC, False)
                    self.assertTrue(observed["circuit_multiple_lap_decrements_sampled"])
                    self.assertFalse(
                        observed["circuit_zero_remaining_laps_at_onset_and_stable"])
                    self.assertFalse(observed["paired_event_candidate"])
        # Bowl's real 0x3C result state and a scored Stunt's lap counter
        # are distinct from a Circuit's zero-laps completion contract.
        bowl = capture(0x18, ["BOWL", "MIKE", ": 764"])
        bowl["result"].update(in_race=0x3C, p1_laps=45)
        bowl["onset"].update(in_race=0x3C, p1_laps=45)
        observed = target.diagnose(bowl, copy.deepcopy(bowl), 0x18, True)
        self.assertTrue(observed["paired_event_candidate"])
        self.assertTrue(observed["result_outside_active_race_in_both_guests"])

    def test_result_menu_with_no_player_finish_time_is_not_a_race(self):
        reference = capture(0x99, ["SWITCHER", "MIKE", "NO TIME"])
        native = capture(0x99, ["SWITCHER", "MIKE", "NO TIME"])
        result = target.diagnose(reference, native, 0x99, False)
        self.assertTrue(result["both_reached_terminal_menu"])
        self.assertFalse(result["timed_race_or_circuit_result_visible"])
        self.assertFalse(result["paired_event_candidate"])

    def test_source_result_on_different_course_cannot_finish_event(self):
        source = source_states(3190, 8353, 1, 0xBC)
        # A one-frame foreign course-ID scratch store must not invent a
        # competing complete race. A sustained foreign active course must.
        source[4500]["track"] = 3
        self.assertEqual(target.source_event(source, 1, 0xBC)["original_result_frame"], 8353)
        for f in range(4500, 4508):
            source[f]["track"] = 3
        self.assertEqual(
            target.sustained_foreign_active_runs(source, 3190, 8353, 1),
            [{"start": 4500, "end": 4507, "track": 3}],
        )
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(source, 1, 0xBC)

    def test_source_original_switcher_observed_34_frame_result_handoff_only(self):
        # The real pinned 2014 Snes9x trace at original frames 12327..17030
        # has a 34-frame transient 7E:00CE=0 while still in race, then
        # four active Switcher frames and a settled 0x99 result. Synthetic
        # source-state fixtures reproduce that *observed original pattern*,
        # not independent Baldosa completion or rendered race time.
        states = source_states(12327, 17030, 3, 0x99)
        for frame in range(16991, 17025):
            states[frame] = {"track": 0, "in_race": 1, "menu": 0x16}
        for frame in range(17025, 17029):
            states[frame] = {"track": 3, "in_race": 1, "menu": 0x16}
        states[16990]["in_race"] = 1
        states[17029]["in_race"] = 0
        states[17029]["track"] = 3
        run = {"start": 16991, "end": 17024, "track": 0}
        self.assertEqual(target.sustained_foreign_active_runs(
            states, 12327, 17030, 3), [run])
        self.assertTrue(target.proven_switcher_race_result_prelude(
            states, 3, 17030, run))
        accepted = target.source_event(states, 3, 0x99)
        self.assertEqual(accepted["original_entry_frame"], 12327)
        self.assertEqual(accepted["original_result_frame"], 17030)
        self.assertEqual(accepted["source_active_frames_to_result"], 4703)
        self.assertEqual(accepted["original_only_transient_handoff"],
                         "switcher_34_frame_track0_terminal_prelude")
        self.assertIsNone(accepted["source_stunt_tally_frame"])

        # A real *other* course occurring before that narrow terminal
        # stage is always disqualifying, as is a variant with bad return
        # states, a fake active-gameplay result or a different track.
        attempts = {}
        earlier = {f: dict(s) for f, s in states.items()}
        for frame in range(15400, 15430):
            earlier[frame] = {"track": 0, "in_race": 1, "menu": 0x16}
        attempts["earlier_other_course"] = earlier
        no_return = {f: dict(s) for f, s in states.items()}
        no_return[17028]["in_race"] = 0
        attempts["no_four_frame_switcher_return"] = no_return
        wrong_foreign = {f: dict(s) for f, s in states.items()}
        for frame in range(16991, 17025):
            wrong_foreign[frame]["track"] = 2
        attempts["different_foreign_track"] = wrong_foreign
        early_foreign = {f: dict(s) for f, s in states.items()}
        early_foreign[16990]["track"] = 0
        attempts["foreign_starts_too_early"] = early_foreign
        active_fake = {f: dict(s) for f, s in states.items()}
        for frame in range(17030, 17046):
            active_fake[frame]["in_race"] = 1
        attempts["result_while_active"] = active_fake
        for label, broken in attempts.items():
            with self.subTest(label=label):
                with self.assertRaisesRegex(
                        target.CompleteEventError, "never demonstrated"):
                    target.source_event(broken, 3, 0x99)

        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(states, 3, 0xBC)
        with self.assertRaisesRegex(target.CompleteEventError, "never demonstrated"):
            target.source_event(states, 2, 0x99)

    def test_switcher_diagnostic_scans_full_horizon_not_earlier_dragster_result(self):
        # Synthetic later Switcher Race B: the 2014 movie already contained
        # Dragster 0x99 long before this selected track-3 event. A foreign
        # active course after frame 11985 must not disappear from reports.
        states = source_states(18000, 25000, 3, 0x99)
        for frame in range(18900, 18910):
            states[frame] = {"track": 0, "in_race": 0, "menu": 0x99}
        for frame in range(22000, 22011):
            states[frame] = {"track": 0, "in_race": 1, "menu": 0x16}
        diag = target.source_event_diagnostic(states, 3, 0x99)
        self.assertEqual(diag["source_intervening_foreign_active_window"],
                         [18000, 25000])
        self.assertTrue(diag["source_intervening_foreign_active_window_end_exclusive"])
        self.assertEqual(diag["source_intervening_foreign_active_raw_frame_count"], 11)
        self.assertEqual(diag["source_intervening_foreign_active_runs_8_frames"], [
            {"start": 22000, "end": 22010, "track": 0}])
        self.assertEqual(diag["complete_event_qa_credit"], 0)
        # With no independently qualified target result, bounded evidence
        # must cover the *actual last scanned source frame*, not 11985.
        for frame in range(25000, 25016):
            states[frame]["menu"] = 0x16
        diag = target.source_event_diagnostic(states, 3, 0x99)
        self.assertEqual(diag["source_intervening_foreign_active_window"],
                         [18000, 25016])
        self.assertEqual(diag["source_intervening_foreign_active_raw_frame_count"], 11)
        # Original's 0x99 result before the target event cannot truncate
        # even when present near the start of the complete movie scan.
        for frame in range(17500, 17510):
            states[frame] = {"track": 0, "in_race": 0, "menu": 0x99}
        diag = target.source_event_diagnostic(states, 3, 0x99)
        self.assertEqual(diag["source_intervening_foreign_active_window"],
                         [18000, 25016])

    def test_original_source_entry_must_match_both_fresh_guests(self):
        source = {
            "p1_rider": 0, "p2_rider": 17,
            "p1_x": 9200, "p1_y": 1489,
            "p2_x": 9200, "p2_y": 1489,
            "p1_laps": 4, "p2_laps": 4,
            "p1_checkpoint": 0, "p1_finish_gate": 0,
            "clock_raw": [0, 0, 0, 0, 0],
        }
        equal = target.entry_diagnostics(source, dict(source), dict(source))
        self.assertTrue(equal["source_original_state_equivalent"])
        self.assertTrue(equal["fresh_reference_native_equivalent"])
        fresh = dict(source, p2_rider=18)
        wrong = target.entry_diagnostics(source, dict(source), fresh)
        self.assertFalse(wrong["source_original_state_equivalent"])
        self.assertFalse(wrong["fresh_reference_native_equivalent"])
        self.assertEqual(wrong["discrepancies"]["fresh_native"]["fields"],
                         ["p2_rider"])
        wrong = target.entry_diagnostics(source, fresh, fresh)
        self.assertFalse(wrong["source_original_state_equivalent"])
        # A shared different in-tour history is diagnostic only. A genuine
        # fresh paired completion remains admissible, if all other oracles pass.
        self.assertTrue(wrong["fresh_reference_native_equivalent"])
        with self.assertRaisesRegex(target.CompleteEventError, "incomplete"):
            target.entry_diagnostics(source, {"p1_x": 9200}, source)

    def test_cpu_time_or_score_cannot_stand_in_for_mike_p1(self):
        self.assertFalse(target.archived_p1_positive_result(
            ["MIKE", "NO TIME", "BRONSEN", "0:21.54"], False))
        self.assertFalse(target.archived_p1_positive_result(
            ["BRONSEN", ": 1200", "MIKE", ": 0"], True))
        self.assertTrue(target.archived_p1_positive_result(
            ["MIKE", ": 764", "QUALIFY", ": 68"], True))
        self.assertTrue(target.archived_p1_positive_result(
            ["MIKE", "1:16.46", "0:25.10"], False))
        self.assertFalse(target.archived_p1_positive_result(
            ["MIKE", "0:00.00", "BRONSEN", "0:21.54"], False))
        self.assertFalse(target.archived_p1_positive_result(
            ["MIKE", "000:00.00"], False))
        self.assertTrue(target.archived_p1_positive_result(
            ["MIKE", "0:00.01"], False))
        cpu_win = capture(0x99, ["MIKE", "NO TIME", "BRONSEN", "0:21.54"])
        result = target.diagnose(cpu_win, capture(
            0x99, ["MIKE", "NO TIME", "BRONSEN", "0:21.54"]), 0x99, False)
        self.assertFalse(result["paired_event_candidate"])

    def test_bowl_one_frame_phase_observation_does_not_pass_full_event(self):
        import copy
        original = capture(0x18, ["BOWL", "MIKE", ": 764"])
        native = copy.deepcopy(original)
        compare = target.diagnose(original, native, 0x18, True)
        self.assertTrue(compare["paired_event_candidate"])
        compare.update(
            paired_event_candidate=False,
            terminal_result_guest_frame={
                "reference_relative": 3365, "native_relative": 3364},
            terminal_result_frame_matched=False,
            original_source_entry_equivalent=True,
            fresh_guest_entry_equivalent=True,
        )
        event = {"original_result_frame": 11985,
                 "source_stunt_tally_frame": 11915}
        self.assertTrue(target.bounded_stunt_result_phase_witness(compare, event))
        self.assertFalse(compare["paired_event_candidate"],
                         "a diagnostic phase gap is not a complete event pass")
        for field, invalid in (
            ("rendered_result_and_score_text_matched", False),
            ("intermediate_result_text_matched", False),
            ("stunt_positive_score_visible", False),
            ("timed_race_or_circuit_result_visible", False),
            ("both_reached_terminal_menu", False),
            ("result_outside_active_race_in_both_guests", False),
            ("fresh_guest_entry_equivalent", False),
            ("original_source_entry_equivalent", False),
            ("first_sample_disagreement", {"relative_frame": 120}),
            ("terminal_result_frame_matched", True),
        ):
            bad = dict(compare, **{field: invalid})
            self.assertFalse(target.bounded_stunt_result_phase_witness(bad, event),
                             field)
        for native_frame in (3363, 3365, 3366):
            bad = dict(compare, terminal_result_guest_frame={
                "reference_relative": 3365, "native_relative": native_frame})
            self.assertFalse(target.bounded_stunt_result_phase_witness(bad, event))
        for wrong in (
            {"original_result_frame": 11985, "source_stunt_tally_frame": None},
            {"original_result_frame": 11915, "source_stunt_tally_frame": 11915},
        ):
            self.assertFalse(target.bounded_stunt_result_phase_witness(compare, wrong))

    def test_stunt_idle_zero_score_cannot_pass_scored_result(self):
        ref = capture(0x18, ["BOWL", "MIKE", ": 0"])
        nat = capture(0x18, ["BOWL", "MIKE", ": 0"])
        self.assertFalse(target.diagnose(ref, nat, 0x18, True)["stunt_positive_score_visible"])
        self.assertFalse(target.diagnose(ref, nat, 0x18, True)["paired_event_candidate"])
        ref = capture(0x18, ["BOWL", "MIKE", ": 764"])
        nat = capture(0x18, ["BOWL", "MIKE", ": 764"])
        self.assertTrue(target.diagnose(ref, nat, 0x18, True)["paired_event_candidate"])

    def test_bounded_samples_include_original_circuit_changes(self):
        frames = target.sample_frames("zoom-zoo", 5163)
        for original_frame in (218, 604, 841, 1532, 1721):
            self.assertIn(original_frame, frames)
        self.assertGreater(len(frames), len(target.INITIAL_FRAMES))
        with self.assertRaisesRegex(target.CompleteEventError, "too short"):
            target.sample_frames("bowl", 200)


    def test_opt_in_bowl_tally_script_stops_before_real_result_boundary(self):
        samples = target.sample_frames("bowl", 3365)
        classic = target.replay_script(3, 0x18, samples, True)
        dense = target.replay_script(3, 0x18, samples, True,
                                     tally_phase=True)
        self.assertEqual(classic.count("dump tally-plus-"), 0)
        self.assertEqual(dense.count("dump tally-plus-"), 8)
        self.assertIn("until 009F == 2F 9000", dense)
        self.assertLess(dense.index("dump result-tally"),
                        dense.index("dump tally-plus-54"))
        self.assertLess(dense.index("dump tally-plus-69"),
                        dense.index("until 009F == 18 9000"))
        self.assertNotIn("poke ", dense)
        for slot, kind in ((2, False), (4, False), (3, False)):
            with self.assertRaisesRegex(target.CompleteEventError, "only proven"):
                target.replay_script(slot, 0x18, samples, kind,
                                     tally_phase=True)

    def test_tally_anchored_memory_observation_rejects_wrong_size_and_clock(self):
        with tempfile.TemporaryDirectory() as rootdir:
            root = Path(rootdir)
            original, native = root / "orig", root / "native"
            original.mkdir()
            native.mkdir()
            prefix = "script f=4279 dump result-tally ok\n"
            terms = []
            for offset in target.BOWL_TALLY_PHASE_OFFSETS:
                tag = f"tally-plus-{offset:02d}"
                terms.append(f"script f={4279 + offset} dump {tag} ok")
                for kind, size in target.BOWL_TALLY_MEMORY_SIZES.items():
                    for directory in (original, native):
                        (directory / f"{tag}.{kind}.bin").write_bytes(
                            bytes(size))
            logs = prefix + "\n".join(terms) + (
                "\nscript f=4349 dump result-onset ok\n")
            observed = target.observe_bowl_tally_phase(
                original, native, logs, logs)
            self.assertEqual(len(observed["same_host_frame_samples"]), 8)
            self.assertTrue(observed["all_samples_exact_guest_bytes"])
            self.assertEqual(observed["release_complete_event_credit"], 0)
            self.assertEqual(observed["reference_and_native_tally_host_frame"],
                             4279)
            self.assertEqual(observed["reference_and_native_result_host_frame"],
                             4349)
            changed = bytearray(0x20000)
            changed[0x009F] = 0x18
            (native / "tally-plus-69.wram.bin").write_bytes(changed)
            observed = target.observe_bowl_tally_phase(
                original, native, logs, logs)
            self.assertFalse(observed["all_samples_exact_guest_bytes"])
            self.assertEqual(observed["same_host_frame_samples"][-1][
                             "different_guest_bytes"]["wram"], 1)
            self.assertEqual(observed["same_host_frame_samples"][-1][
                             "native_menu"], 0x18)
            self.assertEqual(observed["same_host_frame_samples"][-1][
                             "differing_byte_offsets_by_memory_class"]["wram"],
                             {"addresses": ["0x0009F"], "total": 1,
                              "truncated": False})
            self.assertEqual(observed["persistent_differing_wram_offsets"], [])
            self.assertFalse(observed["retains_raw_guest_memory"])
            self.assertEqual(observed["offset_profile_cap_per_memory_class"], 128)
            # >128 differential addresses do not expand artifacts without
            # bound or fabricate a complete persistent-address intersection.
            changed = bytearray(0x20000)
            changed[:129] = bytes([1]) * 129
            (native / "tally-plus-69.wram.bin").write_bytes(changed)
            overflow = target.observe_bowl_tally_phase(
                original, native, logs, logs)
            last = overflow["same_host_frame_samples"][-1][
                "differing_byte_offsets_by_memory_class"]["wram"]
            self.assertEqual(last["total"], 129)
            self.assertEqual(len(last["addresses"]), 128)
            self.assertTrue(last["truncated"])
            self.assertEqual(overflow["persistent_differing_wram_offsets"], None)
            broken = logs.replace("script f=4349 dump result-onset",
                                  "script f=4350 dump result-onset")
            with self.assertRaisesRegex(target.CompleteEventError,
                                        "tally-to-result host boundary"):
                target.observe_bowl_tally_phase(original, native, logs, broken)
            (native / "tally-plus-69.vram.bin").write_bytes(b"truncated")
            with self.assertRaisesRegex(target.CompleteEventError,
                                        "incorrect complete vram"):
                target.observe_bowl_tally_phase(original, native, logs, logs)

    def test_pinned_baldosa_uses_dense_scene_input_only_after_calibration(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            build = root / "baldosa-build"
            build.mkdir()
            executable = build / "UniracersSNESRecomp"
            executable.write_text("placeholder")
            rom = root / "Uniracers_USA.sfc"
            rom.write_bytes(b"fixture")
            sram = root / "movie.srm"
            sram.write_bytes(b"S" * 8192)
            script = root / "route.script"
            script.write_text("dump race-entered\nquit\n")
            args = types.SimpleNamespace(
                native=executable, rom=rom, sram=sram,
                native_backend="pinned-baldosa",
            )
            invocations = []

            def fake_run(command, *, env, cwd, capture_output, text, timeout):
                invocations.append((command, env.copy(), cwd))
                # Explicit --config bypasses executable-directory anchoring:
                # native RtlReadSram uses cwd/saves/save.srm.
                self.assertEqual(cwd, root)
                self.assertEqual((root / "saves" / "save.srm").read_bytes(),
                                 sram.read_bytes())
                self.assertFalse((build / "saves" / "save.srm").exists())
                if getattr(args, "zoo_next_bowl", False):
                    (root / "saves" / "save.srm").write_bytes(b"W" * 8192)
                return types.SimpleNamespace(stdout="script f=123 dump race-entered ok\n",
                                             stderr="", returncode=0)
            with mock.patch.object(target.subprocess, "run", side_effect=fake_run):
                result = target.replay_native(root, args, script, [], 0)
                self.assertIn("script f=123", result)
                self.assertNotIn("UR_QA_SCENE_INPUT_FILE", invocations[-1][1])
                self.assertFalse((root / "pinned-baldosa.input").exists())
                result = target.replay_native(root, args, script,
                                              [(1600, 2, 0x80), (1603, 1, 0x10)], 6)
                self.assertIn("script f=123", result)
                self.assertEqual((root / "pinned-baldosa.input").read_text(),
                                 "1606:2:080\n1609:1:010\n")
                self.assertEqual(invocations[-1][1]["UR_QA_SCENE_INPUT_FILE"],
                                 str(root / "pinned-baldosa.input"))
                self.assertIn("--no-launcher", invocations[-1][0])
                self.assertIn("--config", invocations[-1][0])
                self.assertFalse((build / "saves").exists())
                self.assertFalse((root / "native" / "host-exit.sram.bin").exists())
                args.zoo_next_bowl = True
                complete = root / "complete.script"
                complete.write_text("dump race-entered\nquit\n")
                target.replay_native(root, args, complete, [], 0)
                self.assertEqual((root / "native" / "host-exit.sram.bin").read_bytes(),
                                 b"W" * 8192)
                self.assertEqual((root / "native" / "host-save-exit.txt").read_text(), "0")
                self.assertEqual(sram.read_bytes(), b"S" * 8192)
                self.assertFalse((root / "saves").exists())
            with self.assertRaisesRegex(target.CompleteEventError, "invalid"):
                target.replay_native(root, args, script,
                                     [(10, 1, 0x1000)], 0)


if __name__ == "__main__":
    unittest.main()
