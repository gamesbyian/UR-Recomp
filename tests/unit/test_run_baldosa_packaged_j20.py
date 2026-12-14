#!/usr/bin/env python3
"""ROM-free state-machine coverage for bounded J20 plan generation."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from run_baldosa_packaged_j20 import (
    plan_actions, private_replay, paired_archive_delta, paired_records_freeze,
    inject_invalid_pair, paired_records_detail, snapshot, ghost_option_delta, GHOST_ACTIONS, digest,
    corrupt_optional_ghost, options_freeze, switch_only_delta, revoked_join_delta, records_only_delta,
)


class J20PlanTests(unittest.TestCase):
    def test_generated_plans_retain_required_witnesses(self):
        distinct = set()
        for seed in range(1000):
            plan, modes = plan_actions(seed)
            self.assertEqual((plan, modes), plan_actions(seed))
            self.assertEqual(plan[:3], ["create-mike", "create-andrew", "earn-and-return"])
            self.assertEqual([a for a in plan if a in GHOST_ACTIONS], list(GHOST_ACTIONS))
            self.assertEqual([a for a in plan if a not in GHOST_ACTIONS][-10:], ["read-mike-final", "replay-mike", "earn-pair",
                                         "read-pair-mike", "switch-andrew",
                                         "read-pair-andrew", "refuse-paired-andrew-replay",
                                         "switch-mike", "replay-mike-after-pair", "replay-mike-corrupt-ghost"])
            self.assertIn(len(plan), (24, 28))
            self.assertEqual(plan.count("read-mike-only"), 1)
            self.assertEqual(plan.count("refuse-andrew-replay"), 1)
            self.assertEqual(plan.count("replay-mike"), 1)
            self.assertEqual(plan.count("invalid-join"), 1)
            self.assertIn(plan.count("read-andrew"), (1, 2))
            active = "mike"
            observed = set()
            switches = 0
            for action in plan[3:]:
                if action.startswith("switch-"):
                    target = action.split("-")[1]
                    self.assertNotEqual(target, active)
                    self.assertIn(target, ("mike", "andrew"))
                    active = target
                    switches += 1
                elif action.startswith("read-pair-"):
                    self.assertEqual(action.split("-")[-1], active)
                elif action in GHOST_ACTIONS:
                    self.assertEqual(GHOST_ACTIONS[action][0], active)
                elif action == "earn-pair":
                    self.assertEqual(active, "mike")
                elif action.startswith("read-"):
                    self.assertEqual(action.split("-")[1], active)
                    observed.add(active)
                elif action in ("refuse-andrew-replay", "refuse-paired-andrew-replay"):
                    self.assertEqual(active, "andrew")
                elif action in ("replay-mike", "replay-mike-after-pair", "replay-mike-corrupt-ghost"):
                    self.assertEqual(active, "mike")
                else:
                    self.assertEqual(action, "invalid-join")
                    self.assertEqual(active, "mike")
            self.assertEqual(observed, {"mike", "andrew"})
            self.assertEqual(active, "mike")
            self.assertEqual(switches, len(modes))
            self.assertTrue(all(mode in ("6", "7") for mode in modes))
            distinct.add(tuple(plan))
        self.assertGreaterEqual(len(distinct), 6)

    def test_frontend_switch_preserves_both_careers_and_only_changes_selector(self):
        before = {"host-state-v1.txt": "old", "profiles-v1.txt": "roster",
                  "saves/profile-mike/save.srm": "mike",
                  "saves/profile-mike/host-profile.txt": "typed-mike",
                  "saves/profile-andrew/save.srm": "andrew",
                  "runs/mike/earned.urrun": "record"}
        after = {**before, "host-state-v1.txt": "new"}
        queued = "UR_BALDOSA_MODERN_ROOT existing_p1_queued=1 activation=next_process\n"
        preserved = ("UR_BALDOSA_PROFILE_SWITCH career_baseline_preserved=1 "
                     "discarded_background_delta=1\n")
        committed = "UR_BALDOSA_NATIVE_PROFILE NEXT_BOOT_COMMITTED from=mike to=andrew\n"
        log = queued + preserved + committed
        switch_only_delta(before, after, log)
        for key in before:
            if key != "host-state-v1.txt":
                with self.assertRaises(ValueError):
                    switch_only_delta(before, {**after, key: "mutated"}, log)
        for bad in (before, {k: v for k, v in after.items() if k != "host-state-v1.txt"}):
            with self.assertRaises(ValueError):
                switch_only_delta(before, bad, log)
        for bad in (queued + committed, preserved + queued + committed,
                    queued + committed + preserved, log + preserved):
            with self.assertRaises(ValueError):
                switch_only_delta(before, after, bad)

    def test_revoked_join_preserves_all_canonical_authority(self):
        state = {"host-state-v1.txt": "selector", "saves/profile-mike/save.srm": "raw",
                 "saves/profile-mike/host-profile.txt": "typed"}
        revoked = "UR_BALDOSA_MODERN_ROOT join_seat_left seat=2 confirmation_cleared=1\n"
        preserved = ("UR_BALDOSA_REVOKED_JOIN career_baseline_preserved=1 "
                     "discarded_background_delta=1\n")
        revoked_join_delta(state, state, revoked + preserved)
        for key in state:
            with self.assertRaises(ValueError):
                revoked_join_delta(state, {**state, key: "mutated"}, revoked + preserved)
        for bad in (revoked, preserved, preserved + revoked,
                    revoked + preserved + preserved, revoked + "stock_entered\n" + preserved):
            with self.assertRaises(ValueError):
                revoked_join_delta(state, state, bad)

    def test_records_only_rejects_stock_or_backup_mutation(self):
        state = {"saves/profile-mike/save.srm": "raw", "saves/profile-mike/save.srm.bak": "old"}
        log = ("UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=1 unavailable=1\n"
               "UR_BALDOSA_RECORDS_FREEZE opened=1 frame=232\n"
               "UR_BALDOSA_MODERN_ROOT records_closed=1\n"
               "UR_BALDOSA_RECORDS_FREEZE closed=1 frame=232 ticks=64 paints=64 pages=1 wram_equal=1\n"
               "UR_BALDOSA_RECORDS_ONLY career_baseline_preserved=1 discarded_background_delta=1 raw_write_skipped=1\n")
        records_only_delta(state, state, log)
        for key in state:
            with self.assertRaises(ValueError):
                records_only_delta(state, {**state, key: "changed"}, log)
        for bad in (log + "stock_requested players=1\n", log.replace("raw_write_skipped=1", "raw_write_skipped=0"),
                    log.replace("wram_equal=1", "wram_equal=0")):
            with self.assertRaises(ValueError):
                records_only_delta(state, state, bad)

    def test_options_freeze_requires_ordered_live_navigation(self):
        opened = "UR_BALDOSA_MODERN_ROOT options_opened row=DISPLAY\n"
        freeze = "UR_BALDOSA_OPTIONS_FREEZE opened=1 frame=64\n"
        row = "UR_BALDOSA_MODERN_ROOT options_row row=GHOST ghost=0\n"
        adjust = "UR_BALDOSA_MODERN_ROOT options_adjusted row=GHOST ghost=1\n"
        back = "UR_BALDOSA_MODERN_ROOT options_closed row=GHOST\n"
        closed = ("UR_BALDOSA_OPTIONS_FREEZE closed=1 frame=64 ticks=16 "
                  "paints=16 pages=0 wram_equal=1\n")
        log = opened + freeze + row + adjust + back + closed
        self.assertEqual(options_freeze(log), {"frame": 64, "ticks": 16, "paints": 16})
        options_freeze(log.replace(adjust, ""))
        for bad in (log.replace(freeze, ""), log.replace("closed=1 frame=64", "closed=1 frame=65"),
                    log.replace("wram_equal=1", "wram_equal=0"), log.replace("ticks=16", "ticks=1"),
                    log.replace("paints=16", "paints=0"), log + freeze,
                    opened + row + freeze + back + closed,
                    opened + freeze + row + back + adjust + closed,
                    log + "UR_BALDOSA_OPTIONS_FREEZE fault=guest_callback\n"):
            with self.assertRaises(ValueError):
                options_freeze(bad)

    def test_ghost_options_change_only_selected_typed_target(self):
        path = "saves/profile-mike/host-profile.txt"
        old = b"profile=mike\ngeneration=4\nstock_sram=1234\nghost_target=off\n"
        new = old.replace(b"ghost_target=off", b"ghost_target=previous")
        before = {path: digest(old), "saves/profile-andrew/save.srm": "a",
                  "saves/profile-mike/save.srm": "b", "runs/mike/earned.urrun": "c"}
        after = {**before, path: digest(new)}
        receipt = ghost_option_delta(before, after, "mike", old, new, "previous", 1)
        self.assertEqual(receipt["changed_paths"], [path])
        self.assertEqual(ghost_option_delta(after, after, "mike", new, new,
                                           "previous", 0)["changed_paths"], [])
        for bad in ({**after, "saves/profile-andrew/save.srm": "changed"},
                    {**after, "saves/profile-mike/save.srm": "changed"},
                    {**after, "runs/mike/earned.urrun": "changed"}):
            with self.assertRaises(ValueError):
                ghost_option_delta(before, bad, "mike", old, new, "previous", 1)
        for bad in (new.replace(b"generation=4", b"generation=5"),
                    new.replace(b"stock_sram=1234", b"stock_sram=9999"),
                    new + b"ghost_target=previous\n"):
            with self.assertRaises(ValueError):
                ghost_option_delta(before, {**after, path: digest(bad)}, "mike",
                                   old, bad, "previous", 1)
        with self.assertRaises(ValueError):
            ghost_option_delta(before, after, "mike", old, new, "previous", 2)

    def test_private_replay_requires_real_ordered_settlement(self):
        empty = "UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=0 unavailable=0\n"
        freeze = "UR_BALDOSA_RECORDS_FREEZE opened=1 frame=66\n"
        refused = "UR_BALDOSA_MODERN_ROOT replay_refused=no_compatible_record\n"
        back = "UR_BALDOSA_MODERN_ROOT records_closed=1\n"
        resumed = ("UR_BALDOSA_RECORDS_FREEZE closed=1 frame=66 ticks=42 "
                   "paints=42 pages=0 wram_equal=1\n")
        preserved = ("UR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1 "
                     "discarded_background_delta=1")
        negative = empty + freeze + refused + back + resumed + preserved + "\n"
        private_replay(negative, False)
        private_replay(negative.replace(preserved + "\n", preserved + "\\n"
                       "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=andrew status=unchanged\n"), False)
        private_replay(negative.replace("discarded_background_delta=1",
                                        "discarded_background_delta=0"), False)
        for invalid in (empty, negative.replace(refused, ""), negative.replace(back, ""),
                        negative.replace(preserved, ""), negative + preserved + "\n",
                        negative.replace("career_baseline_preserved=1", "career_baseline_preserved=0"),
                        negative.replace("ticks=42", "ticks=1"),
                        negative.replace("closed=1 frame=66", "closed=1 frame=67"),
                        preserved + "\n" + empty + freeze + refused + back + resumed,
                        negative + "practice_sram_restored=1\n",
                        negative + "UR_BALDOSA_PRIVATE_REPLAY armed=1 course=1\n",
                        negative + "UR_BALDOSA_PRIVATE_REPLAY admitted=1\n",
                        negative + "UR_BALDOSA_PRIVATE_REPLAY settled=1\n",
                        negative + "UR_BALDOSA_PRIVATE_REPLAY cancelled=shutdown\n"):
            with self.assertRaises(ValueError):
                private_replay(invalid, False)
        opened = "UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=1 unavailable=1\n"
        armed = "UR_BALDOSA_PRIVATE_REPLAY armed=1 course=1\n"
        admitted = "UR_BALDOSA_PRIVATE_REPLAY admitted=1 frame=1029 course=1\n"
        settled = "UR_BALDOSA_PRIVATE_REPLAY settled=1 exact_record_bytes=1 frames=2254 publication=disabled\n"
        tail = "practice_sram_restored=1\nUR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1\n"
        private_replay(opened + armed + admitted + settled + tail, True)
        for invalid in (opened + armed + tail,
                        opened + admitted + armed + settled + tail,
                        opened + armed + admitted + settled.replace("2254", "0") + tail,
                        opened + armed + admitted + settled + tail +
                        "UR_BALDOSA_NATIVE_GHOST saved=1\n"):
            with self.assertRaises(ValueError):
                private_replay(invalid, True)

    def test_pair_delta_requires_new_pair_and_preserves_old_authority(self):
        before = {"runs/mike/old.urrun": "a", "saves/profile-andrew/save.srm": "b",
                  "saves/profile-mike/save.srm": "c", "host-state-v1.txt": "d"}
        pair = "multiplayer-runs/source.urrun"
        after = {**before, pair: "e", pair + ".urmatch": "f",
                 "saves/profile-mike/save.srm": "g"}
        self.assertEqual(paired_archive_delta(before, after), pair)
        for invalid in ({k: v for k, v in after.items() if k != pair + ".urmatch"},
                        {**after, "runs/mike/old.urrun": "changed"},
                        {**after, "saves/profile-andrew/save.srm": "changed"},
                        {**after, "host-state-v1.txt": "changed"},
                        {**after, "multiplayer-runs/extra.urrun": "extra"}):
            with self.assertRaises(ValueError):
                paired_archive_delta(before, invalid)

    def test_short_paired_freeze_requires_ordered_navigation_and_stable_guest(self):
        # Native 48616419638, logs 16/18, modal receipt projection.
        opened = "UR_BALDOSA_RECORDS_FREEZE opened=1 frame=63\n"
        page = "UR_BALDOSA_MODERN_ROOT records_page=2p\n"
        first = "UR_BALDOSA_MODERN_ROOT records_page=1p\n"
        back = "UR_BALDOSA_MODERN_ROOT records_closed=1\n"
        closed = ("UR_BALDOSA_RECORDS_FREEZE closed=1 frame=63 ticks=3 "
                  "paints=3 pages=2 wram_equal=1\n")
        log = first + opened + page + first + back + closed
        paired_records_freeze(log)
        for bad in (log.replace(opened, ""), log.replace(closed, ""),
                    log.replace("closed=1 frame=63", "closed=1 frame=64"),
                    log.replace("wram_equal=1", "wram_equal=0"),
                    log.replace("ticks=3", "ticks=2"),
                    log.replace("paints=3", "paints=2"),
                    log.replace("pages=2", "pages=1"),
                    log.replace(page, ""), opened + opened + page + first + back + closed,
                    closed + opened + page + first + back,
                    page + opened + first + back + closed,
                    opened + page + back + first + closed,
                    log + "UR_BALDOSA_RECORDS_FREEZE fault=changed\n"):
            with self.assertRaises(ValueError):
                paired_records_freeze(bad)

    def test_invalid_pair_is_only_a_copy_with_truncated_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            user = root / "user"
            archive = user / "multiplayer-runs"
            archive.mkdir(parents=True)
            evidence = root / "evidence"
            evidence.mkdir()
            pair = "multiplayer-runs/001-source.urrun"
            (user / pair).write_bytes(b"genuine-run")
            (user / (pair + ".urmatch")).write_bytes(b"genuine-sidecar")
            before = snapshot(user)
            receipt = inject_invalid_pair(user, pair, evidence)
            self.assertEqual(receipt["original"], before)
            self.assertEqual((evidence / "invalid.urrun").read_bytes(), b"genuine-run")
            self.assertEqual((evidence / "invalid.urrun.urmatch").read_bytes(), b"genuine")
            self.assertEqual(snapshot(user), {**before, **receipt["added"]})
            with self.assertRaises(FileExistsError):
                inject_invalid_pair(user, pair, evidence)
            self.assertEqual(snapshot(user), {**before, **receipt["added"]})

    def test_corrupt_optional_ghost_preserves_run_and_restores_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            user = root / "user"
            (user / "runs/mike").mkdir(parents=True)
            evidence = root / "evidence"
            evidence.mkdir()
            run = "runs/mike/001.urrun"
            (user / run).write_bytes(b"genuine-run")
            ghost = user / (run + ".urghost")
            ghost.write_bytes(b"healthy-trace")
            before = snapshot(user)
            with corrupt_optional_ghost(user, run, evidence) as receipt:
                self.assertEqual((user / run).read_bytes(), b"genuine-run")
                self.assertEqual(ghost.read_bytes(), b"health")
                self.assertEqual(snapshot(user), {**before, run + ".urghost": digest(b"health")})
                self.assertEqual(receipt["healthy_ghost_sha256"], before[run + ".urghost"])
            self.assertEqual(snapshot(user), before)
            self.assertEqual((evidence / "single-source.urrun").read_bytes(), b"genuine-run")
            self.assertEqual((evidence / "single-source.urrun.urghost").read_bytes(), b"healthy-trace")
            self.assertEqual((evidence / "single-corrupt.urrun.urghost").read_bytes(), b"health")
            second = root / "second"
            second.mkdir()
            with self.assertRaisesRegex(ValueError, "Replay rewrote"):
                with corrupt_optional_ghost(user, run, second):
                    ghost.write_bytes(b"unauthorized-repair")
            self.assertEqual(snapshot(user), before)

    def test_paired_detail_requires_source_outcome_for_each_participant(self):
        result = {"winner": 1, "p1_hundredths": 2876, "p2_hundredths": 60000}
        mike = "UR_BALDOSA_MODERN_ROOT records_last_2p=LAST 01 WIN 00:28.76 source=historical_paired_archive\n"
        andrew = mike.replace("WIN 00:28.76", "LOSS DNF")
        paired_records_detail(mike, result, "mike")
        paired_records_detail(andrew, result, "andrew")
        for bad in (andrew, mike + mike, mike.replace("28.76", "28.75"),
                    mike.replace("LAST 01", "LAST 02"), ""):
            with self.assertRaises(ValueError):
                paired_records_detail(bad, result, "mike")
        draw = {"winner": 0, "p1_hundredths": 2798, "p2_hundredths": 2798}
        tied = mike.replace("WIN 00:28.76", "DRAW 00:27.98")
        paired_records_detail(tied, draw, "mike")
        paired_records_detail(tied, draw, "andrew")

    def test_ci_seed_exercises_two_round_trips(self):
        plan, modes = plan_actions(20261209)
        self.assertEqual(plan.count("switch-andrew"), 3)
        self.assertEqual(plan.count("switch-mike"), 3)
        self.assertEqual(len(modes), 6)
        self.assertGreater(plan.index("invalid-join"), plan.index("switch-mike"))


if __name__ == "__main__":
    unittest.main()
