#!/usr/bin/env python3
"""Bounded J-20 stateful diagnostic: actual packaged PE, one persistent root.

No launcher, physical hardware or visible ghost acceptance is claimed. Existing native input modes drive the production UI/guest; a seed
selects bounded profile visits, invalid join timing and next-boot switch input. Retain only
test-owned hashes, action prefix and logs, never ROM or raw SRAM.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import random
import re
import zipfile

from assemble_baldosa_windows_candidate import EXE, PREFIX
from baldosa_native_first_racer_probe import run_game, verify_creation, verify_boot_sram, verify_native_save_codec
from baldosa_native_second_racer_probe import require_p2_creation
from baldosa_native_existing_p1_ui_probe import require_switch, profile_bytes
from baldosa_windows_native_pause_route import USA_SHA256
from run_baldosa_keyboard_pad_join_acceptance import (
    QUIET, JOIN, POSITIVE_JOIN, PAD_RACE_RETURN,
    verify_five_destination_pad_post_result, verify_five_destination_pad_journey,
    verify_owner_disconnect, verify_controller_only_two_pad_race, TWO_PAD_RACE,
)
from baldosa_native_2p_records_probe import source_paired_records_reopened


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def snapshot(root: Path) -> dict[str, str]:
    result = {}
    for rel in ("saves", "runs", "multiplayer-runs"):
        for p in sorted((root / rel).rglob("*")):
            if p.is_symlink():
                raise ValueError("redirected test-owned state")
            if p.is_file() and (p.suffix in (".srm", ".urrun", ".urghost", ".urmatch")
                                or p.name == "host-profile.txt"):
                result[p.relative_to(root).as_posix()] = digest(p.read_bytes())
    for name in ("profiles-v1.txt", "host-state-v1.txt"):
        p = root / name
        if p.is_symlink():
            raise ValueError("redirected authority")
        if p.is_file():
            result[name] = digest(p.read_bytes())
    return result


def records_only_state(root: Path) -> dict[str, str]:
    state = snapshot(root)
    for rel in ("saves", "runs", "multiplayer-runs"):
        for p in sorted((root / rel).rglob("*")):
            if p.is_symlink():
                raise ValueError("redirected test-owned state")
            if p.is_file():
                state[p.relative_to(root).as_posix()] = digest(p.read_bytes())
    return state


def records_only_delta(before: dict[str, str], after: dict[str, str], log: str) -> None:
    records(log, 1, 1)
    records_freeze(log, 1)
    closed = "UR_BALDOSA_MODERN_ROOT records_closed=1"
    preserved = re.findall(r"(?m)^UR_BALDOSA_RECORDS_ONLY career_baseline_preserved=1 discarded_background_delta=[01] raw_write_skipped=1$", log)
    if (len(preserved) != 1 or log.count(closed) != 1 or log.index(closed) >= log.index(preserved[0]) or
            any(marker in log for marker in ("stock_requested", "stock_entered", "options_opened", "UR_BALDOSA_NATIVE_GHOST saved=1"))):
        raise ValueError("Records-only exit lacked isolated no-stock save authority")
    if before != after:
        raise ValueError("Records-only exit changed career/archive/backup state")


def immutable(state: dict[str, str], active: str) -> dict[str, str]:
    return {k: v for k, v in state.items()
            if k != "host-state-v1.txt" and not k.startswith("saves/profile-" + active + "/")}


def records(log: str, count: int, unavailable: int = 0) -> None:
    found = re.findall(r"(?m)^UR_BALDOSA_MODERN_ROOT records_opened=1 "
                       r"profile=selected validated=(\d+) unavailable=(\d+)\r?$", log)
    if found != [(str(count), str(unavailable))]:
        raise ValueError("wrong profile-local Records authority: " + repr(found))
    if "UR_BALDOSA_NATIVE_RESULT observed=1" in log or "UR_BALDOSA_NATIVE_RUN CAPTURED=1" in log:
        raise ValueError("read-only route minted a result")


def private_replay(log: str, expected: bool) -> None:
    """Require actual guest replay completion or absence of replay authority."""
    records(log, 1 if expected else 0, 1 if expected else 0)
    if "UR_BALDOSA_NATIVE_GHOST saved=1" in log:
        raise ValueError("Private replay published a ghost")
    if not expected:
        # The shutdown guard emits a preservation receipt even on refusal.
        # Its current native formatter uses a literal backslash-n before the
        # checkpoint line. Normalize only that known receipt boundary.
        evidence = log.replace("\\nUR_BALDOSA_NATIVE_PROFILE CHECKPOINT ",
                               "\nUR_BALDOSA_NATIVE_PROFILE CHECKPOINT ")
        events = re.findall(r"(?m)^UR_BALDOSA_PRIVATE_REPLAY ([^\r\n]*)\r?$", evidence)
        if (len(events) != 1 or log.count("UR_BALDOSA_PRIVATE_REPLAY ") != 1 or
                not re.fullmatch(r"career_baseline_preserved=1 discarded_background_delta=[01]",
                                 events[0]) or "practice_sram_restored=1" in log):
            raise ValueError("Empty profile lacks isolated preservation or acquired private replay authority")
        refused = "UR_BALDOSA_MODERN_ROOT replay_refused=no_compatible_record"
        closed = "UR_BALDOSA_MODERN_ROOT records_closed=1"
        if log.count(refused) != 1 or log.count(closed) != 1 or log.index(refused) >= log.index(closed):
            raise ValueError("Missing explicit empty replay refusal followed by Back")
        if log.index(closed) >= log.index("UR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1"):
            raise ValueError("Career preservation preceded Records dismissal")
        records_freeze(log, 1, min_pages=0)
        return
    markers = (
        "UR_BALDOSA_PRIVATE_REPLAY armed=1 course=1",
        "UR_BALDOSA_PRIVATE_REPLAY admitted=1",
        "UR_BALDOSA_PRIVATE_REPLAY settled=1 exact_record_bytes=1",
        "practice_sram_restored=1",
        "UR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1",
    )
    if any(log.count(marker) != 1 for marker in markers):
        raise ValueError("Missing unique private replay lifecycle: " +
                         repr([m for m in markers if log.count(m) != 1]))
    phases = [log.index(m) for m in markers[:3]]
    if phases != sorted(phases) or "UR_BALDOSA_PRIVATE_REPLAY cancelled=" in log:
        raise ValueError("Private replay lifecycle was not cleanly ordered")
    settled = re.findall(
        r"(?m)^UR_BALDOSA_PRIVATE_REPLAY settled=1 exact_record_bytes=1 "
        r"frames=(\d+) publication=disabled\r?$", log)
    if len(settled) != 1 or int(settled[0]) <= 0:
        raise ValueError("No completed native private guest frames")


def switch_only_delta(before: dict[str, str], after: dict[str, str], log: str) -> None:
    """A frontend-only switch may publish the selector, never career bytes."""
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    if changed != {"host-state-v1.txt"} or "host-state-v1.txt" not in before or "host-state-v1.txt" not in after:
        raise ValueError("Frontend-only switch changed more than the next-boot selector")
    events = re.findall(
        r"(?m)^UR_BALDOSA_PROFILE_SWITCH career_baseline_preserved=1 discarded_background_delta=[01]\r?$", log)
    if len(events) != 1 or log.count("UR_BALDOSA_PROFILE_SWITCH ") != 1:
        raise ValueError("Missing unique frontend switch career preservation receipt")
    if not log.index("existing_p1_queued=1") < log.index(events[0]) < log.index("NEXT_BOOT_COMMITTED"):
        raise ValueError("Career preservation not ordered before actual selector commit")


def revoked_join_delta(before: dict[str, str], after: dict[str, str], log: str) -> None:
    """A disconnected and unadmitted join cannot change any career authority."""
    if before != after:
        raise ValueError("Revoked frontend join changed canonical authority")
    events = re.findall(
        r"(?m)^UR_BALDOSA_REVOKED_JOIN career_baseline_preserved=1 discarded_background_delta=[01]\r?$", log)
    if len(events) != 1 or log.count("UR_BALDOSA_REVOKED_JOIN ") != 1:
        raise ValueError("Missing unique revoked join preservation receipt")
    if ("stock_entered" in log or "UR_BALDOSA_NATIVE_RESULT observed=1" in log or
            "join_seat_left seat=2 confirmation_cleared=1" not in log or
            log.index("join_seat_left seat=2 confirmation_cleared=1") >= log.index(events[0])):
        raise ValueError("Revoked join preservation was not frontend-only")


def paired_archive_delta(before: dict[str, str], after: dict[str, str]) -> str:
    added = set(after) - set(before)
    runs = [k for k in added if k.startswith("multiplayer-runs/") and k.endswith(".urrun")]
    if len(runs) != 1 or added != {runs[0], runs[0] + ".urmatch"}:
        raise ValueError("Expected exactly one newly source-earned canonical pair")
    if any(after.get(k) != v for k, v in before.items()
           if not k.startswith("saves/profile-mike/")):
        raise ValueError("Paired race mutated prior archive, selector or inactive authority")
    return runs[0]


def inject_invalid_archive(user: Path, earned_run: str) -> dict:
    # A deliberately truncated COPY of the source-earned record, accompanied
    # by a byte-identical ghost from its healthy sibling. The ghost may not
    # lend authority to an invalid record. Never change the genuine pair.
    original = user / earned_run
    ghost = Path(str(original) + ".urghost")
    invalid = original.with_name("zz-j20-invalid.urrun")
    invalid_ghost = Path(str(invalid) + ".urghost")
    before = snapshot(user)
    raw = original.read_bytes()
    if len(raw) < 2:
        raise ValueError("missing source-earned record payload")
    with invalid.open("xb") as stream:
        stream.write(raw[:len(raw) // 2])
    with invalid_ghost.open("xb") as stream:
        stream.write(ghost.read_bytes())
    after = snapshot(user)
    added = {invalid.relative_to(user).as_posix(),
             invalid_ghost.relative_to(user).as_posix()}
    if set(after) - set(before) != added or any(after.get(k) != v for k, v in before.items()):
        raise ValueError("adversarial fixture altered existing authority")
    return {"scope": "test-owned truncated run with copied healthy ghost",
            "source_run": earned_run, "added": {k: after[k] for k in sorted(added)},
            "original": {k: before[k] for k in (earned_run, earned_run + ".urghost")}}


@contextmanager
def corrupt_optional_ghost(user: Path, earned_run: str, evidence: Path):
    """Test-owned fault: a bad optional trace cannot revoke a healthy run."""
    if not re.fullmatch(r"runs/mike/[^/]+\.urrun", earned_run):
        raise ValueError("Expected one source-earned Mike run")
    ghost_rel = earned_run + ".urghost"
    ghost = user / ghost_rel
    before = snapshot(user)
    run_bytes = (user / earned_run).read_bytes()
    trace = ghost.read_bytes()
    if (not 0 < len(run_bytes) <= 4 * 1024 * 1024 or
            not 1 < len(trace) <= 4 * 1024 * 1024 or
            digest(run_bytes) != before.get(earned_run) or
            digest(trace) != before.get(ghost_rel)):
        raise ValueError("Missing bounded genuine run and ghost pair")
    damaged = trace[:len(trace) // 2]
    for name, payload in (("single-source.urrun", run_bytes),
                          ("single-source.urrun.urghost", trace),
                          ("single-corrupt.urrun.urghost", damaged)):
        with (evidence / name).open("xb") as stream:
            stream.write(payload)
    expected = {**before, ghost_rel: digest(damaged)}
    receipt = {"scope": "test-owned truncated optional ghost; genuine run unchanged",
               "run": earned_run, "ghost": ghost_rel,
               "run_sha256": digest(run_bytes), "healthy_ghost_sha256": digest(trace),
               "corrupt_ghost_sha256": digest(damaged)}
    try:
        ghost.write_bytes(damaged)
        if snapshot(user) != expected:
            raise ValueError("Ghost fault changed unrelated authority")
        yield receipt
        if snapshot(user) != expected:
            raise ValueError("Replay rewrote corrupted ghost or other canonical state")
    finally:
        ghost.write_bytes(trace)
    if snapshot(user) != before:
        raise ValueError("Restored test-owned ghost did not preserve original state")


def inject_invalid_pair(user: Path, pair: str, evidence: Path) -> dict:
    """Copy a genuine source run but truncate its sibling match sidecar."""
    before = snapshot(user)
    original = user / pair
    invalid = original.with_name("zz-j20-invalid.urrun")
    raw = original.read_bytes()
    sidecar = Path(str(original) + ".urmatch").read_bytes()
    if not 0 < len(raw) <= 1024 * 1024 or not 1 < len(sidecar) <= 1024 * 1024:
        raise ValueError("Missing bounded source pair payload")
    damaged = sidecar[:len(sidecar) // 2]
    paths = ((invalid, raw, "invalid.urrun"),
             (Path(str(invalid) + ".urmatch"), damaged, "invalid.urrun.urmatch"))
    for path, data, name in paths:
        with path.open("xb") as stream:
            stream.write(data)
        with (evidence / name).open("xb") as stream:
            stream.write(data)
    after = snapshot(user)
    added = {p.relative_to(user).as_posix() for p, _, _ in paths}
    if set(after) - set(before) != added or any(after.get(k) != v for k, v in before.items()):
        raise ValueError("Malformed paired fixture altered existing authority")
    return {"scope": "test-owned source run copy with truncated match sidecar",
            "added": {k: after[k] for k in sorted(added)},
            "original": {k: before[k] for k in (pair, pair + ".urmatch")}}


def paired_records_detail(log: str, result: dict, profile: str) -> None:
    """Bind displayed historical outcome to the genuine guest result."""
    if profile not in ("mike", "andrew"):
        raise ValueError("Unknown pair participant")
    seat = 1 if profile == "mike" else 2
    winner = result["winner"]
    if winner not in (0, 1, 2):
        raise ValueError("Unknown source outcome")
    outcome = "DRAW" if winner == 0 else "WIN" if winner == seat else "LOSS"
    time = result[f"p{seat}_hundredths"]
    elapsed = "DNF" if time >= 60000 else f"{time // 6000:02d}:{time // 100 % 60:02d}.{time % 100:02d}"
    found = re.findall(r"(?m)^UR_BALDOSA_MODERN_ROOT records_last_2p="
                       r"([^\r\n]+) source=historical_paired_archive\r?$", log)
    if found != [f"LAST 01 {outcome} {elapsed}"]:
        raise ValueError("Paired Records changed source outcome or time: " + repr(found))


def records_freeze(log: str, count: int, min_pages: int = 1, *, min_ticks: int = 32, min_paints: int = 2) -> None:
    opened = re.findall(r"(?m)^UR_BALDOSA_RECORDS_FREEZE opened=1 frame=(\d+)\r?$", log)
    closed = re.findall(
        r"(?m)^UR_BALDOSA_RECORDS_FREEZE closed=1 frame=(\d+) ticks=(\d+) "
        r"paints=(\d+) pages=(\d+) wram_equal=1\r?$", log)
    if "UR_BALDOSA_RECORDS_FREEZE fault=" in log or len(opened) != count or len(closed) != count:
        raise ValueError("missing acknowledged Records freeze/close")
    events = re.findall(r"(?m)^UR_BALDOSA_RECORDS_FREEZE ([^\r\n]*)\r?$", log)
    if len(events) != count * 2 or any(
            not event.startswith("opened=1 " if i % 2 == 0 else "closed=1 ")
            for i, event in enumerate(events)):
        raise ValueError("Records freeze receipts not uniquely ordered")
    for frame, (end, ticks, paints, pages) in zip(opened, closed):
        if frame != end or int(ticks) < min_ticks or int(paints) < min_paints or int(pages) < min_pages:
            raise ValueError("Records freeze did not retain guest frame and navigable paint")


def options_freeze(log: str) -> dict[str, int]:
    """Require a live acknowledged freeze across actual Ghost row navigation."""
    events = re.findall(r"(?m)^UR_BALDOSA_OPTIONS_FREEZE ([^\r\n]*)\r?$", log)
    if len(events) != 2:
        raise ValueError("Missing unique Options freeze/close")
    opened = re.fullmatch(r"opened=1 frame=(\d+)", events[0])
    closed = re.fullmatch(r"closed=1 frame=(\d+) ticks=(\d+) paints=(\d+) pages=0 wram_equal=1", events[1])
    if not opened or not closed or opened[1] != closed[1] or int(closed[2]) < 12 or int(closed[3]) < 2:
        raise ValueError("Options did not freeze guest frame and WRAM with live paints")
    markers = ("UR_BALDOSA_MODERN_ROOT options_opened ",
               "UR_BALDOSA_OPTIONS_FREEZE opened=1 ",
               "UR_BALDOSA_MODERN_ROOT options_row row=GHOST ",
               "UR_BALDOSA_MODERN_ROOT options_closed ",
               "UR_BALDOSA_OPTIONS_FREEZE closed=1 ")
    if any(log.count(m) != 1 for m in markers):
        raise ValueError("Missing unique Options navigation")
    positions = [log.index(m) for m in markers]
    if positions != sorted(positions) or any(not positions[1] < m.start() < positions[3]
            for m in re.finditer(r"UR_BALDOSA_MODERN_ROOT options_adjusted ", log)):
        raise ValueError("Options interaction outside guest freeze")
    return {"frame": int(opened[1]), "ticks": int(closed[2]), "paints": int(closed[3])}


def paired_records_freeze(log: str) -> None:
    """Short native 1P -> 2P -> 1P navigation, with the guest frozen."""
    records_freeze(log, 1, min_pages=2, min_ticks=3, min_paints=3)
    markers = ("UR_BALDOSA_RECORDS_FREEZE opened=1 ",
               "UR_BALDOSA_MODERN_ROOT records_page=2p",
               "UR_BALDOSA_MODERN_ROOT records_closed=1",
               "UR_BALDOSA_RECORDS_FREEZE closed=1 ")
    if any(log.count(m) != 1 for m in markers):
        raise ValueError("Missing unique paired modal navigation")
    start, page, back, end = (log.index(m) for m in markers)
    if not start < page < back < end or log[page:back].count(
            "UR_BALDOSA_MODERN_ROOT records_page=1p") != 1:
        raise ValueError("Paired page navigation outside frozen guest interval")


def read_checkpoint(user: Path, profile: str) -> bytes:
    # The original game's mutable last-selected rider is not the Modern
    # profile identity. PROJECT-PLAN.md separates these authorities.
    # The first-racer seed probe's preset assertion is creation-only.
    path = user / "saves" / ("profile-" + profile) / "save.srm"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing exact private SRAM")
    data = path.read_bytes()
    if len(data) != 8192:
        raise ValueError("Wrong native SRAM size")
    return data


def ghost_option_delta(before, after, profile, old_typed, new_typed, expected, steps):
    """Only the selected profile's Ghost preference may change, not career bytes."""
    rel = f"saves/profile-{profile}/host-profile.txt"
    if digest(old_typed) != before.get(rel) or digest(new_typed) != after.get(rel):
        raise ValueError("Ghost option typed bytes do not match snapshots")
    choices = (b"off", b"previous", b"personal-best")
    pattern = rb"(?m)^ghost_target=(off|previous|personal-best)$"
    old = re.findall(pattern, old_typed)
    new = re.findall(pattern, new_typed)
    if len(old) != 1 or new != [expected.encode("ascii")]:
        raise ValueError("Wrong profile-local Ghost preference")
    if choices[(choices.index(old[0]) + steps) % len(choices)] != new[0]:
        raise ValueError("Ghost preference did not follow requested controller edges")
    normalized = re.sub(pattern, b"ghost_target=<ignored>", old_typed)
    if normalized != re.sub(pattern, b"ghost_target=<ignored>", new_typed):
        raise ValueError("Ghost preference changed career or other typed fields")
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    if changed != ({rel} if steps else set()):
        raise ValueError("Ghost preference changed unrelated or missing authority")
    return {"profile": profile, "before": old[0].decode("ascii"), "after": expected,
            "typed_before_sha256": digest(old_typed), "typed_after_sha256": digest(new_typed),
            "unchanged_typed_fields_sha256": digest(normalized),
            "changed_paths": sorted(changed)}


