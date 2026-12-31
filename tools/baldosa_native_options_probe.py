#!/usr/bin/env python3
"""Actual native Modern OPTIONS: controller journey, persistence, damage.

Real native game processes drive the production P1 semantic gamepad handler
(Down x4, A, LEFT/RIGHT, B). Checked claims, each from a fresh process:

1. Display, VSync and Volume change live, are saved (options-v1.txt through
   the existing typed HostSettings codec; config.ini [Sound] Volume), and the
   racer selector host-state-v1.txt is never created or touched by Options.
2. A new process restores them before its window exists, DEFAULTS restores
   all three, and a further process boots the defaults.
3. A damaged options-v1.txt is reported, not forced onto the host, kept aside
   as .damaged on the first explicit change, and the game still starts.
4. A fifth cold process reopens the newly written file under a non-ACP Unicode
   user root without altering the preserved damaged bytes.

Semantic pad edges, not physical-controller acceptance; no release credit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

from baldosa_native_first_racer_probe import run_game
from baldosa_windows_native_pause_route import USA_SHA256, sha256

IDLE = "turbo on\nwait 600\nquit\n"
LINE = re.compile(
    r"UR_BALDOSA_MODERN_ROOT (options_[a-z_]+) row=(\w+) display=(\w+) "
    r"vsync=(\w+) volume=(\d+) status=(.*?) help=(\d) load=(\w+)")


def events(log: str) -> list[tuple[str, ...]]:
    return [m.groups() for m in LINE.finditer(log)]


def require(log: str, event: str, **expected: str) -> None:
    keys = ("event", "row", "display", "vsync", "volume", "status",
            "help", "load")
    for found in events(log):
        row = dict(zip(keys, found))
        if row["event"] == event and all(
                row[k] == v for k, v in expected.items()):
            return
    raise ValueError(f"Missing native Options event {event} {expected}; "
                     f"saw {events(log)[-6:]}")


def gamepad_count(log: str) -> int:
    return log.count("UR_BALDOSA_MODERN_ROOT options_gamepad frame=")


def verify_pad_pages(log: str, *, extended: bool = False) -> None:
    pages = re.findall(r"(?m)^UR_BALDOSA_OPTIONS_PAD page=(\d+) seat=(\d+) first=([^\r\n]+)$", log)
    expected_pages = [str(i) for i in range(1, 7 if extended else 5)]
    if [page for page, _, _ in pages] != expected_pages:
        raise ValueError(f"Unexpected native Controls page journey: {pages}")
    if pages[0] != ("1", "1", "SOUTH:SNES A") or pages[3] != ("4", "2", "SOUTH:SNES X"):
        raise ValueError(f"Native Controls did not expose the distinct configured seat maps: {pages}")


def verify_keyboard_pages(log: str) -> None:
    pages = re.findall(
        r"(?m)^UR_BALDOSA_OPTIONS_KEYS page=(\d+) seat=(\d+) first=([^\r\n]+?) last=([^\r\n]+)$", log)
    expected = [("7", "1", "A: ", "R: "), ("8", "1", "START: ", "RIGHT: "),
                ("9", "2", "A: ", "R: "), ("10", "2", "START: ", "RIGHT: ")]
    if len(pages) != len(expected) or any(
            (page, seat) != (want_page, want_seat)
            or not first.startswith(first_label) or not first[len(first_label):].strip()
            or not last.startswith(last_label) or not last[len(last_label):].strip()
            for (page, seat, first, last), (want_page, want_seat, first_label, last_label)
            in zip(pages, expected)):
        raise ValueError(f"Missing live keyboard readback pages: {pages}")


def verify_pad_swap(swap: str, cold: str) -> None:
    prefix = "UR_BALDOSA_OPTIONS_PAD_SWAP "
    lines = [line for line in swap.splitlines() if line.startswith(prefix)]
    expected = [
        prefix + "seat=1 result=MAPPING SAVED south=SNES B east=SNES A",
        prefix + "seat=2 result=MAPPING SAVED south=SNES A east=SNES X",
    ]
    if lines != expected or swap.count("UR_BALDOSA_OPTIONS_PAD_SWAP_CANCELLED") != 1:
        raise ValueError(f"Native pad confirmation/cancel/reload failed: {lines}")
    pages = re.findall(r"(?m)^UR_BALDOSA_OPTIONS_PAD page=(\d+) seat=(\d+) first=([^\r\n]+)$", cold)
    if (len(pages) != 4 or [page for page, _, _ in pages] != ["1", "2", "3", "4"]
            or pages[0] != ("1", "1", "SOUTH:SNES B")
            or pages[3] != ("4", "2", "SOUTH:SNES A")
            or prefix in cold):
        raise ValueError(f"Cold process did not load independently saved pad maps: {pages}")


def verify_default_pad_swap(before: str, swap: str, cold: str) -> None:
    def south_pages(log: str) -> list[str]:
        pages = re.findall(
            r"(?m)^UR_BALDOSA_OPTIONS_PAD page=(\d+) seat=(\d+) first=([^\r\n]+)$", log)
        if ([p for p, _, _ in pages] != ["1", "2", "3", "4"]
                or [s for _, s, _ in pages] != ["1", "1", "1", "2"]):
            raise ValueError(f"Unexpected implicit Controls journey: {pages}")
        return [pages[0][2], pages[3][2]]

    initial = south_pages(before)
    opposite = {"SOUTH:SNES A": "SOUTH:SNES B", "SOUTH:SNES B": "SOUTH:SNES A"}
    if any(value not in opposite for value in initial):
        raise ValueError(f"Unexpected implicit default South assignments: {initial}")
    wanted = [opposite[value] for value in initial]
    prefix = "UR_BALDOSA_OPTIONS_PAD_SWAP "
    expected = [
        prefix + f"seat={seat} result=MAPPING SAVED south={new[6:]} east={old[6:]}"
        for seat, (old, new) in enumerate(zip(initial, wanted), 1)
    ]
    if ([line for line in swap.splitlines() if line.startswith(prefix)] != expected
            or swap.count("UR_BALDOSA_OPTIONS_PAD_SWAP_CANCELLED") != 1):
        raise ValueError("Implicit generated config swaps did not succeed")
    if south_pages(cold) != wanted:
        raise ValueError("Implicit generated config did not survive cold boot")
    if prefix in before or prefix in cold:
        raise ValueError("Implicit inspection unexpectedly executed a swap")


def config_volume(work: Path) -> int:
    match = re.search(r"(?m)^Volume\s*=\s*(\d+)\s*$",
                      (work / "config.ini").read_text(encoding="utf-8"))
    if not match:
        raise ValueError("Framework config.ini did not record Volume")
    return int(match.group(1))


def settings_of(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key] = value
    return out


def digest(path: Path):
    """Bounded receipt for one small settings file: size and SHA-256 only."""
    if not path.is_file() or path.is_symlink():
        return None
    data = path.read_bytes()
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def options_probe_user_root(out: Path) -> Path:
    """Exercise the real Win32 user-root seam beyond the active ANSI codepage."""
    return out / "Fresh Options User 漢字"


def verify_post_quarantine_cold_reopen(
        log: str, options: Path, saved: bytes, damaged_bytes: bytes) -> None:
    """A second process must reload the fresh state without touching either file."""
    require(log, "options_boot", display="BORDERLESS", vsync="ADAPTIVE",
            volume="100", load="loaded")
    if not options.is_file() or options.read_bytes() != saved:
        raise ValueError("Cold Options reopen altered fresh saved bytes")
    damaged = Path(str(options) + ".damaged")
    if not damaged.is_file() or damaged.read_bytes() != damaged_bytes:
        raise ValueError("Cold Options reopen altered quarantined bytes")


def verify_practice_wide_draw(log: str, *, wide: bool) -> None:
    from baldosa_native_practice_probe import require_native_practice_source
    require_native_practice_source(log)
    verify_gameplay_wide_draw(log, mode=1, wide=wide)


def verify_two_player_wide_draw(log: str, *, wide: bool) -> None:
    from baldosa_windows_native_pause_route import verify_native_modern_root_log
    verify_native_modern_root_log(log, players=2)
    # Only accept the actual race draw after the acknowledged stock handoff.
    handoff = "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d"
    verify_gameplay_wide_draw(log[log.index(handoff):], mode=2, wide=wide)


def verify_vs_wide_draw(log: str, *, wide: bool) -> None:
    """Require the actual anonymous VS route, consent and classified draw."""
    prefix = "UR_BALDOSA_MODERN_ROOT "
    stages = (
        "opened=1",
        "painted=1 destinations=5 renderer=shared",
        "selected=2",
        "unbound_2p_warning_open=1",
        "unbound_2p_consented=1",
        "stock_requested players=2",
        "vs_requested=1",
        "stock_entered players=2 menu=3e",
    )
    lines = log.splitlines()
    positions = []
    for stage in stages:
        marker = prefix + stage
        if lines.count(marker) != 1:
            raise ValueError(f"Native VS route missing/duplicate: {marker}")
        positions.append(lines.index(marker))
    if positions != sorted(positions) or any(
            line.startswith(prefix + "stock_rejected=") or
            (line.startswith(prefix + "stock_entered ") and
             line != prefix + stages[-1])
            for line in lines):
        raise ValueError("Native VS route aborted, substituted or out of order")
    after = "\n".join(lines[positions[-1] + 1:])
    verify_gameplay_wide_draw(after, mode=3, wide=wide)
    verify_wide_margin_rgb(after, mode=3, wide=wide)


def verify_gameplay_wide_draw(log: str, *, mode: int, wide: bool) -> None:
    draws = re.findall(
        r"(?m)^UR_BALDOSA_WIDE_DRAW mode=(\d+) raster=(\d+)x224 prepared=([01])$", log)
    if not draws or any((width == "342") != (prepared == "1")
                        for _, width, prepared in draws):
        raise ValueError("Missing or inconsistent ordinary gameplay draw witness")
    if wide:
        if (str(mode), "342", "1") not in draws or any(
                drawn_mode != str(mode) for drawn_mode, width, _ in draws
                if width == "342"):
            raise ValueError(f"Cold 16:9 mode {mode} lacks correctly classified expanded gameplay")
    elif (str(mode), "256", "0") not in draws or any(
            width != "256" for _, width, _ in draws):
        raise ValueError(f"Original mode {mode} did not retain fixed gameplay geometry")


def verify_wide_margin_rgb(log: str, *, mode: int, wide: bool) -> None:
    """Require actual horizontal RGB variation, not a reported raster size."""
    prefix = "UR_BALDOSA_WIDE_MARGIN_RGB "
    matches = re.findall(
        r"(?m)^UR_BALDOSA_WIDE_MARGIN_RGB mode=(\d+) top_left=(\d+) "
        r"top_right=(\d+) bottom_left=(\d+) bottom_right=(\d+)$", log)
    if log.count(prefix) != len(matches):
        raise ValueError("Malformed native wide margin receipt")
    if not wide:
        if matches:
            raise ValueError("Original gameplay unexpectedly produced wide margins")
        return
    if len(matches) != 1 or int(matches[0][0]) != mode:
        raise ValueError("Missing, duplicate or wrong-mode native margin receipt")
    tl, tr, bl, br = map(int, matches[0][1:])
    # Each half contains 112 rows of 42 adjacent pixel pairs per side.
    if any(n > 112 * 42 for n in (tl, tr, bl, br)):
        raise ValueError("Impossible native margin transition count")
    if not (tl + bl and tr + br) or (mode != 1 and not all((tl, tr, bl, br))):
        raise ValueError("Native wide margins are flat or edge-replicated")


def verify_wide_pause(log: str) -> None:
    patterns = [
        r"UR_BALDOSA_NATIVE_PAUSE ARMED guest=(\d+) live_race=1 modern_session=1 physical_sdl=1",
        r"UR_BALDOSA_NATIVE_PAUSE PANEL_RENDERED=1 pixels=684x448 renderer=shared guest_steps=0",
        r"UR_BALDOSA_WIDE_PAUSE_RGB raster=684x448 paints=23 four_nonflat_bands=1 overlay_unchanged=1 frozen_unchanged=1",
        r"UR_BALDOSA_NATIVE_PAUSE FROZEN_PRESENT guest=(\d+) present_count=(\d+) no_guest_steps=1",
        r"UR_BALDOSA_NATIVE_PAUSE RELEASED guest=(\d+) frozen_pumps=24 physical_sdl=1",
        r"UR_BALDOSA_NATIVE_PAUSE RESUMED previous_guest=(\d+) new_guest=(\d+) frozen_pumps=24",
    ]
    matches = [list(re.finditer(r"(?m)^" + p + "$", log)) for p in patterns]
    if any(len(m) != 1 for m in matches):
        raise ValueError("Missing or duplicate native wide pause evidence")
    armed, panel, rgb, frozen, release, resume = [m[0] for m in matches]
    if not armed.start() < panel.start() < rgb.start() < frozen.start() < release.start() < resume.start():
        raise ValueError("Unordered native wide pause evidence")
    frame = int(armed[1])
    if (int(frozen[1]) != frame or int(frozen[2]) < 23 or
            int(release[1]) != frame or int(resume[1]) != frame or
            int(resume[2]) != frame + 1 or "FAIL=" in log):
        raise ValueError("Native wide pause did not preserve and resume the guest")
    viewports = re.findall(
        r"(?m)^UR_BALDOSA_WIDE_PAUSE_VIEWPORT source=(342x224|684x448) "
        r"drawable=(\d+)x(\d+) rect=(\d+),(\d+),(\d+),(\d+)$", log)
    if (len(viewports) != 2 or [v[0] for v in viewports] != ["342x224", "684x448"] or
            viewports[0][1:] != viewports[1][1:]):
        raise ValueError("Native wide pause changed calibrated viewport")
    dw, dh, x, y, w, h = map(int, viewports[0][1:])
    if not (0 < w <= dw and 0 < h <= dh and x + w <= dw and y + h <= dh):
        raise ValueError("Invalid native wide pause viewport")


def run_wide_practice(exe: Path, rom: Path, out: Path, *,
                      timeout: int, video: str) -> dict:
    # Independent fresh Original control and player-selected 16:9, then a
    # second real process with the latter's unmodified typed Options bytes.
    route = ("turbo on\nuntil16 0053 == F60C\nwait 900\n"
             "until16 0053 == 8610\nuntil 0E1F != 00\nwait 180\nquit\n")
    from baldosa_windows_native_pause_route import native_modern_race_entry_script
    two_player_route = native_modern_race_entry_script(2)
    end = "dump go\nquit\n"
    if not two_player_route.endswith(end):
        raise ValueError("Existing native 2P root-to-GO route changed")
    two_player_route = two_player_route[:-len(end)] + "dump go\nwait 180\nquit\n"
    # The pinned stock VS route has the same post-Main rider/tour/track
    # confirmations as 2P. Use its actual two-seat movement after GO.
    vs_route = two_player_route.replace(
        "dump go\nwait 180\nquit\n", "dump go\npress right+p2:right 180\nquit\n")
    out.mkdir()
    for wide in (False, True):
        user = out / ("wide-user" if wide else "original-user")
        user.mkdir()
        work = out / ("wide-game" if wide else "original-game")
        work.mkdir()
        options = user / "options-v1.txt"
        if wide:
            saved = run_game_with_config(
                exe, rom, user, work, "48", video, timeout,
                volume=100, wide_save=True)
            require(saved, "options_adjusted", row="WIDESCREEN", status="SAVED")
            if settings_of(options).get("widescreen") != "16x9":
                raise ValueError("Real Options did not save 16:9")
            before = options.read_bytes()
            (work / "log.txt").rename(work / "save-log.txt")
        log = run_game_with_config(
            exe, rom, user, work, "11", video, timeout,
            volume=100, reuse_config=wide, script=route, wide_draw=True)
        verify_practice_wide_draw(log, wide=wide)
        verify_wide_margin_rgb(log, mode=1, wide=wide)
        if wide and options.read_bytes() != before:
            raise ValueError("Cold 16:9 Practice rewrote the saved Options bytes")
        # Cold independent 2P process using the same actual player preference.
        # Preserve the proven anonymous stock 2P root and GO route.
        two_player_work = out / ("wide-2p-game" if wide else "original-2p-game")
        two_player_work.mkdir()
        options_before = options.read_bytes() if options.exists() else None
        two_player_log = run_game_with_config(
            exe, rom, user, two_player_work, "2", video, timeout,
            volume=100, script=two_player_route, wide_draw=True,
            wide_pause=wide, profile_select=False)
        verify_two_player_wide_draw(two_player_log, wide=wide)
        verify_wide_margin_rgb(two_player_log, mode=2, wide=wide)
        if wide:
            verify_wide_pause(two_player_log)
        if (options.read_bytes() if options.exists() else None) != options_before:
            raise ValueError("Cold 2P gameplay rewrote the saved Options bytes")
        # Separate cold VS process; the Modern semantic pad must select VS,
        # and the source-owned setup script must reach active VS gameplay.
        vs_work = out / ("wide-vs-game" if wide else "original-vs-game")
        vs_work.mkdir()
        vs_log = run_game_with_config(
            exe, rom, user, vs_work, "54", video, timeout,
            volume=100, script=vs_route, wide_draw=True,
            profile_select=False)
        verify_vs_wide_draw(vs_log, wide=wide)
        if (options.read_bytes() if options.exists() else None) != options_before:
            raise ValueError("Cold VS gameplay rewrote the saved Options bytes")
    return {"original_1p_draw": True, "cold_16x9_1p_draw": True,
            "original_vs_draw": True, "cold_16x9_vs_draw": True,
            "cold_16x9_vs_nonflat_rgb_margins_both_halves": True,
            "original_2p_draw": True, "cold_16x9_2p_draw": True,
            "cold_16x9_1p_nonflat_rgb_margins": True,
            "cold_16x9_2p_nonflat_rgb_margins_both_halves": True,
            "cold_16x9_2p_frozen_pause_margin_and_viewport": True,
            "physical_display_certified": False}


def run(exe: Path, rom: Path, out: Path, *, timeout: int, video: str) -> dict:
    for path in (exe, rom):
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing/redirected native Options runner input")
    if sha256(rom) != USA_SHA256:
        raise ValueError("Options probe requires the pinned USA retail ROM")
    out.mkdir(parents=True, exist_ok=False)
    user = options_probe_user_root(out)
    user.mkdir()
    options = user / "options-v1.txt"
    receipts: list[dict] = []

    def receipt(stage: str, work: Path | None = None) -> None:
        entry = {"stage": stage,
                 "options_v1": digest(options),
                 "options_v1_damaged": digest(Path(str(options) + ".damaged")),
                 "host_state_v1_present": (user / "host-state-v1.txt").exists()}
        if work is not None:
            ini = work / "config.ini"
            match = re.search(r"(?m)^Volume\s*=\s*(\d+)", ini.read_text(
                encoding="utf-8")) if ini.is_file() else None
            entry["config_ini_volume"] = int(match.group(1)) if match else None
        receipts.append(entry)

    receipt("before_game1")

    # Game 1: change all three through the real P1 pad handler.
    work1 = out / "game1_change"
    work1.mkdir()
    g1 = run_game_with_config(exe, rom, user, work1, "48", video, timeout,
                              volume=100, custom_pad_maps=True)
    require(g1, "options_boot", display="WINDOWED", vsync="ON",
            volume="100", load="missing")
    require(g1, "options_opened")
    require(g1, "options_adjusted", row="DISPLAY", display="BORDERLESS",
            status="SAVED", load="loaded")
    require(g1, "options_adjusted", row="VSYNC", vsync="ADAPTIVE",
            status="SAVED")
    require(g1, "options_adjusted", row="VOLUME", volume="90",
            status="SAVED")
    require(g1, "options_activated", row="CONTROLS", help="1")
    require(g1, "options_help_closed", help="0")
    require(g1, "options_closed")
    verify_pad_pages(g1, extended=True)
    verify_keyboard_pages(g1)
    if gamepad_count(g1) != 26:
        raise ValueError("Options route did not use the exact pad edges")
    if (user / "host-state-v1.txt").exists():
        raise ValueError("Options touched the racer selector file")
    saved = settings_of(options)
    if (saved.get("display_mode"), saved.get("vsync")) != (
            "borderless", "adaptive") or saved.get("profile") not in ("", None):
        raise ValueError(f"Unexpected persisted Options state: {saved}")
    if config_volume(work1) != 90:
        raise ValueError("Volume was not made durable in config.ini")
    receipt("after_game1_change", work1)

    # Game 2: restored before play; DEFAULTS restores all three.
    work2 = out / "game2_restore_defaults"
    work2.mkdir()
    g2 = run_game_with_config(exe, rom, user, work2, "13", video, timeout,
                              volume=90)
    require(g2, "options_boot", display="BORDERLESS", vsync="ADAPTIVE",
            volume="90", load="loaded")
    require(g2, "options_activated", row="DEFAULTS", display="WINDOWED",
            vsync="ON", volume="100", status="DEFAULTS RESTORED")
    saved = settings_of(options)
    if (saved["display_mode"], saved["vsync"]) != ("windowed", "on"):
        raise ValueError("DEFAULTS did not persist")
    if config_volume(work2) != 100:
        raise ValueError("DEFAULTS did not restore Volume")
    if "[Unrelated]\nVolume = 17" not in (work2 / "config.ini").read_text(encoding="utf-8"):
        raise ValueError("Options altered an unrelated config section")
    receipt("after_game2_restore_defaults", work2)

    # Game 3: defaults boot. Game 4: damaged file is reported and kept.
    g3 = run_game(exe, rom, user, out / "game3_defaults_boot", "0", IDLE,
                  video, timeout)
    require(g3, "options_boot", display="WINDOWED", vsync="ON",
            volume="100", load="loaded")
    receipt("after_game3_defaults_boot")
    damaged_bytes = b"UR-HOST-STATE/6\nthis is not valid\n"
    options.write_bytes(damaged_bytes)
    g4 = run_game(exe, rom, user, out / "game4_damaged", "12", IDLE,
                  video, timeout)
    require(g4, "options_boot", load="damaged")
    require(g4, "options_adjusted", row="DISPLAY",
            status="OLD FILE KEPT .damaged", load="loaded")
    if (user / "options-v1.txt.damaged").read_bytes() != damaged_bytes:
        raise ValueError("Damaged Options bytes were not preserved")
    if (settings_of(options).get("display_mode"),
            settings_of(options).get("vsync")) != ("borderless", "adaptive"):
        raise ValueError("Fresh Options file did not preserve pad-adjusted state after quarantine")
    receipt("after_game4_damaged_quarantine")

    # Game 4b: cold boot the same non-ACP root. A second process must load
    # the replacement and leave both the fresh and quarantined files intact.
    saved_after_quarantine = options.read_bytes()
    g4b = run_game(exe, rom, user, out / "game4b_cold_reopen", "0",
                   IDLE, video, timeout)
    verify_post_quarantine_cold_reopen(
        g4b, options, saved_after_quarantine, damaged_bytes)
    receipt("after_game4b_cold_reopen")

    # Game 5: a config.ini the OS will not let the game rewrite. The volume
    # change must be refused and rolled back, never shown as SAVED. Skipped
    # (and recorded) where the account can write read-only files anyway.
    probe_ini = out / "readonly_probe.ini"
    probe_ini.write_text("x", encoding="ascii")
    import stat
    probe_ini.chmod(stat.S_IREAD)
    try:
        with open(probe_ini, "ab"):
            enforced = False
    except OSError:
        enforced = True
    probe_ini.chmod(stat.S_IREAD | stat.S_IWRITE)
    if enforced:
        work5 = out / "game5_readonly_config"
        work5.mkdir()
        user5 = out / "Read Only Config User"
        user5.mkdir()
        g5 = run_game_with_config(exe, rom, user5, work5, "12", video,
                                  timeout, volume=100, read_only=True)
        require(g5, "options_adjusted", row="VOLUME", volume="100",
                status="NOT APPLIED")
        if "options_adjusted row=VOLUME" in g5 and re.search(
                r"row=VOLUME .*volume=90 status=SAVED", g5):
            raise ValueError("Unwritable config was reported as SAVED")
    # Two fresh processes over exactly the same framework config. The first
    # cancels one prompt, confirms P1 then P2; the second only inspects.
    swap_work = out / "game6_pad_swap"
    swap_work.mkdir()
    swap_user = out / "Pad Swap User"
    swap_user.mkdir()
    swap_log = run_game_with_config(
        exe, rom, swap_user, swap_work, "48", video, timeout,
        volume=100, custom_pad_maps=True, pad_swap_stage="swap")
    ini = swap_work / "config.ini"
    saved_pad_config = ini.read_bytes()
    expected_rows = (
        "Controls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,B,A,Y,X,L1,R1",
        "ControlsP2 = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A,X,B,Y,L1,R1",
    )
    text = ini.read_text(encoding="utf-8")
    if any(row not in text.splitlines() for row in expected_rows) or "[Unrelated]\nVolume = 17" not in text:
        raise ValueError("Pad swap did not preserve the expected config rows")
    (swap_work / "log.txt").rename(swap_work / "swap-log.txt")
    cold_log = run_game_with_config(
        exe, rom, swap_user, swap_work, "48", video, timeout,
        volume=100, reuse_config=True, pad_swap_stage="cold")
    verify_pad_swap(swap_log, cold_log)
    if ini.read_bytes() != saved_pad_config:
        raise ValueError("Cold pad inspection modified saved config bytes")
    if (swap_user / "host-state-v1.txt").exists():
        raise ValueError("Pad remapping modified racer selection")
    # Select a non-face binding with the direct physical-position picker.
    # South is now SNES B from the earlier swap; Back is Select.
    (swap_work / "log.txt").rename(swap_work / "cold-log.txt")
    pair_log = run_game_with_config(
        exe, rom, swap_user, swap_work, "48", video, timeout,
        volume=100, reuse_config=True, pad_swap_stage="pair")
    pair_marker = ("UR_BALDOSA_OPTIONS_PAD_PAIR seat=1 result=MAPPING SAVED "
                   "first=SOUTH:SELECT second=BACK:SNES B")
    busy_marker = ("UR_BALDOSA_OPTIONS_PAD_PAIR seat=1 result=CONFIG BUSY "
                   "first=SOUTH:SNES B second=BACK:SELECT")
    pair_lines = pair_log.splitlines()
    if (pair_lines.count("UR_BALDOSA_OPTIONS_PAD_INVALID source_blocked=1") != 1
            or pair_lines.count("UR_BALDOSA_OPTIONS_PAD_INVALID destination_blocked=1") != 1
            or pair_lines.count("UR_BALDOSA_OPTIONS_PAD_CAPTURE navigation=1 selection_only=1") != 1
            or pair_lines.count("UR_BALDOSA_OPTIONS_PAD_CAPTURE destination=EAST") != 1
            or pair_lines.count("UR_BALDOSA_OPTIONS_PAD_DIRECT destination=BACK") != 1
            or pair_lines.count(busy_marker) != 1 or pair_lines.count(pair_marker) != 1
            or pair_lines.index(busy_marker) >= pair_lines.index(pair_marker)):
        raise ValueError("Selected South/Back swap did not retain and retry the busy confirmation")
    pair_saved = ini.read_bytes()
    if pair_saved != saved_pad_config.replace(
            b"Controls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,B,A,Y,X,L1,R1",
            b"Controls = DpadUp,DpadDown,DpadLeft,DpadRight,A,Start,B,Back,Y,X,L1,R1"):
        raise ValueError("Selected swap changed unrelated config bytes")
    (swap_work / "log.txt").rename(swap_work / "pair-log.txt")
    pair_cold = run_game_with_config(
        exe, rom, swap_user, swap_work, "48", video, timeout,
        volume=100, reuse_config=True, pad_swap_stage="cold")
    if ("UR_BALDOSA_OPTIONS_PAD_READ seat=1 south=SELECT back=SNES B"
            not in pair_cold.splitlines() or ini.read_bytes() != pair_saved):
        raise ValueError("Selected swap did not survive cold readback")
    if (swap_user / "host-state-v1.txt").exists():
        raise ValueError("Selected remap modified racer selection")
    # Move an existing binding to unused L3, leaving South unbound.
    (swap_work / "log.txt").rename(swap_work / "pair-cold-log.txt")
    move_log = run_game_with_config(
        exe, rom, swap_user, swap_work, "48", video, timeout,
        volume=100, reuse_config=True, pad_swap_stage="move")
    move_marker = ("UR_BALDOSA_OPTIONS_PAD_PAIR seat=1 result=MAPPING SAVED "
                   "first=SOUTH:NONE second=L3:SELECT")
    if (move_log.splitlines().count("UR_BALDOSA_OPTIONS_PAD_DIRECT destination=L3") != 1
            or move_log.splitlines().count(move_marker) != 1):
        raise ValueError("Selected vacant L3 assignment did not apply")
    move_saved = ini.read_bytes()
    if move_saved != pair_saved.replace(
            b"Controls = DpadUp,DpadDown,DpadLeft,DpadRight,A,Start,B,Back,Y,X,L1,R1",
            b"Controls = DpadUp,DpadDown,DpadLeft,DpadRight,L3,Start,B,Back,Y,X,L1,R1"):
        raise ValueError("Vacant assignment changed unrelated config bytes")
    (swap_work / "log.txt").rename(swap_work / "move-log.txt")
    move_cold = run_game_with_config(
        exe, rom, swap_user, swap_work, "48", video, timeout,
        volume=100, reuse_config=True, pad_swap_stage="cold")
    if ("UR_BALDOSA_OPTIONS_PAD_VACANT_READ seat=1 south=NONE l3=SELECT"
            not in move_cold.splitlines() or ini.read_bytes() != move_saved):
        raise ValueError("Vacant assignment did not survive cold readback")
    if (swap_user / "host-state-v1.txt").exists():
        raise ValueError("Vacant assignment modified racer selection")
    # Do not seed config.ini: exercise the framework's normal implicit
    # generated config, then the identical production swap and cold readback.
    default_work = out / "game7_implicit_pad_swap"
    default_work.mkdir()
    default_user = out / "Implicit Pad User"
    default_user.mkdir()
    # The staged host honors SNESRECOMP_USER_DATA_DIR before implicit config
    # discovery, even when the executable and subprocess cwd are elsewhere.
    # The ordinary portable launcher uses this same mutable-root authority.
    default_ini = default_user / "config.ini"
    if default_ini.exists():
        raise ValueError("Implicit config journey was not a fresh launch")
    default_before = run_game_with_config(
        exe, rom, default_user, default_work, "48", video, timeout,
        volume=100, reuse_config=True, implicit_config=True,
        pad_swap_stage="cold")
    if not default_ini.is_file():
        raise ValueError("Implicit framework launch did not generate user-root config.ini: "
                         + default_before[-2000:])
    default_original = default_ini.read_bytes()
    (default_work / "log.txt").rename(default_work / "before-log.txt")
    default_swap = run_game_with_config(
        exe, rom, default_user, default_work, "48", video, timeout,
        volume=100, reuse_config=True, implicit_config=True,
        pad_swap_stage="swap")
    (default_work / "log.txt").rename(default_work / "swap-log.txt")
    default_saved = default_ini.read_bytes()
    if default_saved == default_original:
        raise ValueError("Implicit pad swaps did not change generated config bytes")
    default_cold = run_game_with_config(
        exe, rom, default_user, default_work, "48", video, timeout,
        volume=100, reuse_config=True, implicit_config=True,
        pad_swap_stage="cold")
    verify_default_pad_swap(default_before, default_swap, default_cold)
    if default_ini.read_bytes() != default_saved:
        raise ValueError("Implicit cold inspection changed the saved config")
    if (default_work / "config.ini").exists():
        raise ValueError("Implicit config leaked into subprocess cwd")
    if (default_user / "host-state-v1.txt").exists():
        raise ValueError("Implicit pad remapping modified racer selection")
    # Exercise the new editor against the actual framework-generated keyboard
    # configuration, in the same isolated mutable root as the pad journey.
    (default_work / "log.txt").rename(default_work / "cold-log.txt")
    key_log = run_game_with_config(
        exe, rom, default_user, default_work, "48", video, timeout,
        volume=100, reuse_config=True, implicit_config=True, key_edit_stage="save")
    key_saved = re.findall(r"(?m)^UR_BALDOSA_KEY_PROBE saved=(\d+) cancelled=1 busy_retry=1 exact_bytes=1 cleared=0 clear_cancelled=1 clear_exact_bytes=1 pad_clear=1$", key_log)
    if len(key_saved) != 1:
        raise ValueError("Native keyboard editor did not verify remap and clear transactions")
    (default_work / "log.txt").rename(default_work / "key-save-log.txt")
    key_cold = run_game_with_config(
        exe, rom, default_user, default_work, "48", video, timeout,
        volume=100, reuse_config=True, implicit_config=True, key_edit_stage="cold")
    if re.findall(r"(?m)^UR_BALDOSA_KEY_PROBE cold=(\d+) cleared=0$", key_cold) != key_saved:
        raise ValueError("Cold framework keyboard readback differed from the saved binding")
    if default_ini.read_bytes() != default_saved or (default_user / "host-state-v1.txt").exists():
        raise ValueError("Keyboard editing changed unrelated pad config or racer selection")
    # Set reduced motion through the real root Options, then cold boot the
    # same typed store. No environment override is allowed for this journey.
    motion_work = out / "game8_motion"
    motion_work.mkdir()
    motion_user = out / "Motion User"
    motion_user.mkdir()
    motion_log = run_game_with_config(
        exe, rom, motion_user, motion_work, "48", video, timeout,
        volume=100, motion_stage="save")
    require(motion_log, "options_adjusted", row="MOTION", status="SAVED")
    if "UR_BALDOSA_OPTIONS_MOTION event=options_adjusted saved=reduced effective=1" not in motion_log:
        raise ValueError("Native motion setting was not applied")
    if "UR_BALDOSA_OPTIONS_FOCUS_PAUSE event=options_adjusted enabled=0" not in motion_log:
        raise ValueError("Native focus pause setting was not applied")
    motion_file = motion_user / "options-v1.txt"
    motion_bytes = motion_file.read_bytes()
    if (settings_of(motion_file).get("reduced_motion") != "1"
            or settings_of(motion_file).get("pause_on_focus_loss") != "0"):
        raise ValueError("Native motion preference was not persisted")
    (motion_work / "log.txt").rename(motion_work / "save-log.txt")
    motion_cold = run_game_with_config(
        exe, rom, motion_user, motion_work, "48", video, timeout,
        volume=100, reuse_config=True, motion_stage="cold")
    if ("UR_BALDOSA_OPTIONS_MOTION event=options_boot saved=reduced effective=1 title=1" not in motion_cold
            or "UR_BALDOSA_OPTIONS_FOCUS_PAUSE event=options_boot enabled=0" not in motion_cold
            or motion_file.read_bytes() != motion_bytes
            or (motion_user / "host-state-v1.txt").exists()):
        raise ValueError("Cold native motion preference or title consumer failed")
    # Use real Options input (not an injected settings file) to enter
    # exclusive fullscreen, select an advertised size and cold restore it.
    output_work = out / "game9_output"
    output_work.mkdir()
    output_user = out / "Output User"
    output_user.mkdir()
    output_log = run_game_with_config(
        exe, rom, output_user, output_work, "48", video, timeout,
        volume=100, output_stage="save")
    require(output_log, "options_adjusted", row="DISPLAY",
            display="FULLSCREEN", status="SAVED")
    require(output_log, "options_adjusted", row="OUTPUT",
            display="FULLSCREEN", status="SAVED")
    witnesses = re.findall(
        r"(?m)^UR_BALDOSA_OUTPUT_PROBE save=(\d+x\d+) native=(\d+x\d+) distinct=([01])$",
        output_log)
    if len(witnesses) != 1:
        raise ValueError("Missing unique native Output selection witness")
    selected, native, distinct = witnesses[0]
    if (selected != native) != (distinct == "1"):
        raise ValueError("Native Output distinct-size witness inconsistent")
    output_file = output_user / "options-v1.txt"
    output_bytes = output_file.read_bytes()
    if (settings_of(output_file).get("output_resolution") != selected
            or settings_of(output_file).get("display_mode") != "fullscreen"):
        raise ValueError("Options did not persist the applied explicit output")
    (output_work / "log.txt").rename(output_work / "save-log.txt")
    output_cold = run_game_with_config(
        exe, rom, output_user, output_work, "48", video, timeout,
        volume=100, reuse_config=True, output_stage="cold")
    if (re.findall(r"(?m)^UR_BALDOSA_OUTPUT_PROBE cold=(\d+x\d+)$",
                   output_cold) != [selected]
            or output_file.read_bytes() != output_bytes):
        raise ValueError("Explicit output did not cold restore without rewriting settings")
    (output_work / "log.txt").rename(output_work / "cold-log.txt")
    output_defaults = run_game_with_config(
        exe, rom, output_user, output_work, "13", video, timeout,
        volume=100, reuse_config=True)
    require(output_defaults, "options_activated", row="DEFAULTS",
            display="WINDOWED", vsync="ON", volume="100",
            status="DEFAULTS RESTORED")
    if (settings_of(output_file).get("output_resolution") != "native"
            or settings_of(output_file).get("display_mode") != "windowed"
            or (output_user / "host-state-v1.txt").exists()):
        raise ValueError("Output Defaults did not clear the explicit preference safely")
    wide_practice = run_wide_practice(
        exe, rom, out / "wide-practice", timeout=timeout, video=video)
    return {
        "scope": "native-windows-options-semantic-pad-journey",
        "wide_practice": wide_practice,
        "readonly_config_case": "enforced_and_refused" if enforced
        else "skipped_account_can_write_readonly_files",
        "games": 24 + (1 if enforced else 0),
        "output_resolution": {"selected": selected, "native": native,
                              "distinct": "pass" if distinct == "1" else "not_exercised_same_size",
                              "cold_restored": True, "defaults_cleared": True},
        "motion_preference_live_and_cold_verified": True,
        "focus_pause_preference_live_and_cold_verified": True,
        "non_acp_unicode_root_exercised": True,
        "post_quarantine_cold_reopen_verified": True,
        "source_binding": {
            "github_sha": os.environ.get("GITHUB_SHA"),
            "exe_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
            "rom_sha256": USA_SHA256,
        },
        "file_receipts": receipts,
        "persisted_after_change": {"display": "borderless",
                                   "vsync": "adaptive", "volume": 90},
        "distinct_configured_pad_pages_verified": True,
        "keyboard_readback_pages_visited": True,
        "keyboard_edit_cancel_busy_retry_live_and_cold_verified": True,
        "physical_keyboard_certified": False,
        "pad_swaps_live_cancel_and_cold_verified": True,
        "selected_nonface_swap_live_and_cold_verified": True,
        "unused_button_assignment_live_and_cold_verified": True,
        "implicit_generated_pad_swaps_verified": True,
        "defaults_restored": True,
        "damaged_file_preserved_aside": True,
        "racer_selector_untouched": True,
        "physical_gamepad_certified": False,
        "release_gate_credit": 0,
    }


def run_game_with_config(exe, rom, user, work, smoke, video, timeout, *,
                         volume, read_only=False, custom_pad_maps=False,
                         reuse_config=False, pad_swap_stage=None, implicit_config=False,
                         motion_stage=None, key_edit_stage=None, output_stage=None,
                         script=IDLE, wide_save=False, wide_draw=False,
                         profile_select=True, wide_pause=False):
    """run_game() rewrites config.ini; carry the prior volume forward the way
    the real launcher's persistent config.ini would."""
    import os
    import subprocess
    route = work / "stock-route.txt"
    route.write_text(script, encoding="ascii")
    ini = work / "config.ini"
    # A later, unrelated Volume key must not determine Sound persistence.
    if not reuse_config:
        ini.write_text(f"[Sound]\nEnableAudio = 0\nVolume = {volume}\n"
                       "[Unrelated]\nVolume = 17\n" +
                       ("[GamepadMap]\n"
                        "Controls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A,B,Y,X,L1,R1\n"
                        "ControlsP2 = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,B,X,A,Y,L1,R1\n"
                        if custom_pad_maps else ""), encoding="ascii")
    if read_only:
        import stat
        ini.chmod(stat.S_IREAD)
    env = {**os.environ, "SNESRECOMP_USER_DATA_DIR": str(user),
           "UR_EXECUTION_MODE": "modern", "UR_BALDOSA_MODERN_ROOT": "1",
           "UR_BALDOSA_MODERN_ROOT_KEY_SMOKE": smoke,
           "UR_BALDOSA_MODERN_PROFILE_SELECT": "1" if profile_select else "0",
           "UR_BALDOSA_MODERN_INPUT": "1", "UR_BALDOSA_PAUSE_SMOKE": "0",
           "SDL_VIDEODRIVER": video, "SDL_AUDIODRIVER": "dummy"}
    for name, enabled in (("UR_BALDOSA_QA_WIDE_OPTIONS_SAVE", wide_save),
                          ("UR_BALDOSA_QA_WIDE_DRAW", wide_draw),
                          ("UR_BALDOSA_QA_WIDE_PAUSE", wide_pause),
                          ("UR_BALDOSA_PHYSICAL_PAUSE_SMOKE", wide_pause),
                          ("UR_BALDOSA_PAUSE_REQUIRE_RACE", wide_pause)):
        if enabled:
            env[name] = "1"
        else:
            env.pop(name, None)
    if wide_pause:
        env["UR_BALDOSA_PAUSE_SMOKE"] = "1"
    if output_stage:
        env["UR_BALDOSA_QA_OUTPUT_OPTIONS_STAGE"] = output_stage
    else:
        env.pop("UR_BALDOSA_QA_OUTPUT_OPTIONS_STAGE", None)
    if key_edit_stage:
        env["UR_BALDOSA_QA_KEY_EDIT_STAGE"] = key_edit_stage
    else:
        env.pop("UR_BALDOSA_QA_KEY_EDIT_STAGE", None)
    if motion_stage:
        env["UR_BALDOSA_QA_MOTION_OPTIONS_STAGE"] = motion_stage
        env.pop("UR_REDUCED_MOTION", None)
    else:
        env.pop("UR_BALDOSA_QA_MOTION_OPTIONS_STAGE", None)
    if pad_swap_stage:
        env["UR_BALDOSA_QA_PAD_SWAP_STAGE"] = pad_swap_stage
    else:
        env.pop("UR_BALDOSA_QA_PAD_SWAP_STAGE", None)
    try:
        proc = subprocess.run(
            [str(exe), "--no-launcher"] +
            ([] if implicit_config else ["--config", str(ini)]) +
            ["--script", str(route), str(rom)],
            cwd=work, env=env, capture_output=True, text=True,
            errors="replace", timeout=timeout)
    finally:
        if read_only:
            import stat
            ini.chmod(stat.S_IREAD | stat.S_IWRITE)
    log = proc.stdout + "\n" + proc.stderr
    (work / "log.txt").write_text(log, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError("Native Options guest returned "
                           f"{proc.returncode}: {log[-2000:]}")
    return log


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--video", default="windows")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    report = run(args.exe.resolve(), args.rom.resolve(), args.out.resolve(),
                 timeout=args.timeout, video=args.video)
    (args.out.resolve() / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("PASS: native Windows Options non-ACP root, change/restore/defaults/"
          "damaged-file quarantine and cold reopen; physical pads and "
          "release gates remain unverified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
