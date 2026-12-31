#!/usr/bin/env python3
"""ROM-free negative path contracts for the two-native-created-player journey.

Synthetic log strings test the witness parser only, never confer release or
source execution proof. Windows job must run the real executable to pass.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import baldosa_native_player_created_2p_records_probe as flow
from baldosa_native_2p_records_probe import (
    source_match_published, source_paired_records_reopened,
)


def played() -> str:
    return (
        "UR_BALDOSA_NATIVE_PROFILE APPLIED profile=mike root=saves/profile-mike\n"
        "UR_BALDOSA_MODERN_ROOT join_opened=1 players=2\n"
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=1\n"
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=2\n"
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d\n"
        "UR_BALDOSA_NATIVE_MATCH CAPTURED=1 profile1=mike "
        "profile2=martin course=course:01 frames=40000 path=pair.urrun\n"
        "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-2p "
        "race_host=1900 result_host=39700 riders=0,2 "
        "hundredths=2900,60000 winner=1 "
        "input_frames=37799 input_runs=6 published=1\n"
    )


def records(profile: str) -> str:
    return (
        f"UR_BALDOSA_NATIVE_PROFILE APPLIED profile={profile} "
        f"root=saves/profile-{profile}\n"
        "UR_BALDOSA_MODERN_ROOT records_page=1p\n"
        "UR_BALDOSA_MODERN_ROOT records_opened=1 "
        "profile=selected validated=0 unavailable=0\n"
        "UR_BALDOSA_MODERN_ROOT matches_readonly=1 paired=1 "
        "unavailable=0 selected=1\n"
        "UR_BALDOSA_MODERN_ROOT records_page=2p\n"
        "UR_BALDOSA_MODERN_ROOT records_last_2p=LAST 01 WIN 00:29.00 "
        "source=historical_paired_archive\n"
        "UR_BALDOSA_MODERN_ROOT records_page=1p\n"
        "UR_BALDOSA_MODERN_ROOT records_closed=1\n"
    )


class NativePlayerCreated2PJourneyUnit(unittest.TestCase):
    def test_martin_ui_creator_reuses_exact_original_stock_picker_and_drive(self):
        script = flow.source_martin_match_script()
        self.assertEqual(script, flow.source_match_script())
        self.assertIn("press p2:down 2\nwait 30\n", script)
        self.assertIn("until16 0053 == 8610", script)
        self.assertIn("until 0E1F != 00", script)
        self.assertTrue(script.endswith("dump after-source-2p-drive\nquit\n"))
        self.assertNotIn("write ", script.lower())

    def test_named_vs_stock_quit_uses_source_controls(self):
        script = flow.source_named_vs_quit_script()
        self.assertIn("turbo off\npress right 180\nturbo on\n", script)
        self.assertEqual(script.count("press right+b 24\n"), 45)
        drive = script.split("turbo off\npress right 180\nturbo on\n", 1)[1]
        drive = drive.split("until 009F == F9 600\n", 1)[0]
        # Pinned TickScript emits one neutral frame after each press.
        self.assertEqual(sum(int(line.split()[-1]) + 1
                             for line in drive.splitlines()), 2250)
        self.assertIn("until 009F == F9 600", script)
        self.assertIn("until 009F == D3 600", script)
        self.assertIn("until 009F == 3F 600", script)
        quit_route = script.split("until 009F == 5A 600\n", 1)[1]
        self.assertEqual(quit_route.count("press p2:down 2\n"), 4)
        self.assertIn("turbo off\npress p2:a 2\n", quit_route)
        self.assertNotIn("write ", script.lower())

    def test_named_vs_requires_fresh_distinct_seats_after_cancel(self):
        root = "UR_BALDOSA_MODERN_ROOT "
        log = "\n".join((
            root + "join_opened=1 players=2",
            root + "join_confirmed seat=1",
            root + "join_closed=1",
            "UR_BALDOSA_NAMED_VS cancelled=1",
            root + "join_opened=1 players=2",
            "UR_BALDOSA_NAMED_VS reopened_match=1 fresh_seats=1",
            root + "join_confirmed seat=1",
            "UR_BALDOSA_NAMED_VS distinct_seats=1 p1_only=1",
            root + "join_confirmed seat=2",
            root + "stock_requested players=2",
            root + "vs_requested=1",
            root + "stock_entered players=2 menu=3e",
            "UR_BALDOSA_NAMED_VS live_back_pressed=1",
            "UR_BALDOSA_NAMED_VS live_back_dispatched=1 reopened=0",
            "UR_BALDOSA_NAMED_VS live_back_released=1",
            "UR_BALDOSA_NAMED_VS live_back_denied=1 still_vs=1",
            "UR_BALDOSA_NAMED_VS stock_main_settled=1 authority_revoked=1",
            root + "reopened=1 menu=d7 guest_writes=0",
            root + "reopened_painted=1 renderer=shared",
            root + "join_opened=1 players=2",
            "UR_BALDOSA_NAMED_VS fresh_join_after_stock_quit=1",
            root + "join_closed=1",
            "UR_BALDOSA_NAMED_VS fresh_join_closed=1",
        )) + "\n"
        flow.verify_named_vs_join(log)
        for bad in (
            log.replace("menu=3e", "menu=3d"),
            log.replace("fresh_seats=1", "fresh_seats=0"),
            log.replace("seat=2", "seat=1"),
            log.replace(root + "join_closed=1\n", ""),
            log + root + "stock_requested players=2\n",
            log.replace("live_back_dispatched=1", "live_back_dispatched=0"),
            log.replace("still_vs=1", "still_vs=0"),
            log.replace("authority_revoked=1", "authority_revoked=0"),
            log.replace(root + "reopened_painted=1 renderer=shared\n", ""),
            log.replace("fresh_join_after_stock_quit=1", "fresh_join_after_stock_quit=0"),
            log.replace("UR_BALDOSA_NAMED_VS live_back_pressed=1\n", ""),
            log.replace("UR_BALDOSA_NAMED_VS live_back_dispatched=1 reopened=0\n", ""),
            log.replace("UR_BALDOSA_NAMED_VS live_back_released=1\n", ""),
            log.replace("live_back_released=1", "live_back_released=0"),
            log + root + "reopened=1 menu=d7 guest_writes=0\n",
            log + "UR_BALDOSA_NATIVE_MATCH CAPTURED=1\n",
            log + "UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=0\n",
        ):
            with self.assertRaises(ValueError):
                flow.verify_named_vs_join(bad)

    def test_legacy_anonymous_bootstrap_is_never_named_save_authority(self):
        with tempfile.TemporaryDirectory() as directory:
            user = Path(directory)
            anon = user / "saves" / "save.srm"
            self.assertIsNone(flow.anonymous_bootstrap_sram(user))
            flow.require_legacy_untouched(user, None)
            anon.parent.mkdir()
            original = bytes(range(256)) * 32
            anon.write_bytes(original)
            flow.require_legacy_untouched(user, original)
            with self.assertRaisesRegex(ValueError, "after bootstrap"):
                flow.require_legacy_untouched(user, None)
            anon.write_bytes(bytes(8192))
            with self.assertRaisesRegex(ValueError, "after bootstrap"):
                flow.require_legacy_untouched(user, original)
            anon.write_bytes(b"short")
            with self.assertRaisesRegex(ValueError, "8192"):
                flow.require_legacy_untouched(user, original)
            anon.unlink()
            anon.symlink_to(user / "private-save.srm")
            with self.assertRaisesRegex(ValueError, "symlink"):
                flow.require_legacy_untouched(user, original)

    def test_real_native_gamepad_dispatch_creates_both_stock_identities(self):
        valid_p1 = (
            "UR_BALDOSA_MODERN_ROOT synthetic_profile_gamepad "
            "mode=8 button=X\n"
            "UR_BALDOSA_MODERN_ROOT synthetic_profile_gamepad "
            "mode=8 button=A\n"
        )
        valid_p2 = (
            "UR_BALDOSA_MODERN_ROOT synthetic_profile_gamepad "
            "mode=9 button=X\n"
            "UR_BALDOSA_MODERN_ROOT synthetic_profile_gamepad "
            "mode=9 button=DPAD_DOWN\n"
            "UR_BALDOSA_MODERN_ROOT synthetic_profile_gamepad "
            "mode=9 button=A\n"
        )
        flow.require_native_profile_gamepad(valid_p1, mode="8")
        flow.require_native_profile_gamepad(valid_p2, mode="9")
        for bad, mode in (
            (valid_p1.replace("button=A", "button=X"), "8"),
            (valid_p1 + valid_p1, "8"),
            (valid_p1.replace("mode=8", "mode=9"), "8"),
            (valid_p1[::-1], "8"),
            (valid_p2.replace("mode=9 button=DPAD_DOWN\n", ""), "9"),
            (valid_p2.replace("button=DPAD_DOWN", "button=DPAD_UP"), "9"),
            (valid_p2.replace("button=A", "button=START"), "9"),
            (valid_p2 + valid_p2, "9"),
            (valid_p2.replace("button=X", "button=A"), "9"),
            (valid_p1, "9"),
        ):
            with self.subTest(mode=mode, log=bad[-90:]), self.assertRaises(
                    ValueError):
                flow.require_native_profile_gamepad(bad, mode=mode)
        with self.assertRaises(ValueError):
            flow.require_native_profile_gamepad(valid_p1, mode="4")
        producer = (ROOT / "tools/baldosa_native_player_created_2p_records_probe.py"
                    ).read_text(encoding="utf-8")
        root = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        self.assertIn('"first_P1_mike", "8"', producer)
        self.assertIn('"named_P1_adds_P2", "9"', producer)
        self.assertIn('std::strcmp(opt, "8") == 0', root)
        self.assertIn('std::strcmp(opt, "9") == 0', root)
        self.assertIn("kGamepadBtn_DpadDown", root)
        self.assertIn("ur_baldosa_modern_root_gamepad(0, button, 1)", root)
        self.assertNotIn("RtlWriteSram(", root)

    def test_second_preset_changed_through_real_root_modal_not_fixture(self):
        from baldosa_native_second_racer_probe import require_p2_creation
        receipt = (
            "UR_BALDOSA_NATIVE_PROFILE APPLIED profile=mike "
            "root=saves/profile-mike\n"
            "UR_BALDOSA_MODERN_ROOT opened=1\n"
            "UR_BALDOSA_MODERN_ROOT second_racer_opened=1 preset=1 "
            "activation=next_process\n"
            "UR_BALDOSA_MODERN_ROOT second_racer_preset=2\n"
            "UR_BALDOSA_NATIVE_SECOND_RACER status=0 preset=2 "
            "id=martin activation=next_process\n"
            "UR_BALDOSA_MODERN_ROOT second_racer_created=1 "
            "activation=next_process\n"
        )
        require_p2_creation(receipt, preset=2)
        for bad in (
            receipt.replace("second_racer_preset=2", "second_racer_preset=3"),
            receipt.replace("id=martin", "id=andrew"),
            receipt.replace("status=0", "status=3"),
            receipt.replace("profile=mike", "profile=martin"),
            receipt + receipt,
        ):
            with self.subTest(log=bad[-90:]), self.assertRaises(ValueError):
                require_p2_creation(bad, preset=2)
        root = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text()
        self.assertIn("UR_BALDOSA_SECOND_RACER_TEST_PRESET", root)
        self.assertIn("source_martin && frame == 61 ? SDLK_DOWN", root)

    def test_player_pair_requires_source_settled_result_not_fixture(self):
        args = dict(p1_profile="mike", p2_profile="martin",
                    p1_rider=0, p2_rider=2)
        self.assertEqual(
            source_match_published(played(), **args)["source_result_host"],
            39700)
        for bad in (
            played().replace("riders=0,2", "riders=0,1"),
            played().replace("profile2=martin", "profile2=mike"),
            played().replace("published=1", "published=0"),
            played().replace("course=course:01", "course=course:02"),
            played().replace("join_confirmed seat=2", "join_confirmed seat=1"),
            played() + played(),
        ):
            with self.subTest(log=bad[-90:]), self.assertRaises(ValueError):
                source_match_published(bad, **args)

    def test_each_player_must_reopen_exactly_one_readonly_pair(self):
        for identity in ("mike", "martin"):
            source_paired_records_reopened(
                records(identity), selected_profile=identity)
            for bad in (
                records(identity).replace("paired=1", "paired=0"),
                records(identity).replace("selected=1", "selected=0"),
                records(identity) + records(identity),
                records(identity) + "UR_BALDOSA_NATIVE_MATCH CAPTURED=1\n",
            ):
                with self.subTest(identity=identity, log=bad[-80:]):
                    with self.assertRaises(ValueError):
                        source_paired_records_reopened(
                            bad, selected_profile=identity)

    def test_existing_product_store_remains_sole_next_boot_authority(self):
        fixture = (ROOT / "tools/baldosa_modern_profile_native_fixture.cpp"
                   ).read_text(encoding="utf-8")
        probe = (ROOT / "tools/baldosa_native_player_created_2p_records_probe.py"
                 ).read_text(encoding="utf-8")
        self.assertIn("select_baldosa_existing_profile_for_next_boot", fixture)
        self.assertIn('"--select-existing-next-boot"', fixture)
        self.assertNotIn("--add-second-keep-first", probe)
        self.assertNotIn("--seed-readonly-records", probe)
        self.assertNotIn("--seed-readonly-2p", probe)
        self.assertIn("native_existing_p1_profile_selector_UI_proved", probe)
        self.assertIn('require_switch(ui_switch, P1, P2)', probe)
        self.assertIn('"mike_ui_selects_martin", "7"', probe)
        self.assertIn('synthetic_p1_switch_gamepad=', probe)
        root = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text()
        self.assertIn('std::strcmp(opt, "7") == 0', root)
        self.assertIn('ur_baldosa_modern_root_gamepad(0, button, 1)', root)
        self.assertIn('kGamepadBtn_X', root)
        self.assertIn('kGamepadBtn_B', root)
        self.assertNotIn('subprocess.run(', probe)
        self.assertNotIn('"--select-existing-next-boot"', probe)


if __name__ == "__main__":
    unittest.main()