GHOST_ACTIONS = {
    "ghost-mike-previous": ("mike", 1, 1, "previous"),
    "ghost-andrew-pb": ("andrew", 2, 2, "personal-best"),
    "ghost-andrew-check": ("andrew", 0, 2, "personal-best"),
    "ghost-mike-check": ("mike", 0, 1, "previous"),
}


def plan_actions(seed: int) -> tuple[list[str], list[str]]:
    """Generate bounded legal profile visits; each seed retains the core oracle."""
    rng = random.Random(seed)
    visits = rng.randint(1, 2)
    plan = ["create-mike", "create-andrew", "earn-and-return", "read-mike"]
    # Insert the invalid join only while Mike owns the root, but at a
    # seed-selected boundary relative to the profile transitions.
    mike_slots = [3, 4]
    for visit in range(visits):
        plan.extend(["switch-andrew", "read-andrew"])
        if visit == 0:
            plan.append("refuse-andrew-replay")
        plan.append("switch-mike")
        mike_slots.append(len(plan))
        plan.append("read-mike-final" if visit == visits - 1 else "read-mike")
        if visit != visits - 1:
            mike_slots.append(len(plan))
    plan.insert(rng.choice(mike_slots), "invalid-join")
    # Keep private replay on the same root before an actual scored 2P archive.
    # Cold reopen that pair under both participants; never install a fixture.
    plan.extend(["replay-mike", "earn-pair", "read-pair-mike",
                 "switch-andrew", "read-pair-andrew", "refuse-paired-andrew-replay",
                 "switch-mike", "replay-mike-after-pair"])
    modes = [rng.choice(["6", "7"]) for action in plan if action.startswith("switch-")]
    plan.insert(plan.index("switch-andrew"), "ghost-mike-previous")
    plan.insert(plan.index("switch-andrew") + 1, "ghost-andrew-pb")
    plan.insert(plan.index("read-pair-andrew"), "ghost-andrew-check")
    plan.insert(plan.index("replay-mike-after-pair"), "ghost-mike-check")
    plan.append("replay-mike-corrupt-ghost")
    plan.insert(plan.index("earn-and-return") + 1, "read-mike-only")
    return plan, modes


def run(archive: Path, binding: Path, rom: Path, out: Path, seed: int,
        fixture: Path) -> None:
    archive, binding, rom, out, fixture = (
        p.resolve() for p in (archive, binding, rom, out, fixture))
    if not fixture.is_file():
        raise ValueError("Missing same-source canonical profile codec verifier")
    receipt = json.loads(binding.read_text(encoding="utf-8"))
    if (receipt["source_revision"] != os.environ["GITHUB_SHA"] or
            receipt["zip_sha256"] != digest(archive.read_bytes()) or
            digest(rom.read_bytes()) != USA_SHA256):
        raise ValueError("package/source/ROM binding mismatch")
    out.mkdir(parents=True, exist_ok=False)
    evidence = out / "evidence"
    evidence.mkdir()
    exe = out / EXE
    with zipfile.ZipFile(archive) as z:
        image = z.read(PREFIX + EXE)
    if digest(image) != receipt["journey_and_packaged_executable_sha256"]:
        raise ValueError("packaged PE binding mismatch")
    exe.write_bytes(image)
    user = out / "Single J20 Player State"
    user.mkdir()
    plan, switch_modes = plan_actions(seed)
    switch_index = 0
    report = {"journey": "J-20", "scope": "bounded packaged PE diagnostic",
              "seed": seed, "plan": plan, "switch_modes": switch_modes,
              "source_sha": receipt["source_revision"], "zip_sha256": receipt["zip_sha256"],
              "exe_sha256": digest(image), "actions": [], "release_gate_credit": 0,
              "physical": False, "guest_frame_freeze_verified": False,
              "visible_ghost_or_replay_verified": False,
              "private_replay_authority_verified": False}
    report_path = evidence / "report.json"
    def save():
        report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
    save()
    os.environ["SNESRECOMP_UR_BACKGROUND_PAD_INPUT"] = "1"
    active = "mike"
    for i, action in enumerate(plan):
        before = snapshot(user)
        stage = {"action": action, "active_before": active, "before": before,
                 "status": "started"}
        report["actions"].append(stage)
        save()
        work = out / f"{i:02d}-{action}"
        try:
            boot = read_checkpoint(user, active) if i else None
            if boot is not None:
                verify_native_save_codec(fixture, user, 180, profile=active)
                stage["boot_stock_rider_byte"] = boot[0x0748]
            if action == "create-mike":
                log = run_game(exe, rom, user, work, "4", QUIET, "windows", 180)
                verify_creation(log)
                profile_bytes(user, "mike")
            elif action == "create-andrew":
                log = run_game(exe, rom, user, work, "5", QUIET, "windows", 180)
                require_p2_creation(log)
                profile_bytes(user, "andrew")
            elif action == "earn-and-return":
                os.environ["UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS"] = "1"
                try:
                    log = run_game(exe, rom, user, work, "32", PAD_RACE_RETURN, "windows", 360)
                finally:
                    os.environ.pop("UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS", None)
                verify_five_destination_pad_post_result(log)
                records_freeze(log, 2)
                stage["records_freeze_verified"] = True
            elif action == "invalid-join":
                if active != "mike":
                    raise ValueError("invalid join fixture requires Mike ownership")
                log = run_game(exe, rom, user, work, "16", JOIN, "windows", 180)
                verify_owner_disconnect(log)
            elif action.startswith("switch-"):
                target = action.split("-", 1)[1]
                if target == active or target not in ("mike", "andrew"):
                    raise ValueError("illegal profile switch in generated plan")
                mode = switch_modes[switch_index]
                switch_index += 1
                stage["switch_mode"] = mode
                log = run_game(exe, rom, user, work, mode, QUIET, "windows", 180)
                require_switch(log, active, target)
            elif action in GHOST_ACTIONS:
                profile, steps, target, label = GHOST_ACTIONS[action]
                if active != profile:
                    raise ValueError("Ghost option targets wrong active profile")
                typed = user / "saves" / ("profile-" + active) / "host-profile.txt"
                prior_typed = typed.read_bytes()
                os.environ["UR_BALDOSA_QA_GHOST_OPTIONS_STEPS"] = str(steps)
                try:
                    log = run_game(exe, rom, user, work, "12", QUIET, "windows", 180)
                finally:
                    os.environ.pop("UR_BALDOSA_QA_GHOST_OPTIONS_STEPS", None)
                if not re.search(r"options_row row=GHOST .*ghost=", log):
                    raise ValueError("Missing actual Ghost Options row")
                marker = (r"options_adjusted row=GHOST .*status=SAVED .*ghost="
                          if steps else r"options_opened .*ghost=")
                if not re.search(marker + str(target) + r"\b", log):
                    raise ValueError("Missing actual expected Ghost Options receipt")
                if any(m in log for m in ("UR_BALDOSA_NATIVE_RESULT observed=1",
                                          "UR_BALDOSA_NATIVE_RUN CAPTURED=1",
                                          "UR_BALDOSA_NATIVE_GHOST saved=1",
                                          "UR_BALDOSA_SOURCE_GHOST drawn=1")):
                    raise ValueError("Ghost Options minted gameplay or ghost authority")
                if not re.search(r"UR_BALDOSA_GHOST_OPTIONS career_baseline_preserved=1 discarded_background_delta=[01]", log):
                    raise ValueError("Missing native Ghost Options career preservation receipt")
                stage["options_freeze"] = options_freeze(log)
                stage["ghost_option_delta"] = ghost_option_delta(
                    before, snapshot(user), active, prior_typed, typed.read_bytes(), label, steps)
            elif action == "earn-pair":
                if active != "mike":
                    raise ValueError("paired race requires Mike ownership")
                log = run_game(exe, rom, user, work, "34", TWO_PAD_RACE, "windows", 360)
                stage["source_pair_result"] = verify_controller_only_two_pad_race(log)
                report["pair_source_result"] = stage["source_pair_result"]
            elif action in ("read-pair-mike", "read-pair-andrew"):
                if action.split("-")[-1] != active:
                    raise ValueError("paired Records targets wrong participant")
                log = run_game(exe, rom, user, work, "1", POSITIVE_JOIN, "windows", 180)
                source_paired_records_reopened(log, selected_profile=active, unavailable=1)
                paired_records_detail(log, report["pair_source_result"], active)
                records(log, 0 if active == "andrew" else 1,
                        0 if active == "andrew" else 1)
                paired_records_freeze(log)
                stage["records_freeze_verified"] = True
                stage["paired_records_verified"] = True
            elif action in ("refuse-andrew-replay", "replay-mike",
                            "refuse-paired-andrew-replay", "replay-mike-after-pair"):
                expected = action in ("replay-mike", "replay-mike-after-pair")
                if active != ("mike" if expected else "andrew"):
                    raise ValueError("Replay action targets wrong profile")
                script = "turbo on\nwait 10000\nquit\n" if expected else POSITIVE_JOIN
                log = run_game(exe, rom, user, work, "38", script, "windows", 360)
                private_replay(log, expected)
                stage["private_replay_authority_verified"] = True
            elif action == "replay-mike-corrupt-ghost":
                if active != "mike":
                    raise ValueError("Corrupt ghost witness requires source run owner")
                earned_run = report["archive_adversary"]["source_run"]
                with corrupt_optional_ghost(user, earned_run, evidence) as receipt:
                    stage["corrupt_ghost_fault"] = receipt
                    log = run_game(exe, rom, user, work, "38",
                                   "turbo on\nwait 10000\nquit\n", "windows", 360)
                    private_replay(log, True)
                    if "UR_BALDOSA_SOURCE_GHOST drawn=1" in log:
                        raise ValueError("Corrupt optional ghost acquired draw authority")
                stage["corrupt_ghost_replay_verified"] = True
            elif action == "read-mike-only":
                if active != "mike":
                    raise ValueError("Records-only witness requires earned Mike career")
                stage["records_only_before"] = records_only_state(user)
                log = run_game(exe, rom, user, work, "29", "turbo on\nwait 236\nquit\n", "windows", 180)
                stage["records_only_after"] = records_only_state(user)
                records_only_delta(stage["records_only_before"], stage["records_only_after"], log)
                stage["records_freeze_verified"] = True
                stage["records_only_career_preserved"] = True
            elif action in ("read-mike", "read-andrew", "read-mike-final"):
                if action.split("-")[1] != active:
                    raise ValueError("generated Records action targets wrong active profile")
                log = run_game(exe, rom, user, work, "29", POSITIVE_JOIN, "windows", 180)
                verify_five_destination_pad_journey(log)
                records(log, 0 if active == "andrew" else 1,
                        0 if active == "andrew" else 1)
                records_freeze(log, 1)
                stage["records_freeze_verified"] = True
            else:
                raise ValueError("unknown generated action")
            if boot is not None:
                verify_boot_sram(log, boot, profile=active)
            after = snapshot(user)
            stage["after"] = after
            if (stage.get("private_replay_authority_verified") or
                    stage.get("corrupt_ghost_replay_verified")) and before != after:
                raise ValueError("Private replay changed canonical career or archive bytes")
            for profile in ("mike",) if i == 0 else ("mike", "andrew"):
                raw = read_checkpoint(user, profile)
                verify_native_save_codec(fixture, user, 180, profile=profile)
                stage.setdefault("stock_rider_bytes_after", {})[profile] = raw[0x0748]
            if snapshot(user) != after:
                raise ValueError("Read-only codec verifier modified canonical authority")
            if action == "earn-and-return":
                earned = set(after) - set(before)
                runs = [k for k in earned if k.startswith("runs/mike/") and k.endswith(".urrun")]
                if len(runs) != 1 or runs[0] + ".urghost" not in earned:
                    raise ValueError("source race lacks exactly one earned run and bound ghost")
                if immutable(before, active) != {k: v for k, v in immutable(after, active).items()
                                                   if k not in earned}:
                    raise ValueError("race mutated unrelated existing authority")
                if set(immutable(after, active)) - set(immutable(before, active)) != {runs[0], runs[0] + ".urghost"}:
                    raise ValueError("race minted unrelated archives")
            elif action == "earn-pair":
                pair = paired_archive_delta(before, after)
                # Retain only bounded CI-earned pair bytes, not ROM or SRAM.
                stage["pair_sha256"] = {}
                for rel, name in ((pair, "source.urrun"),
                                  (pair + ".urmatch", "source.urrun.urmatch")):
                    raw = (user / rel).read_bytes()
                    if not 0 < len(raw) <= 1024 * 1024 or digest(raw) != after[rel]:
                        raise ValueError("Invalid retained CI pair bytes")
                    (evidence / name).write_bytes(raw)
                    stage["pair_sha256"][rel] = after[rel]
            elif i >= 2 and immutable(before, active) != immutable(after, active):
                raise ValueError("cross-profile, roster, or immutable record/ghost mutation")
            if i >= 2:
                changed = before["host-state-v1.txt"] != after["host-state-v1.txt"]
                if changed != action.startswith("switch-"):
                    raise ValueError("selector changed outside explicit next-boot switch")
            if action == "invalid-join":
                revoked_join_delta(before, after, log)
                stage["revoked_join_career_preserved"] = True
            if action.startswith("switch-"):
                switch_only_delta(before, after, log)
                stage["switch_career_preserved"] = True
                active = target
            stage["status"] = "verified"
        except Exception as exc:
            stage["status"] = "failed"
            stage["error"] = str(exc)[:2000]
            stage["after"] = snapshot(user)
            # Stop at first failed action: retain the shortest executed prefix,
            # not a claim of globally delta-minimized reproduction.
            raise
        finally:
            if (work / "log.txt").is_file():
                raw = (work / "log.txt").read_bytes()
                stage["log_sha256"] = digest(raw)
                # Logs only; never copy the player directory or ROM.
                (evidence / f"{i:02d}.log").write_bytes(raw)
            save()
        if action == "earn-and-return":
            report["archive_adversary"] = inject_invalid_archive(user, runs[0])
            save()
        elif action == "earn-pair":
            report["pair_adversary"] = inject_invalid_pair(user, pair, evidence)
            save()
    if active != "mike" or switch_index != len(switch_modes):
        raise ValueError("generated plan did not settle every profile transition")
    adversary = report["archive_adversary"]
    final = snapshot(user)
    if any(final.get(k) != v for k, v in
           {**adversary["added"], **adversary["original"]}.items()):
        raise ValueError("archive adversary or healthy sibling mutated")
    report["ghost_option_isolation_verified"] = (
        [a["action"] for a in report["actions"] if a.get("ghost_option_delta")]
        == list(GHOST_ACTIONS))
    if not report["ghost_option_isolation_verified"]:
        raise ValueError("Missing both writes and cold profile-local Ghost preference reopens")
    report["private_replay_authority_verified"] = (
        sum(a.get("private_replay_authority_verified", False)
            for a in report["actions"]) == 4)
    if not report["private_replay_authority_verified"]:
        raise ValueError("Missing both private replay authority witnesses")
    report["corrupt_ghost_replay_verified"] = (
        sum(a.get("corrupt_ghost_replay_verified", False) for a in report["actions"]) == 1)
    if not report["corrupt_ghost_replay_verified"]:
        raise ValueError("Missing healthy replay with corrupted optional trace")
    pair_actions = [a for a in report["actions"] if a["action"] == "earn-pair"]
    pair_reads = [a for a in report["actions"] if a.get("paired_records_verified")]
    if (len(pair_actions) != 1 or
            [a["active_before"] for a in pair_reads] != ["mike", "andrew"] or
            any(final.get(k) != v for k, v in pair_actions[0]["pair_sha256"].items())):
        raise ValueError("Missing two-participant cold paired Records isolation")
    pair_adversary = report["pair_adversary"]
    if any(final.get(k) != v for k, v in
           {**pair_adversary["added"], **pair_adversary["original"]}.items()):
        raise ValueError("Malformed pair or healthy sibling mutated")
    report["invalid_pair_isolation_verified"] = True
    report["paired_records_authority_verified"] = True
    report["invalid_archive_isolation_verified"] = True
    report["records_only_career_preserved"] = sum(a.get("records_only_career_preserved", False) for a in report["actions"]) == 1
    if not report["records_only_career_preserved"]:
        raise ValueError("Missing no-stock Records-only career and backup witness")
    report["guest_frame_freeze_verified"] = all(
        a.get("records_freeze_verified", False) for a in report["actions"]
        if a["action"] == "earn-and-return" or a["action"].startswith("read-"))
    report["options_guest_freeze_verified"] = (
        [a["action"] for a in report["actions"] if a.get("options_freeze")] == list(GHOST_ACTIONS))
    if not report["guest_frame_freeze_verified"] or not report["options_guest_freeze_verified"]:
        raise ValueError("Missing verified Records or Options freeze witness")
    save()
    print("J20 bounded stateful packaged PE diagnostic passed; no release credit")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("zip", "binding", "rom", "out", "fixture"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--seed", type=int, required=True)
    a = p.parse_args()
    run(a.zip, a.binding, a.rom, a.out, a.seed, a.fixture)


if __name__ == "__main__":
    main()
