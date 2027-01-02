#!/usr/bin/env python3
"""Keyboard + one pad can form a 2P join; a P2 who leaves is withdrawn (#2225).

Real native game processes, with SDL virtual gamepads seated through the
host's own hotplug path (see the Modern root's test-only key-smoke modes 15
and 16 in ``tools/baldosa_native_modern_root.cpp``):

1. mode 4 creates P1 (Mike) and mode 5 a second racer (Andrew), so the join
   has a verified two-entry roster, as in the second-racer probe;
2. mode 15: the keyboard opens the 2P join and confirms P1; the lone pad's A
   must move it to seat 2 (``join_pad_moved``), its next A confirms P2 and
   the stock 2P route is requested;
3. mode 16: P2's pad confirms and is then unplugged; the keyboard's P1
   confirmation must withdraw P2 (``join_seat_left``) and request no route;
4. mode 17: as 2 up to the move, then Escape closes the join; the moved pad
   must return to seat 1 (``join_pad_returned``) and its next A must drive
   the root again (it reopens the join), never stranding a lone pad on P2;
5. mode 18: two pads, P1's is unplugged at the root; after a short grace the
   remaining P2 pad must be moved to seat 1 (``lone_pad_promoted``) and its
   A must drive the root (it opens the join the keyboard put the cursor on).

Fails closed. Virtual devices only: real pads are physical check C14.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import shutil
import time
from pathlib import Path

from baldosa_native_first_racer_probe import game_invocation, run_game
from baldosa_native_2p_records_probe import source_paired_records_reopened

QUIET = "turbo on\nwait 900\nquit\n"
JOIN = "wait 400\nquit\n"  # Negative controls retain their short bounded window.
# The established native Windows Modern 2P journey uses 1800 turbo frames
# for the actual guest stock-menu transition; 400 can stop before admission.
POSITIVE_JOIN = "turbo on\nwait 1800\nquit\n"
# Mode 31: no guest input commands, only turbo/wait/quit while the SDL P1
# delivers every stock menu and gameplay edge through the native host.
PAD_RACE = "turbo on\nwait 7200\nquit\n"
# Same controller, but allow the source-result menu and return to settle.
PAD_RACE_RETURN = "turbo on\nwait 11000\nquit\n"
# Two distinct SDL pads continue through stock 2P GO and source-scored play.
TWO_PAD_RACE = "turbo on\nwait 10000\nquit\n"


def lines(log: str, pattern: str) -> list[str]:
    return re.findall(rf"(?m)^.*{pattern}.*$", log)


def ordered(log: str, stages: tuple[str, ...], label: str) -> None:
    # The native root emits these milestones as complete, standalone lines.
    # Substring counts could accept e.g. menu=3d0 as menu=3d, awarding a
    # successful 2P guest admission that never actually occurred.
    observed = log.splitlines()
    at = []
    for stage in stages:
        matches = [(i, line) for i, line in enumerate(observed) if stage in line]
        if len(matches) != 1 or matches[0][1] != stage:
            raise ValueError(f"{label}: expected exactly one complete line {stage!r}")
        at.append(matches[0][0])
    if at != sorted(at):
        raise ValueError(f"{label}: stages out of order")


def verify_tournament_setup_retry(log: str) -> None:
    """Witness a real Setup refusal, corrected selection and earned fixture."""
    ordered(log, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        "UR_BALDOSA_TOURNAMENT_SETUP painted=SELECT AT LEAST 2 RACERS",
        "UR_BALDOSA_TOURNAMENT_SETUP refused=1 selected=1 stock_denied=1",
        "UR_BALDOSA_TOURNAMENT_SETUP retry_ready=1 selected=2 notice_cleared=1",
        "UR_BALDOSA_NATIVE_TOURNAMENT event_created=1",
        "UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=0",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
        "UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed",
    ), "explicit tournament setup refusal and retry")


def verify_tournament_freeze(log: str) -> None:
    """Require an acknowledged, painted modal and unchanged guest on release."""
    prefix = "UR_BALDOSA_TOURNAMENT_FREEZE "
    receipts = [line for line in log.splitlines() if line.startswith(prefix)]
    if len(receipts) != 2:
        raise ValueError("Tournament freeze: expected one open/close without faults")
    opened = re.fullmatch(prefix + r"opened=1 frame=(\d+)", receipts[0])
    closed = re.fullmatch(prefix + r"closed=1 frame=(\d+) ticks=(\d+) paints=(\d+) pages=(\d+) wram_equal=1",
                          receipts[1])
    if (not opened or not closed or opened[1] != closed[1]
            or int(closed[2]) < 64 or int(closed[3]) < 1):
        raise ValueError("Tournament freeze: missing stable guest or visible pause")


def verify_live_lease_busy(log: str) -> None:
    verify_tournament_freeze(log)
    ordered(log, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        "UR_BALDOSA_TOURNAMENT_LEASE busy_visible=1 stock_denied=1",
        "UR_BALDOSA_TOURNAMENT_LEASE closed_root=1",
    ), "native live lease contender")
    if any(token in log for token in ("fixture_armed=", "event_created=1",
            "stock_requested players=2", "stock_entered players=2",
            "receipt=committed", "UR_BALDOSA_NATIVE_MATCH CAPTURED=1")):
        raise ValueError("Busy contender changed event or admitted stock")


C14_CUT = "UR_BALDOSA_TOURNAMENT_C14 pair_published=1 receipt_not_started=1"


C15_CUT = "UR_BALDOSA_TOURNAMENT_C15 receipt_published=1 launch_not_retired=1"


STAGE_CUT = "UR_BALDOSA_TOURNAMENT_STAGE receipt_staged=1 receipt_not_published=1"


def verify_stage_cut(log: str) -> None:
    verify_publication_cut(log, STAGE_CUT)


def verify_c14_cut(log: str) -> None:
    verify_publication_cut(log, C14_CUT)


def verify_c15_cut(log: str) -> None:
    verify_publication_cut(log, C15_CUT)


def verify_publication_cut(log: str, marker: str) -> None:
    verify_tournament_freeze(log)
    ordered(log, (
        "UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=0",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
        marker,
    ), "native publication cut")
    captures = list(re.finditer(
        r"(?m)^UR_BALDOSA_NATIVE_MATCH CAPTURED=1 profile1=mike profile2=andrew course=course:01 .+$", log))
    go = list(re.finditer(
        r"(?m)^UR_BALDOSA_MODERN_TWO_PAD_RACE source_go=1 phase=8610 ticker=[1-9][0-9]*$", log))
    if (len(captures) != 1 or len(go) != 1 or
            not log.index("stock_entered players=2 menu=3d") < go[0].start() <
                captures[0].start() < log.index(marker) or
            any(other in log for other in (C14_CUT, STAGE_CUT, C15_CUT) if other != marker) or
            any(token in log for token in ("event_created=1", "receipt=committed",
                "receipt=rejected", "receipt=pending", "SAVE_PENDING=1",
                "PUBLISH_REJECTED"))):
        raise ValueError("Native publication cut did not stop at its exact boundary")


def run_native_live_lease(exe, rom, out, video, timeout):
    # Disposable shared root, not an owner save. Ordinary native processes
    # are the only writers; the harness observes and externally kills A.
    user = out / "lease-user-漢字"
    user.mkdir()
    run_game(exe, rom, user, out / "lease_create_p1", "4", QUIET, video, timeout)
    run_game(exe, rom, user, out / "lease_create_p2", "5", QUIET, video, timeout)
    work = out / "lease_owner"
    command, env = game_invocation(exe, rom, user, work, "39",
                                   "wait 30000\nquit\n", video,
                                   tournament_variant="lease-owner")
    log_path = work / "log.txt"
    root = user / "local-tournaments"
    records = user / "multiplayer-runs"
    active = root / "active.urtournament"
    def credited():
        return {str(p.relative_to(user)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (*records.glob("*.urrun"), *records.glob("*.urmatch"),
                          *root.rglob("*.urfixture"))}
    with log_path.open("wb") as stream:
        owner = subprocess.Popen(command, cwd=work, env=env,
                                 stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if owner.poll() is not None:
                    raise ValueError("Live lease owner exited before contention")
                if "UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=0" in log_path.read_text(
                        encoding="utf-8", errors="replace").splitlines():
                    break
                time.sleep(0.1)
            else:
                raise ValueError("Live lease owner never armed the native fixture")
            pending = list(root.rglob("pending.urlaunch"))
            if len(pending) != 1 or credited():
                raise ValueError("Owner must have one pending attempt and no credit")
            checkpoint = pending[0].read_bytes()
            definition = active.read_bytes()
            session = pending[0].with_name("session.urtournament")
            if not checkpoint or session.read_bytes() != definition:
                raise ValueError("Owner's persisted authority is incomplete")
            busy = run_game(exe, rom, user, out / "lease_busy", "39",
                            POSITIVE_JOIN, video, timeout,
                            tournament_variant="lease-busy")
            verify_live_lease_busy(busy)
            if (owner.poll() is not None or pending[0].read_bytes() != checkpoint
                    or active.read_bytes() != definition or session.read_bytes() != definition
                    or credited()):
                raise ValueError("Contender displaced live owner or changed its authority")
        finally:
            if owner.poll() is None:
                owner.kill()
            owner.wait(timeout=30)
    if pending[0].read_bytes() != checkpoint or credited():
        raise ValueError("Abrupt native owner death changed persisted attempt or credit")
    # C14: another actual game earns an ordinary pair, then stops at
    # the exact pre-receipt boundary. No staged or synthetic record injection.
    cut_work = out / "lease_cut_c14"
    command, env = game_invocation(exe, rom, user, cut_work, "39",
                                   TWO_PAD_RACE, video,
                                   tournament_variant="lease-cut-c14")
    cut_log = cut_work / "log.txt"
    with cut_log.open("wb") as stream:
        cut = subprocess.Popen(command, cwd=cut_work, env=env,
                               stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + max(timeout, 360)
            while time.monotonic() < deadline:
                if cut.poll() is not None:
                    raise ValueError("C14 process exited before external termination")
                if C14_CUT in cut_log.read_text(
                        encoding="utf-8", errors="replace").splitlines():
                    break
                time.sleep(0.1)
            else:
                raise ValueError("C14 process never reached the publication cut")
            verify_c14_cut(cut_log.read_text(encoding="utf-8", errors="replace"))
            old_runs = list(records.glob("*.urrun"))
            if len(old_runs) != 1:
                raise ValueError("C14 must retain exactly one source-earned ordinary run")
            old_pair = (old_runs[0], old_runs[0].with_name(old_runs[0].name + ".urmatch"))
            old_hashes = credited()
            cut_pending = pending[0].read_bytes()
            if (set(old_hashes) != {str(p.relative_to(user)) for p in old_pair}
                    or any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in old_pair)
                    or not cut_pending or cut_pending == checkpoint
                    or active.read_bytes() != definition or session.read_bytes() != definition
                    or cut.poll() is not None):
                raise ValueError("C14 did not retain a new exact pending attempt and only ordinary evidence")
        finally:
            if cut.poll() is None:
                cut.kill()
            cut.wait(timeout=30)
    if (cut.returncode == 0 or credited() != old_hashes or
            pending[0].read_bytes() != cut_pending):
        raise ValueError("C14 external death changed ordinary evidence or pending")
    uncredited = run_game(exe, rom, user, out / "lease_c14_cold", "40",
                          POSITIVE_JOIN, video, timeout,
                          tournament_variant="lease-uncredited")
    verify_tournament_freeze(uncredited)
    verify_cold_tournament_pages(uncredited, "LEAD SHARED 0 PTS 0/1", "NO COMPLETED EVENTS")
    reject_unexpected_stock_route(uncredited, "C14 cold uncredited")
    if (any(token in uncredited for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or credited() != old_hashes or pending[0].read_bytes() != cut_pending
            or active.read_bytes() != definition or session.read_bytes() != definition):
        raise ValueError("C14 cold restore credited an abandoned attempt or changed authority")
    cut_evidence = cut_work / "evidence"
    cut_evidence.mkdir()
    for file in old_pair:
        (cut_evidence / file.name).write_bytes(file.read_bytes())
    (cut_evidence / "pending.urlaunch").write_bytes(cut_pending)
    (cut_evidence / "active.urtournament").write_bytes(definition)

    # A separate explicit retry earns another pair and reaches the real
    # closed/synced receipt staging file, before the atomic no-replace move.
    # Never promote, delete or edit that file in the harness.
    stage_work = out / "lease_cut_stage"
    command, env = game_invocation(exe, rom, user, stage_work, "39",
                                   TWO_PAD_RACE, video,
                                   tournament_variant="lease-cut-stage")
    stage_log = stage_work / "log.txt"
    with stage_log.open("wb") as stream:
        stage_process = subprocess.Popen(command, cwd=stage_work, env=env,
                                         stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + max(timeout, 360)
            while time.monotonic() < deadline:
                if stage_process.poll() is not None:
                    raise ValueError("Stage process exited before external termination")
                if STAGE_CUT in stage_log.read_text(
                        encoding="utf-8", errors="replace").splitlines():
                    break
                time.sleep(0.1)
            else:
                raise ValueError("Stage process never reached synced receipt cut")
            verify_stage_cut(stage_log.read_text(encoding="utf-8", errors="replace"))
            stage_runs = [p for p in records.glob("*.urrun") if p != old_pair[0]]
            if len(stage_runs) != 1:
                raise ValueError("Stage cut must retain one additional real run")
            stage_pair = (stage_runs[0], stage_runs[0].with_name(stage_runs[0].name + ".urmatch"))
            stage_hashes = credited()
            stage_pending = pending[0].read_bytes()
            staged = list(root.rglob(".pending-urfixture-*/fixture.tmp"))
            if (len(staged) != 1 or staged[0].parent.parent != session.parent / "fixtures"
                    or staged[0].is_symlink() or not staged[0].is_file()
                    or set(stage_hashes) != {str(p.relative_to(user)) for p in (*old_pair, *stage_pair)}
                    or any(stage_hashes.get(k) != v for k, v in old_hashes.items())
                    or any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in stage_pair)
                    or not stage_pending or stage_pending == cut_pending
                    or active.read_bytes() != definition or session.read_bytes() != definition
                    or stage_process.poll() is not None):
                raise ValueError("Stage cut did not retain new pending, ordinary pair and only staged receipt")
            staged_bytes = staged[0].read_bytes()
            staged_rows = staged_bytes.decode("ascii").splitlines()
            if (len(staged_rows) != 4 or staged_rows[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
                    or staged_rows[1] != "run " + stage_runs[0].name.encode("ascii").hex()
                    or not staged_rows[2].startswith("receipt ")
                    or not staged_rows[3].startswith("checksum ")):
                raise ValueError("Staged receipt does not bind the stage-earned run")
        finally:
            if stage_process.poll() is None:
                stage_process.kill()
            stage_process.wait(timeout=30)

    def stage_unchanged():
        return (list(root.rglob(".pending-urfixture-*/fixture.tmp")) == staged
                and staged[0].read_bytes() == staged_bytes)

    if (stage_process.returncode == 0 or credited() != stage_hashes
            or pending[0].read_bytes() != stage_pending or not stage_unchanged()):
        raise ValueError("External stage death changed evidence")
    stage_cold = run_game(exe, rom, user, out / "lease_stage_cold", "40",
                          POSITIVE_JOIN, video, timeout,
                          tournament_variant="lease-uncredited")
    verify_tournament_freeze(stage_cold)
    verify_cold_tournament_pages(stage_cold, "LEAD SHARED 0 PTS 0/1", "NO COMPLETED EVENTS")
    reject_unexpected_stock_route(stage_cold, "staged receipt cold uncredited")
    if (any(token in stage_cold for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or credited() != stage_hashes or pending[0].read_bytes() != stage_pending
            or active.read_bytes() != definition or session.read_bytes() != definition
            or not stage_unchanged()):
        raise ValueError("Cold restore credited or changed an unpublished staged receipt")
    stage_evidence = stage_work / "evidence"
    stage_evidence.mkdir()
    for file in stage_pair:
        (stage_evidence / file.name).write_bytes(file.read_bytes())
    (stage_evidence / "fixture.tmp").write_bytes(staged_bytes)
    (stage_evidence / "pending.urlaunch").write_bytes(stage_pending)

    # Explicit retry earns a third ordinary pair and publishes its receipt,
    # then stops before pending retirement. The first two remain uncredited.
    retry_work = out / "lease_retry"
    command, env = game_invocation(exe, rom, user, retry_work, "39",
                                   TWO_PAD_RACE, video,
                                   tournament_variant="lease-cut-c15")
    retry_log = retry_work / "log.txt"
    with retry_log.open("wb") as stream:
        retry_process = subprocess.Popen(command, cwd=retry_work, env=env,
                                         stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + max(timeout, 360)
            while time.monotonic() < deadline:
                if retry_process.poll() is not None:
                    raise ValueError("C15 process exited before external termination")
                if C15_CUT in retry_log.read_text(
                        encoding="utf-8", errors="replace").splitlines():
                    break
                time.sleep(0.1)
            else:
                raise ValueError("C15 process never reached the receipt cut")
            verify_c15_cut(retry_log.read_text(encoding="utf-8", errors="replace"))
            c15_hashes = credited()
            c15_pending = pending[0].read_bytes()
            if (not c15_pending or c15_pending in (cut_pending, stage_pending)
                    or len(c15_hashes) != 7 or not stage_unchanged()
                    or len(list(root.rglob("*.urfixture"))) != 1
                    or active.read_bytes() != definition or session.read_bytes() != definition
                    or retry_process.poll() is not None):
                raise ValueError("C15 did not retain committed receipt and new pending launch")
        finally:
            if retry_process.poll() is None:
                retry_process.kill()
            retry_process.wait(timeout=30)
    if (retry_process.returncode == 0 or credited() != c15_hashes
            or pending[0].read_bytes() != c15_pending or not stage_unchanged()):
        raise ValueError("C15 external death changed receipt or pending authority")
    runs = [p for p in records.glob("*.urrun") if p not in (old_pair[0], stage_pair[0])]
    receipts = list(root.rglob("*.urfixture"))
    if len(runs) != 1 or len(receipts) != 1 or receipts[0].name != "fixture-0.urfixture":
        raise ValueError("Retry must credit exactly one new actual race")
    match = runs[0].with_name(runs[0].name + ".urmatch")
    proof = (*old_pair, *stage_pair, runs[0], match, receipts[0])
    hashes = credited()
    if (any(hashes.get(key) != value for key, value in stage_hashes.items())
            or set(hashes) != {str(p.relative_to(user)) for p in proof}
            or pending[0].read_bytes() != c15_pending or active.read_bytes() != definition
            or session.read_bytes() != definition
            or any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in proof)):
        raise ValueError("Retry changed definition or failed to retain exact pending at C15")
    rows = receipts[0].read_text(encoding="ascii").splitlines()
    if (len(rows) != 4 or rows[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
            or rows[1] != "run " + runs[0].name.encode("ascii").hex()
            or not rows[2].startswith("receipt ") or not rows[3].startswith("checksum ")):
        raise ValueError("Retry receipt does not bind the source-earned run")
    # Prior integrated deterministic route yielded Andrew. C15 stops
    # before the post-callback source summary; require actual cold UI outcome.
    standing = "CHAMPION: ANDREW"
    history = "ANDREW WON  2 RACERS"
    cold = run_game(exe, rom, user, out / "lease_cold", "40", POSITIVE_JOIN, video, timeout,
                    tournament_variant="lease-completed-rearm")
    verify_tournament_freeze(cold)
    verify_cold_tournament_pages(cold, standing, history, completed_rearm=True)
    reject_unexpected_stock_route(cold, "native live lease cold")
    if (any(token in cold for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or credited() != hashes or active.read_bytes() != definition
            or session.read_bytes() != definition or pending[0].read_bytes() != c15_pending
            or not stage_unchanged()):
        raise ValueError("Cold restore or completed rearm changed credited evidence or stale pending")
    # J08: damage only the receipt-bound sidecar in the disposable test root.
    # The other two genuine pairs must remain readable. Missing sidecar models
    # an incomplete artifact transfer; neither case is a real version migration.
    original_match = match.read_bytes()
    corrupt_match = bytes([original_match[0] ^ 0xff]) + original_match[1:]
    fault_evidence = out / "lease_j08_evidence"
    fault_evidence.mkdir()
    (fault_evidence / "corrupt.urmatch").write_bytes(corrupt_match)
    fault_hashes = {}
    for fault in ("corrupt", "missing"):
        if fault == "corrupt":
            match.write_bytes(corrupt_match)
        else:
            match.unlink()
        expected = dict(hashes)
        key = str(match.relative_to(user))
        if fault == "corrupt":
            expected[key] = hashlib.sha256(corrupt_match).hexdigest()
        else:
            del expected[key]
        if credited() != expected:
            raise ValueError("J08 fault changed unrelated evidence")
        denied = run_game(exe, rom, user, out / ("lease_j08_" + fault),
                          "40", POSITIVE_JOIN, video, timeout,
                          tournament_variant="lease-invalid-pair")
        verify_j08_denied(denied)
        records_log = run_game(exe, rom, user, out / ("lease_j08_records_" + fault),
                               "1", POSITIVE_JOIN, video, timeout)
        verify_j08_records(records_log, 2, 1)
        if (credited() != expected or active.read_bytes() != definition or
                session.read_bytes() != definition or pending[0].read_bytes() != c15_pending
                or not stage_unchanged()):
            raise ValueError("J08 cold readers changed damaged or healthy evidence")
        fault_hashes[fault] = expected
    # External recovery restores exact original bytes, not a rebuilt receipt.
    match.write_bytes(original_match)
    recovered = run_game(exe, rom, user, out / "lease_j08_restored", "40",
                         POSITIVE_JOIN, video, timeout,
                         tournament_variant="lease-completed-rearm")
    verify_tournament_freeze(recovered)
    verify_cold_tournament_pages(recovered, standing, history, completed_rearm=True)
    reject_unexpected_stock_route(recovered, "J08 restored")
    restored_records = run_game(exe, rom, user, out / "lease_j08_records_restored",
                                "1", POSITIVE_JOIN, video, timeout)
    verify_j08_records(restored_records, 3, 0)
    if (credited() != hashes or active.read_bytes() != definition or
            session.read_bytes() != definition or pending[0].read_bytes() != c15_pending
            or not stage_unchanged()):
        raise ValueError("J08 exact restoration changed original evidence")
    (fault_evidence / "manifest.json").write_text(json.dumps({
        "affected_sidecar": str(match.relative_to(user)),
        "fault_sha256": fault_hashes, "restored_sha256": hashes,
        "release_gate_credit": 0,
    }, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    evidence = out / "lease_retry" / "earned_fixture"
    evidence.mkdir()
    for file in proof:
        (evidence / file.name).write_bytes(file.read_bytes())
    (evidence / "pending.urlaunch").write_bytes(c15_pending)
    (evidence / "manifest.json").write_text(json.dumps({
        "standing": standing, "history": history,
        "completed_rearm_denied": True,
        "c15_pending_sha256": hashlib.sha256(c15_pending).hexdigest(),
        "c15_external_exit_code": retry_process.returncode,
        "sha256": hashes, "owner_pending_sha256": hashlib.sha256(checkpoint).hexdigest(),
        "definition_sha256": hashlib.sha256(definition).hexdigest(),
        "c14_abandoned_pair_sha256": old_hashes,
        "c14_pending_sha256": hashlib.sha256(cut_pending).hexdigest(),
        "c14_external_exit_code": cut.returncode,
        "stage_external_exit_code": stage_process.returncode,
        "stage_pending_sha256": hashlib.sha256(stage_pending).hexdigest(),
        "stage_receipt_sha256": hashlib.sha256(staged_bytes).hexdigest(),
        "stage_abandoned_pair_sha256": {str(p.relative_to(user)): stage_hashes[str(p.relative_to(user))]
                                        for p in stage_pair},
        "release_gate_credit": 0,
    }, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def verify_j08_denied(log: str) -> None:
    ordered(log, (
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=1",
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=2",
        "UR_BALDOSA_MODERN_ROOT stock_rejected=tournament_evidence_rejected",
        "UR_BALDOSA_TOURNAMENT_J08 invalid_pair_denied=1 root_notice=EVENT DATA - RESTORE BACKUP",
    ), "J08 damaged pair")
    reject_unexpected_stock_route(log, "J08 damaged pair")
    if any(token in log for token in (
            "panel_opened=1", "UR_BALDOSA_TOURNAMENT_COLD", "fixture_armed=",
            "event_created=1", "receipt=committed", "UR_BALDOSA_NATIVE_MATCH CAPTURED=1")):
        raise ValueError("J08 damaged pair admitted tournament credit or gameplay")


def verify_j08_records(log: str, valid: int, unavailable: int) -> None:
    ordered(log, (
        "UR_BALDOSA_MODERN_ROOT matches_readonly=1 paired="
        f"{valid} unavailable={unavailable} selected={valid}",
        "UR_BALDOSA_MODERN_ROOT records_page=2p",
        "UR_BALDOSA_MODERN_ROOT records_closed=1",
    ), "J08 Records")
    if (log.count("UR_BALDOSA_MODERN_ROOT matches_readonly=1 ") != 1 or
            log.count("UR_BALDOSA_MODERN_ROOT records_last_2p=") != 1 or
            any(token in log for token in ("UR_BALDOSA_NATIVE_MATCH CAPTURED=1",
                                          "UR_BALDOSA_NATIVE_RESULT observed=1"))):
        raise ValueError("J08 Records invented or lost healthy history")


def verify_tournament_p2_hotplug(log: str) -> None:
    """Require two real freezes separated by a revoked join and fresh P2 edge."""
    freeze = "UR_BALDOSA_TOURNAMENT_FREEZE "
    hot = "UR_BALDOSA_TOURNAMENT_HOTPLUG "
    root = "UR_BALDOSA_MODERN_ROOT "
    opened = "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1"
    receipts = [line for line in log.splitlines() if line.startswith(freeze)]
    if len(receipts) != 4:
        raise ValueError("Tournament hotplug: expected two complete freezes")
    verify_tournament_freeze("\n".join(receipts[:2]))
    verify_tournament_freeze("\n".join(receipts[2:]))
    milestones = [line for line in log.splitlines() if
                  line.startswith((freeze, hot, opened, root + "join_opened=",
                                   root + "join_confirmed ", root + "join_seat_left ",
                                   root + "stock_rejected="))]
    join = [root + "join_opened=1 players=2", root + "join_confirmed seat=1"]
    expected = [
        *join, root + "join_confirmed seat=2", opened, receipts[0],
        hot + "original_frozen=1", hot + "detached=1",
        root + "join_seat_left seat=2 confirmation_cleared=1",
        root + "stock_rejected=join_authority_changed", receipts[1],
        hot + "revoked_resumed_root=1", hot + "replacement_unconfirmed=1",
        *join, hot + "fresh_p2_required=1",
        root + "join_confirmed seat=2", opened, receipts[2],
        hot + "replacement_confirmed_frozen=1", receipts[3], hot + "closed_root=1",
    ]
    if milestones != expected:
        raise ValueError("Tournament hotplug: incomplete or unordered fresh-join evidence")
    reject_unexpected_stock_route(log, "tournament hotplug")
    if any(token in log for token in ("event_created=1", "fixture_armed=", "receipt=committed")):
        raise ValueError("Tournament hotplug: unexpected event or receipt publication")


def verify_tournament_p2_modal_input(log: str) -> None:
    """Require actual modal isolation and actual mapped guest-input release/repress evidence."""
    prefix = "UR_BALDOSA_TOURNAMENT_P2 "
    receipts = [line for line in log.splitlines() if line.startswith(prefix)]
    expected = [
        prefix + "modal_back_repress_ignored=1",
        prefix + "modal_start_held_ignored=1",
        prefix + "resumed_held_mapped=0000",
        prefix + "released_mapped=0000",
    ]
    if len(receipts) != 5 or receipts[:4] != expected:
        raise ValueError("Tournament P2 modal/held/release evidence missing or unordered")
    if receipts[4] != prefix + "fresh_mapped=0008 final_mapped=0000":
        raise ValueError("Tournament P2 fresh press did not reach and release guest input")
    multi = "UR_BALDOSA_TOURNAMENT_P2_MULTIBIT "
    expected_multi = [multi + stage for stage in (
        "held_preopen_right_confirmation_south_start=1",
        "resumed_all_held_neutral=1",
        "fresh_south=0001 other_held_neutral=1",
        "right_released_start_held_neutral=1",
        "fresh_right=0080 final_neutral=1",
    )]
    if [line for line in log.splitlines() if line.startswith(multi)] != expected_multi:
        raise ValueError("Tournament P2 independent A/Right/Start evidence missing or unordered")
    boundary = "UR_BALDOSA_TOURNAMENT_P2_BOUNDARY "
    edges = [line[len(boundary):] for line in log.splitlines() if line.startswith(boundary)]
    if len(edges) != 4 or edges[0] != "preopen_right=1 confirmation_south_start=1":
        raise ValueError("Tournament P2 opening-edge evidence missing")
    last = re.fullmatch(r"last_active frame=(\d+) frozen=(\d+) host_owns=1 p2=0000", edges[1])
    resumed = re.fullmatch(r"first_resumed frame=(\d+) host_owns=[01] p2=0000", edges[2])
    guest = re.fullmatch(r"first_guest_owned frame=(\d+) p2=0000", edges[3])
    if not last or not resumed or not guest or not (
            int(last[1]) + 1 == int(last[2]) == int(resumed[1]) <= int(guest[1])):
        raise ValueError("Tournament P2 last-active/first-resumed boundary not neutral or ordered")
    east = "UR_BALDOSA_TOURNAMENT_P2_EAST "
    expected_east = [east + stage for stage in (
        "pressed_only_in_modal=1",
        "resumed_held_neutral=1",
        "released_neutral=1",
    )]
    lines = log.splitlines()
    if [line for line in lines if line.startswith(east)] != expected_east:
        raise ValueError("Tournament P2 modal-only East held/release evidence missing or unordered")
    # Reuse the already-proven ordinary race's East stunt instead of
    # introducing a stock-menu Accept edge. Exact mapped SNES A (0100)
    # is independently added to, then removed from, the held Right (0080).
    # The actual native trace logs every changed mapped word on this route.
    filter_prefix = "UR_BALDOSA_TOURNAMENT_P2_FILTER "
    trace = [line[len(filter_prefix):] for line in
             lines[lines.index(receipts[4]) + 1:] if line.startswith(filter_prefix)]
    pattern = re.compile(r"frame=(\d+) host_owns=0 incoming=(\w{3}) filtered=\2 accepted=\2")
    observed = [pattern.fullmatch(line) for line in trace]
    if not any(a and b and c and (a[2], b[2], c[2]) == ("080", "180", "080")
               and int(a[1]) < int(b[1]) and int(c[1]) - int(b[1]) == 30
               for a, b, c in zip(observed, observed[1:], observed[2:])):
        raise ValueError("Tournament P2 fresh SNES A race edge missing or contaminated")


def verify_cold_tournament_pages(log: str, standings: str, history: str, *,
                                 completed_rearm: bool = False) -> None:
    # Mode 40 returns from History to Standings before closing the panel.
    # Require that exact navigation sequence, not global marker uniqueness.
    # All other ordered() callers retain their strict single-line contract.
    expected = [
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        "UR_BALDOSA_TOURNAMENT_COLD painted=STANDINGS",
        "UR_BALDOSA_TOURNAMENT_COLD standings=" + standings,
        *([
            "UR_BALDOSA_TOURNAMENT_COLD painted=FIXTURES",
            "UR_BALDOSA_TOURNAMENT_COMPLETED rearm_denied=1 stock_denied=1",
        ] if completed_rearm else []),
        "UR_BALDOSA_TOURNAMENT_COLD painted=HISTORY",
        "UR_BALDOSA_TOURNAMENT_COLD history=" + history,
        "UR_BALDOSA_TOURNAMENT_COLD painted=STANDINGS",
    ]
    observed = [line for line in log.splitlines()
                if "UR_BALDOSA_TOURNAMENT_COLD" in line
                or "UR_BALDOSA_TOURNAMENT_COMPLETED" in line
                or "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened" in line]
    if observed != expected:
        raise ValueError(f"cold tournament: expected exact page sequence {expected!r}, got {observed!r}")


def verify_completed_tournament(log: str, races: list[tuple[str, str, dict]],
                                prior_history: str) -> tuple[str, str, list[str]]:
    # Independently derive every W/D/L/points/rank row from the six source
    # results, rather than using the reducer or reading the displayed winner.
    stats = {name: [0, 0, 0, 0] for name in ("andrew", "martin", "mike")}
    pairs = {(a, b) for a, b, _ in races}
    if len(races) != 6 or pairs != {(a, b) for a in stats for b in stats if a != b}:
        raise ValueError("Completed event lacks all six ordered participant pairs")
    for a, b, result in races:
        winner = result["winner"]
        if winner == 0:
            for name in (a, b):
                stats[name][1] += 1
                stats[name][3] += 1
        elif winner in (1, 2):
            win, loss = (a, b) if winner == 1 else (b, a)
            stats[win][0] += 1
            stats[win][3] += 3
            stats[loss][2] += 1
        else:
            raise ValueError("Invalid source winner")
    order = sorted(stats, key=lambda n: (-stats[n][3], -stats[n][0], n))
    top = (stats[order[0]][3], stats[order[0]][0])
    leaders = [n for n in order if (stats[n][3], stats[n][0]) == top]
    standings = (f"CHAMPION: {leaders[0].upper()}" if len(leaders) == 1
                 else f"EVENT TIED ON {top[0]} PTS")
    new_history = (f"{leaders[0].upper()} WON" if len(leaders) == 1 else "TIE") + "  3 RACERS"
    history = " | ".join(sorted((prior_history, new_history)))
    rows = []
    previous = None
    rank = 0
    for i, name in enumerate(order, 1):
        wins, draws, losses, points = stats[name]
        key = (points, wins)
        if key != previous:
            rank = i
        previous = key
        rows.append(f"{rank} {name.upper():10}{wins:2} {draws:2} {losses:2} {points:2}")
    verify_cold_tournament_pages(log, standings, history)
    observed = [line.removeprefix("UR_BALDOSA_TOURNAMENT_FINAL row=")
                for line in log.splitlines()
                if line.startswith("UR_BALDOSA_TOURNAMENT_FINAL row=")]
    if observed != rows:
        raise ValueError(f"Completed standings: expected {rows!r}, got {observed!r}")
    return standings, history, rows


def verify_keyboard_plus_pad(log: str) -> None:
    """Require the real guest's 2P stock admission, not merely a join request."""
    ordered(log, ("UR_BALDOSA_MODERN_ROOT join_opened=1 players=2",
                  "UR_BALDOSA_MODERN_ROOT join_confirmed seat=1",
                  "UR_BALDOSA_MODERN_ROOT join_pad_moved from=1 to=2",
                  "UR_BALDOSA_MODERN_ROOT join_confirmed seat=2",
                  "UR_BALDOSA_MODERN_ROOT stock_requested players=2",
                  "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d"),
            "keyboard+pad")
    # run_game concatenates the host's stdout before the Modern root's
    # stderr. Offsets between UR_CONTROLLER_SEAT and UR_BALDOSA_MODERN_ROOT
    # therefore are NOT event chronology. The root's join_pad_moved marker
    # is emitted only after the real seat_move succeeds; the root's stock
    # observer checks the confirmed P2 owner through the guest transition.
    # Conservatively reject any other host ownership change in the entire
    # capture. Post-admission teardown cannot be distinguished from earlier
    # churn using these two independently buffered streams.
    moves = list(re.finditer(
        r"(?m)^(?:\[[^\]\r\n]+\]\s*)?UR_CONTROLLER_SEAT "
        r"move instance=(\d+) from=0 to=1\b[^\r\n]*$", log
    ))
    if len(moves) != 1:
        raise ValueError("keyboard+pad: the host did not move the pad to seat 2 once")
    move = moves[0]
    # One real SDL device must have owned host seat 0 before that same
    # instance moved to seat 1. Do not mistake an arbitrary reassignment
    # (or an absent initial seat) for a stable two-player admission.
    initial = list(re.finditer(
        r"(?m)^(?:\[[^\]\r\n]+\]\s*)?UR_CONTROLLER_SEAT "
        r"assign instance=(\d+) seat=0\b[^\r\n]*$", log
    ))
    if (len(initial) != 1 or initial[0].start() >= move.start()
            or initial[0].group(1) != move.group(1)):
        raise ValueError(
            "keyboard+pad: exactly one initial SDL P1 assignment for moved pad required"
        )
    host_events = list(re.finditer(
        r"(?m)^(?:\[[^\]\r\n]+\]\s*)?UR_CONTROLLER_SEAT "
        r"(?:assign|vacate|move|claim)\b[^\r\n]*$", log
    ))
    for event in host_events:
        if event.start() in (move.start(), initial[0].start()):
            continue  # Exactly the one validated initial assignment and move.
        raise ValueError(
            "keyboard+pad: host seat ownership changed during captured join: "
            + event.group(0)
        )
    for forbidden in ("join_rejected", "join_seat_left", "stock_rejected=",
                      "stock_requested players=1", "stock_entered players=1"):
        if forbidden in log:
            raise ValueError(f"keyboard+pad: unexpected {forbidden}")



def verify_two_virtual_pads(log: str) -> None:
    """Require distinct host-seated SDL pads and actual guest 2P admission."""
    stages = (
        "UR_BALDOSA_MODERN_ROOT join_opened=1 players=2",
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=1",
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=2",
        "UR_BALDOSA_MODERN_ROOT stock_requested players=2",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
    )
    ordered(log, stages, "two virtual pads")
    assignments = [
        (int(m.group(1)), int(m.group(2)), m.start())
        for m in re.finditer(
            r"(?m)^\[Gamepad\] UR_CONTROLLER_SEAT assign "
            r"instance=(\d+) seat=([01]) reason=[^\r\n]+$", log
        )
    ]
    if (len(assignments) != 2 or
            {seat for _, seat, _ in assignments} != {0, 1} or
            len({instance for instance, _, _ in assignments}) != 2):
        raise ValueError("two virtual pads: two distinct host seats not observed")
    # The concatenated host stdout is not synchronized with root stderr.
    # Keep the canonical stdout-before-stderr grouping as a capture-integrity
    # check, but never infer a guest-time seat lease from string offsets.
    if any(pos >= log.index(stages[0]) for _, _, pos in assignments):
        raise ValueError("two virtual pads: host/root log streams interleaved")
    # A host vacate/move/claim anywhere in this capture is conservatively
    # disqualifying: the combined log cannot establish whether it happened
    # before or after guest stock admission. The source root also checks the
    # P2 owner's actual seat on every frame while stock handoff is pending.
    churn = re.search(
        r"(?m)^(?:\[[^\]\r\n]+\]\s*)?UR_CONTROLLER_SEAT "
        r"(?:vacate|move|claim)\b[^\r\n]*$", log,
    )
    if churn:
        raise ValueError(
            "two virtual pads: host seat ownership changed during capture: "
            + churn.group(0)
        )
    for forbidden in ("join_pad_moved", "join_seat_left", "join_rejected",
                      "stock_rejected=", "stock_requested players=1",
                      "stock_entered players=1", "lone_pad_promoted"):
        if forbidden in log:
            raise ValueError(f"two virtual pads: unexpected {forbidden}")


def verify_owner_disconnect(log: str) -> None:
    """Require a distinct SDL P2 host detach and root-level withdrawal.

    run_game captures stdout and stderr separately, then concatenates them.
    The SDL host emits UR_CONTROLLER_SEAT to stdout; the Modern root emits
    join_* to stderr. Cross-stream string offsets therefore DO NOT encode
    real event order. Enforce each stream's independent order, exact device
    identity, and the root's causal source-owner guard instead.
    """
    stages = (
        "UR_BALDOSA_MODERN_ROOT join_opened=1 players=2",
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=2",
        "UR_BALDOSA_MODERN_ROOT join_seat_left seat=2 confirmation_cleared=1",
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=1",
    )
    ordered(log, stages, "owner leaves")
    assignments = [
        (int(m.group(1)), int(m.group(2)), m.start())
        for m in re.finditer(
            r"(?m)^\[Gamepad\] UR_CONTROLLER_SEAT assign "
            r"instance=(\d+) seat=([01]) reason=[^\r\n]+$", log
        )
    ]
    if (len(assignments) != 2 or
            {seat for _, seat, _ in assignments} != {0, 1} or
            len({instance for instance, _, _ in assignments}) != 2):
        raise ValueError("owner leaves: distinct initial host seats not observed")
    p2_instance = next(instance for instance, seat, _ in assignments if seat == 1)
    vacates = [
        (int(m.group(1)), int(m.group(2)), m.start())
        for m in re.finditer(
            r"(?m)^\[Gamepad\] UR_CONTROLLER_SEAT vacate "
            r"instance=(\d+) seat=([01]) key=[0-9a-fA-F]+$", log
        )
    ]
    if (len(vacates) != 1 or
            vacates[0][0] != p2_instance or vacates[0][1] != 1 or
            vacates[0][2] <= max(pos for _, _, pos in assignments)):
        raise ValueError("owner leaves: actual assigned P2 SDL seat vacate missing")
    # A synthetic join marker cannot substitute for the native host's
    # unique P2 detach. Seat moves/claims would also invalidate continuity.
    churn = re.findall(
        r"(?m)^\[Gamepad\] UR_CONTROLLER_SEAT (?:move|claim)\b[^\r\n]*$",
        log,
    )
    if churn:
        raise ValueError("owner leaves: unexpected host seat move/claim")
    reject_unexpected_stock_route(log, "owner leaves")
    if lines(log, "join_pad_moved"):
        raise ValueError("owner leaves: a pad moved while keyboard P1 held seat 1")


def require_single_pad_seat_continuity(log: str, label: str) -> None:
    """Reject seat loss/replacement in a claimed continuous one-pad journey.

    Host SDL seat logs arrive on stdout and product milestones on stderr.
    Their concatenated order is not a clock, so check the entire native log.
    """
    host_assignments = re.findall(
        r"(?m)^\[Gamepad\] UR_CONTROLLER_SEAT assign "
        r"instance=(\d+) seat=([01]) reason=[^\r\n]+$", log
    )
    if len(host_assignments) != 1 or host_assignments[0][1] != "0":
        raise ValueError(f"{label}: exactly one SDL P1 assignment required")
    if re.search(
        r"(?m)^\[Gamepad\] UR_CONTROLLER_SEAT (?:move|claim|vacate)\b", log
    ):
        raise ValueError(f"{label}: unexpected SDL ownership change")


def verify_five_destination_pad_journey(log: str, *, frontend_width: int = 342) -> None:
    """One SDL P1 device, one native process, all five Modern destinations.

    SDL seat logs are stdout and product/view logs are stderr, so enforce
    chronology only among product/view markers, not across the two streams.
    This establishes native title/root/modal/stock entry, NOT a finished
    original race, returned result, physical controller, or release gate.
    """
    require_single_pad_seat_continuity(log, "five destinations")
    # The native frontend has exactly two source-defined layouts. Bind the
    # requested layout explicitly; do not accept either raster indiscriminately.
    root_geometry = {256: "8,10,240,204", 342: "11,10,320,204"}[frontend_width]
    raster = f"{frontend_width}x224"

    selections = re.findall(
        r"(?m)^UR_BALDOSA_MODERN_ROOT selected=(\d+)$", log
    )
    if selections != ["1", "2", "3", "4", "3", "2", "1", "0"]:
        raise ValueError(f"five destinations: actual root selections differ: {selections}")

    # All these source-owned events share stderr ordering. In particular,
    # the painted destination receipt must follow opening the actual modal.
    stages = (
        r"^UR_BALDOSA_MODERN_TITLE entered_root=1 frame=\d+ input_owned=1$",
        r"^UR_BALDOSA_MODERN_ROOT practice_opened=1 available=\d+ course=\d+ source_menu_required=1$",
        rf"^UR_BALDOSA_MODERN_DESTINATION stage=practice-picker raster={raster} root={root_geometry} source=modern_product_view$",
        r"^UR_BALDOSA_MODERN_ROOT practice_closed=1$",
        r"^UR_BALDOSA_MODERN_ROOT join_opened=1 players=2$",
        rf"^UR_BALDOSA_MODERN_DESTINATION stage=multiplayer-join raster={raster} root={root_geometry} source=modern_product_view$",
        r"^UR_BALDOSA_MODERN_ROOT join_closed=1$",
        r"^UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=\d+ unavailable=\d+$",
        rf"^UR_BALDOSA_MODERN_DESTINATION stage=records-1p raster={raster} root={root_geometry} source=modern_product_view$",
        r"^UR_BALDOSA_MODERN_ROOT records_closed=1$",
        r"^UR_BALDOSA_MODERN_ROOT options_opened row=[^\r\n]+$",
        rf"^UR_BALDOSA_MODERN_DESTINATION stage=options raster={raster} root={root_geometry} source=modern_product_view$",
        r"^UR_BALDOSA_MODERN_ROOT options_closed row=[^\r\n]+$",
        r"^UR_BALDOSA_MODERN_ROOT stock_requested players=1$",
        r"^UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c$",
    )
    positions = []
    for stage in stages:
        matches = list(re.finditer(stage, log, re.MULTILINE))
        if len(matches) != 1:
            raise ValueError(f"five destinations: missing/duplicate native stage {stage!r}")
        positions.append(matches[0].start())
    if positions != sorted(positions) or len(set(positions)) != len(positions):
        raise ValueError("five destinations: native modal/guest stages out of order")
    # Controller navigation is not visible acceptance if title/root never
    # rendered. Keep these witnesses in the same native product stream.
    title_paint = list(re.finditer(
        rf"(?m)^UR_BALDOSA_MODERN_TITLE painted=1 raster={raster} host=modern$", log))
    root_paint = list(re.finditer(
        r"(?m)^UR_BALDOSA_MODERN_ROOT painted=1 destinations=5 renderer=shared$", log))
    if len(title_paint) != 1 or len(root_paint) != 1:
        raise ValueError("five destinations: native title/root paint missing or duplicated")
    first_selection = re.search(r"(?m)^UR_BALDOSA_MODERN_ROOT selected=1$", log)
    if first_selection is None or not (title_paint[0].start() < positions[0] <
            root_paint[0].start() < first_selection.start()):
        raise ValueError("five destinations: controller navigated before native title/root paint")
    # A list of eight cursor indices alone could be spliced from a different
    # route. Bind each selection to the specific modal it actually opened.
    cursor_positions = [
        m.start() for m in re.finditer(
            r"(?m)^UR_BALDOSA_MODERN_ROOT selected=\d+$", log
        )
    ]
    expected_windows = (
        (positions[0], positions[1]),   # title -> Practice
        (positions[3], positions[4]),   # Practice back -> Multiplayer
        (positions[6], positions[7]),   # Multiplayer back -> Records
        (positions[9], positions[10]),  # Records back -> Options
    )
    if any(not (lo < cursor_positions[i] < hi)
           for i, (lo, hi) in enumerate(expected_windows)):
        raise ValueError("five destinations: root selection not bound to opened modal")
    if not all(positions[12] < pos < positions[13]
               for pos in cursor_positions[4:]):
        raise ValueError("five destinations: Play return cursor path misplaced")
    for forbidden in ("UR_BALDOSA_MODERN_DESTINATION paint_refused=1",
                      "practice_unavailable=1", "join_unavailable=1",
                      "stock_requested players=2", "stock_entered players=2",
                      "stock_rejected=", "stock_aborted=", "active_profile_stale=1",
                      "join_pad_moved", "join_seat_left"):
        if forbidden in log:
            raise ValueError(f"five destinations: unexpected {forbidden}")




def verify_controller_only_two_pad_root(log: str) -> None:
    """Title -> painted Practice -> painted 2P join -> genuine stock 2P.

    Both pads must be native SDL virtual devices, with independent host seats
    and P1/P2 confirmations. Host seat stdout is concatenated before product
    stderr, so only compare order within the product stream. This remains
    hosted acceptance, never physical-controller or release-gate evidence.
    """
    verify_two_virtual_pads(log)
    selections = re.findall(
        r"(?m)^UR_BALDOSA_MODERN_ROOT selected=(\d+)\r?$", log
    )
    if selections != ["1", "2"]:
        raise ValueError(f"controller-only 2P root: wrong selections {selections}")
    stages = (
        r"^UR_BALDOSA_MODERN_TITLE painted=1 raster=342x224 host=modern\r?$",
        r"^UR_BALDOSA_MODERN_TITLE entered_root=1 frame=\d+ input_owned=1\r?$",
        r"^UR_BALDOSA_MODERN_ROOT painted=1 destinations=5 renderer=shared\r?$",
        r"^UR_BALDOSA_MODERN_ROOT selected=1\r?$",
        r"^UR_BALDOSA_MODERN_ROOT practice_opened=1 available=\d+ course=\d+ source_menu_required=1\r?$",
        r"^UR_BALDOSA_MODERN_DESTINATION stage=practice-picker raster=342x224 root=11,10,320,204 source=modern_product_view\r?$",
        r"^UR_BALDOSA_MODERN_ROOT practice_closed=1\r?$",
        r"^UR_BALDOSA_MODERN_ROOT selected=2\r?$",
        r"^UR_BALDOSA_MODERN_ROOT join_opened=1 players=2\r?$",
        r"^UR_BALDOSA_MODERN_DESTINATION stage=multiplayer-join raster=342x224 root=11,10,320,204 source=modern_product_view\r?$",
        r"^UR_BALDOSA_MODERN_ROOT join_confirmed seat=1\r?$",
        r"^UR_BALDOSA_MODERN_ROOT join_confirmed seat=2\r?$",
        r"^UR_BALDOSA_MODERN_ROOT stock_requested players=2\r?$",
        r"^UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d\r?$",
    )
    positions = []
    for stage in stages:
        matches = list(re.finditer(stage, log, re.MULTILINE))
        if len(matches) != 1:
            raise ValueError(
                f"controller-only 2P root: missing/duplicate stage {stage!r}"
            )
        positions.append(matches[0].start())
    if positions != sorted(set(positions)):
        raise ValueError("controller-only 2P root: source route out of order")
    for forbidden in (
        "UR_BALDOSA_MODERN_ROOT join_closed=1",
        "UR_BALDOSA_MODERN_ROOT practice_unavailable=1",
        "UR_BALDOSA_MODERN_ROOT join_unavailable=1",
        "UR_BALDOSA_MODERN_DESTINATION paint_refused=1",
        "UR_BALDOSA_MODERN_ROOT stock_requested players=1",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=1",
    ):
        if forbidden in log:
            raise ValueError(f"controller-only 2P root: unexpected {forbidden}")


def verify_controller_only_two_pad_race(log: str, *, course: str = "course:01",
                                        opponent: str = "andrew",
                                        p1_profile: str = "mike") -> dict:
    """Same two SDL pads: painted title/2P join -> stock GO -> earned match.

    Original 2P result and canonical match publication remain separate
    source-owned witnesses. A synthetic route marker alone never passes.
    """
    verify_controller_only_two_pad_root(log)
    stock = log.index("UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d")
    rider, picker = {"andrew": (1, "right"), "martin": (2, "down"),
                     "mike": (0, "left")}[opponent]
    p1_rider = {"mike": 0, "andrew": 1, "martin": 2}[p1_profile]
    if p1_profile == "martin" and opponent == "mike":
        picker = "up"
    drive_frames = 6000 if course == "course:04" else 3190
    patterns = (
        r"^UR_BALDOSA_MODERN_TWO_PAD_RACE source_stock_setup=1 menu=3d phase=f60c\r?$",
        rf"^UR_BALDOSA_MODERN_TWO_PAD_RACE source_p2_picker={picker} seat=2\r?$",
        r"^UR_BALDOSA_MODERN_TWO_PAD_RACE source_start_pulses=5 seats=1,2\r?$",
        r"^UR_BALDOSA_MODERN_TWO_PAD_RACE source_go=1 phase=8610 ticker=[1-9][0-9]*\r?$",
        rf"^UR_BALDOSA_MODERN_TWO_PAD_RACE source_input_completed=1 frames={drive_frames}\r?$",
    )
    positions = []
    for pattern in patterns:
        matches = list(re.finditer(pattern, log, re.MULTILINE))
        if len(matches) != 1:
            raise ValueError(f"two-pad race: missing/duplicate source stage {pattern!r}")
        positions.append(matches[0].start())
    if not (stock < positions[0] < positions[1] < positions[2] < positions[3] < positions[4]):
        raise ValueError("two-pad race: stock setup, source GO or SDL drive out of order")
    # This existing native observer independently checks source result,
    # P1/P2 rider identity, input history and actual paired publication.
    from baldosa_native_2p_records_probe import source_match_published
    result = source_match_published(
        log, p1_profile=p1_profile, p2_profile=opponent, p1_rider=p1_rider, p2_rider=rider,
        course=course,
    )
    if log.index("UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-2p") <= positions[3]:
        raise ValueError("two-pad race: result preceded source GO")
    return result


def verify_successor_finish_chronology(log: str, result: dict) -> None:
    """Independent stock line snapshots must agree with the published pair."""
    samples = [tuple(map(int, m.groups())) for m in re.finditer(
        r"(?m)^UR_BALDOSA_TWO_PAD_RESULT_CHRONOLOGY frame=(\d+) "
        r"phase=f60c menu=f9 active=0 sram=(\d+),(\d+) "
        r"laps=(\d+),(\d+) line=(-?\d+),(-?\d+)\r?$", log)]
    host = result["source_result_host"]
    samples = [sample for sample in samples if sample[0] <= host]
    if not samples or host <= samples[0][0]:
        raise ValueError("Successor published before stock F9 writer frame")
    _, s1, s2, laps1, laps2, line1, line2 = samples[-1]
    if (laps1 != 0 or laps2 != 0 or min(line1, line2) <= 0 or
            (s1, s2) != (line1, line2) or
            (s1, s2) != (result["p1_hundredths"], result["p2_hundredths"])):
        raise ValueError("Successor published stale or mismatched stock finish times")


def verify_five_destination_pad_return(log: str) -> None:
    """Require the same SDL pad to back out of genuine stock 1P into Modern.

    The original X backtrack is delivered to the guest while it owns input;
    only a later fresh B at observed MAIN D7 may reopen the shared root.
    This does not claim a completed race, result or physical controller.
    """
    reopened = "UR_BALDOSA_MODERN_ROOT reopened=1 menu=d7 guest_writes=0"
    if log.count(reopened) != 1:
        raise ValueError("pad return: missing/duplicate source-admitted root reentry")
    # Before the source reentry the existing strict five-destination
    # acceptance must still pass with exactly one seated SDL P1 device.
    verify_five_destination_pad_journey(log[:log.index(reopened)])
    # Prefix-only validation misses unplug/reassignment after root reentry.
    require_single_pad_seat_continuity(log, "pad return")
    stages = (
        "UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c",
        "UR_BALDOSA_MODERN_PAD_RETURN guest_back_x=1 source_menu=3c",
        "UR_BALDOSA_MODERN_PAD_RETURN root_back_b=1 source_menu=d7",
        reopened,
    )
    witnesses = stages + (
        "UR_BALDOSA_MODERN_PAD_RETURN reopened=1 source_menu=d7",
        "UR_BALDOSA_MODERN_ROOT reopened_painted=1 renderer=shared",
    )
    positions = {}
    for stage in witnesses:
        matches = [m.start() for m in re.finditer(
            rf"(?m)^{re.escape(stage)}$", log)]
        if len(matches) != 1:
            raise ValueError(f"pad return: missing/duplicate native stage {stage!r}")
        positions[stage] = matches[0]
    if (list(map(positions.get, stages)) !=
            sorted(positions[stage] for stage in stages)):
        raise ValueError("pad return: source X/B/MAIN/root reentry out of order")
    # SDL presentation may occur between the host B edge and the next
    # simulated guest frame. Both repaint and post-event acknowledgement
    # must follow actual source-admitted reentry, but neither is ordered
    # relative to the other.
    if any(positions[stage] <= positions[reopened] for stage in witnesses[4:]):
        raise ValueError("pad return: root repaint/ack preceded source reentry")
    if "UR_BALDOSA_MODERN_ROOT stock_entered players=2" in log:
        raise ValueError("pad return: unintended 2P admission")

    # A repainted root can still be unusable if guest->host controller focus
    # was not restored. Require the same SDL pad to navigate from Play to
    # Records, open a genuinely painted archive and close it with B.
    tail = log[positions[reopened] + len(reopened):]
    post_stages = (
        r"^UR_BALDOSA_MODERN_ROOT selected=1$",
        r"^UR_BALDOSA_MODERN_ROOT selected=2$",
        r"^UR_BALDOSA_MODERN_ROOT selected=3$",
        r"^UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=\d+ unavailable=\d+$",
        r"^UR_BALDOSA_MODERN_DESTINATION stage=records-1p raster=342x224 root=11,10,320,204 source=modern_product_view$",
        r"^UR_BALDOSA_MODERN_ROOT records_closed=1$",
    )
    post_positions = []
    for stage in post_stages:
        matches = list(re.finditer(stage, tail, re.MULTILINE))
        if len(matches) != 1:
            raise ValueError(f"pad return: missing/duplicate post-return Records stage {stage!r}")
        post_positions.append(matches[0].start())
    if post_positions != sorted(post_positions) or len(set(post_positions)) != len(post_positions):
        raise ValueError("pad return: post-return controller Records journey out of order")
    # The root and its selection events share the product stderr stream.
    # A late compositor repaint must not satisfy a controller journey that
    # already navigated an unpainted root. The previous check required a
    # repaint after reentry, but did not bind it before the first selection.
    repaint = "UR_BALDOSA_MODERN_ROOT reopened_painted=1 renderer=shared"
    if positions[repaint] >= positions[reopened] + len(reopened) + post_positions[0]:
        raise ValueError("pad return: controller navigated before root repaint")
    if "UR_BALDOSA_MODERN_ROOT stock_requested" in tail:
        raise ValueError("pad return: unexpected stock relaunch after reentry")


def verify_five_destination_pad_race(log: str, *, frontend_width: int = 342,
                                     course: str = "course:01") -> None:
    """Require source-settled 1P after one uninterrupted SDL controller route.

    The original guest result observer and saved archive remain authorities.
    This does not yet establish controller navigation AFTER the result.
    """
    verify_five_destination_pad_journey(log, frontend_width=frontend_width)
    require_single_pad_seat_continuity(log, "pad earned race")
    # Root/fixture markers share product stderr. The native result observer
    # may use another stream; run_game concatenates stdout before stderr, so
    # no cross-stream offset is a legitimate chronology witness.
    markers = (
        r"^UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c$",
        r"^UR_BALDOSA_MODERN_PAD_RACE source_stock_setup=1 menu=3c$",
        r"^UR_BALDOSA_MODERN_PAD_RACE source_start_pulses=4$",
        r"^UR_BALDOSA_MODERN_PAD_RACE source_go=1 phase=8610 ticker=[1-9][0-9]*$",
    )
    found = [list(re.finditer(marker, log, re.MULTILINE)) for marker in markers]
    if any(len(matches) != 1 for matches in found):
        raise ValueError("pad earned race: source GO milestones missing or duplicated")
    positions = [matches[0].start() for matches in found]
    if positions != sorted(positions):
        raise ValueError("pad earned race: stock/GO ordering invalid")
    result = re.findall(
        r"(?m)^UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p "
        r"race_host=([0-9]+) result_host=([0-9]+) "
        r"finish_ticks60=([0-9]+) input_frames=([0-9]+) "
        r"input_runs=([0-9]+) published=([01])$", log)
    if len(result) != 1:
        raise ValueError("pad earned race: genuine native result missing or duplicated")
    race_host, result_host, ticks, input_frames, input_runs, published = (
        int(value) for value in result[0]
    )
    if (race_host >= result_host or ticks <= 0 or input_frames <= 0 or
            input_runs <= 0 or published != 1):
        raise ValueError("pad earned race: source result not settled/published")
    if len(re.findall(
            r"(?m)^UR_BALDOSA_NATIVE_RUN CAPTURED=1 mode=race-1p "
            rf"profile=mike course={re.escape(course)} ", log)) != 1:
        raise ValueError(f"pad earned race: actual Mike {course} capture missing")
    if ("UR_BALDOSA_NATIVE_RUN SAVE_PENDING=1" in log or
            "UR_BALDOSA_NATIVE_RUN NOT_SAVED=1" in log):
        raise ValueError("pad earned race: canonical run not durably published")



def verify_five_destination_pad_post_result(log: str, *, frontend_width: int = 342,
                                            course: str = "course:01") -> None:
    """Require the source-documented result-to-MAIN path and earned Records.

    Host controller stdout and product stderr are concatenated, not one
    synchronized clock. Order only the product's own stderr markers.
    """
    reopened = "UR_BALDOSA_MODERN_ROOT reopened=1 menu=d7 guest_writes=0"
    if log.count(reopened) != 1:
        raise ValueError("pad earned return: missing/duplicate source reentry")
    # The original five-destination verifier requires exactly eight root
    # selections and one Records open; post-return navigation adds more.
    verify_five_destination_pad_race(log[:log.index(reopened)], frontend_width=frontend_width,
                                     course=course)
    require_single_pad_seat_continuity(log, "pad earned return")
    # These markers share the product stderr stream, so the original RESULT
    # observation must occur after controller race input finishes and before
    # the A press that advances from RESULT to TRACK. A late/duplicate RESULT
    # observation is not evidence of a valid source-driven transition.
    observed_results = list(re.finditer(
        r"(?m)^UR_BALDOSA_MODERN_PAD_POST source_observed "
        r"frame=\d+ menu=99 race=[0-9a-f]{2} stage=0$", log))
    if len(observed_results) != 1:
        raise ValueError("pad earned return: missing/duplicate original result observation")
    # The documented original source route is RESULT 99 -> TRACK F6 (A),
    # then TOUR 6D -> RIDER 3C -> MAIN D7 (X each). Only a fresh B
    # from MAIN may reopen Modern. Never accept a direct host teleport.
    stages = (
        "UR_BALDOSA_MODERN_PAD_RACE source_input_completed=1",
        "UR_BALDOSA_MODERN_PAD_POST result_continue_a=1 source_menu=99",
        "UR_BALDOSA_MODERN_PAD_POST track_back_x=1 source_menu=f6",
        "UR_BALDOSA_MODERN_PAD_POST tour_back_x=1 source_menu=6d",
        "UR_BALDOSA_MODERN_PAD_POST rider_back_x=1 source_menu=3c",
        "UR_BALDOSA_MODERN_PAD_POST root_back_b=1 source_menu=d7",
        reopened,
    )
    positions = []
    for marker in stages:
        matches = list(re.finditer(rf"(?m)^{re.escape(marker)}$", log))
        if len(matches) != 1:
            raise ValueError(f"pad earned return: missing/duplicate {marker!r}")
        positions.append(matches[0].start())
    if positions != sorted(positions):
        raise ValueError("pad earned return: source menu return order invalid")
    if not positions[0] < observed_results[0].start() < positions[1]:
        raise ValueError("pad earned return: original result observed outside source transition")
    tail_start = positions[-1] + len(stages[-1])
    tail = log[tail_start:]
    acknowledgements = (
        "UR_BALDOSA_MODERN_PAD_POST reopened=1 source_menu=d7",
        "UR_BALDOSA_MODERN_ROOT reopened_painted=1 renderer=shared",
    )
    for marker in acknowledgements:
        matches = list(re.finditer(rf"(?m)^{re.escape(marker)}$", log))
        if len(matches) != 1 or matches[0].start() <= positions[-1]:
            raise ValueError(f"pad earned return: missing/early {marker!r}")
    # Repaint and controller-ack may be interleaved by SDL. Neither can
    # occur before source reentry, and repaint must precede navigation.
    paint_pos = log.index(acknowledgements[1])
    post = (
        r"^UR_BALDOSA_MODERN_ROOT selected=1$",
        r"^UR_BALDOSA_MODERN_ROOT selected=2$",
        r"^UR_BALDOSA_MODERN_ROOT selected=3$",
        r"^UR_BALDOSA_MODERN_ROOT records_opened=1 "
        r"profile=selected validated=([1-9][0-9]*) unavailable=[0-9]+$",
        r"^UR_BALDOSA_MODERN_DESTINATION stage=records-1p\b"
        r"[^\r\n]*source=modern_product_view$",
        r"^UR_BALDOSA_MODERN_ROOT records_closed=1$",
    )
    last = -1
    first_selection = None
    for marker in post:
        matches = list(re.finditer(marker, tail, re.MULTILINE))
        if len(matches) != 1 or matches[0].start() <= last:
            raise ValueError(f"pad earned return: missing/reordered {marker!r}")
        last = matches[0].start()
        if first_selection is None:
            first_selection = tail_start + last
    if first_selection is None or paint_pos >= first_selection:
        raise ValueError("pad earned return: controller navigated before repaint")
    # The native Modern root must still accept this P1 after 900 guest
    # frames of idle time; source gameplay may advance underneath it.
    idle = "UR_BALDOSA_MODERN_PAD_POST idle_completed=1 frames=900 modern_visible=1"
    idle_matches = list(re.finditer(rf"(?m)^{re.escape(idle)}$", log))
    if (len(idle_matches) != 1 or not paint_pos < idle_matches[0].start() < first_selection):
        raise ValueError("pad earned return: idle Modern focus not witnessed before navigation")
    # Native Quit must be explicitly queued by the same SDL controller
    # after Records closes, never satisfied by the script's fallback quit.
    quit_markers = (
        "UR_BALDOSA_MODERN_PAD_POST quit_prompt_b=1",
        "UR_BALDOSA_MODERN_PAD_POST quit_confirm_a=1 prompt=1",
        "UR_BALDOSA_MODERN_ROOT quit_confirmed=1 native_sdl_quit_queued=1",
    )
    last_quit = tail_start + last
    for marker in quit_markers:
        matches = list(re.finditer(rf"(?m)^{re.escape(marker)}$", log))
        if len(matches) != 1 or matches[0].start() <= last_quit:
            raise ValueError(f"pad earned return: missing/reordered native Quit {marker!r}")
        last_quit = matches[0].start()
    if "UR_BALDOSA_MODERN_ROOT quit_event_rejected" in log:
        raise ValueError("pad earned return: SDL quit event was rejected")
    if "UR_BALDOSA_MODERN_ROOT stock_requested" in tail:
        raise ValueError("pad earned return: unexpected stock relaunch")
    # Product stderr contains actual mapped-human-word filter samples.
    # The guest may advance under Modern; its human button bits may not.
    isolation = list(re.finditer(
        r"(?m)^UR_BALDOSA_PRODUCT_INPUT_ISOLATION sample=(\d+) frame=(\d+) "
        r"incoming=([0-9a-f]{8}) guest=([0-9a-f]{8}) "
        r"queued=([0-9a-f]{4}) host_owns=1\r?$", log))
    window = [m for m in isolation if positions[-1] < m.start() < last_quit]
    counts = [int(m.group(1)) for m in window]
    if not counts or counts != sorted(set(counts)):
        raise ValueError("pad earned return: missing/duplicate/out-of-order host input samples")
    idle_counts = {int(m.group(1)) for m in window if m.start() < first_selection}
    if not {180, 360, 540, 720, 900}.issubset(idle_counts):
        raise ValueError("pad earned return: incomplete 900-sample native input isolation")
    for sample in window:
        incoming = int(sample.group(3), 16)
        guest = int(sample.group(4), 16)
        queued = int(sample.group(5), 16)
        if queued or guest != (incoming & 0xff000000):
            raise ValueError("pad earned return: host-owned human input leaked to guest")
    # SDL Modern handles its controller events before the mapped-human-word
    # guest seam. A zero button word here is expected, not absent controller
    # activity: the ordered Records/Quit events above prove navigation.
    # Demand later native filter calls to establish that no guest buttons or
    # queued stock edges leak while those events are processed.
    post_idle = [m for m in window if idle_matches[0].start() < m.start() < last_quit]
    if not {930, 960}.issubset({int(m.group(1)) for m in post_idle}):
        raise ValueError("pad earned return: missing post-idle native input isolation")
    # The fallback script also quits cleanly at frame 11000. A product
    # "quit queued" receipt alone cannot establish that its SDL_QUIT was
    # actually consumed. Require the native host's exit witness strictly
    # before the script's termination deadline; stdout/stderr are separate
    # streams, so do not infer their relative order from concatenation.
    exits = re.findall(
        r"(?m)^\[host \+[0-9]+(?:\.[0-9]+)?s\] exit: SDL_QUIT event after ([0-9]+) frames\r?$", log)
    if len(exits) != 1 or not (0 < int(exits[0]) < 11000):
        raise ValueError("pad earned return: native SDL Quit not witnessed before script fallback")


def reject_unexpected_stock_route(log: str, label: str) -> None:
    """A withdrawn/cancelled join must not request OR enter a stock route."""
    for marker in ("UR_BALDOSA_MODERN_ROOT stock_requested",
                   "UR_BALDOSA_MODERN_ROOT stock_entered"):
        if marker in log:
            raise ValueError(f"{label}: unexpected {marker}")


def route_milestones(log: str) -> list[str]:
    """Retain a bounded native route trace in CI errors without dumping the log."""
    return [
        line for line in log.splitlines()
        if line.startswith("UR_BALDOSA_MODERN_ROOT ") and
        (" join_" in line or " stock_" in line)
    ][-20:]


def retain_two_pad_ci_pair(new_pairs: set[Path], run: Path, out: Path) -> dict[str, str]:
    """Retain only the two bounded CI-earned match files for external byte QA.

    The run is generated from fresh synthetic Mike/Andrew CI profiles, never
    from a user's save directory. No ROM, SRAM, catalog or profile is copied.
    """
    sidecar = run.with_name(run.name + ".urmatch")
    if {p.name for p in new_pairs} != {run.name, sidecar.name}:
        raise ValueError("two-pad evidence: canonical pair names required")
    evidence = out / "controller_only_two_pad_race" / "earned_pair"
    evidence.mkdir(parents=True, exist_ok=False)
    digests: dict[str, str] = {}
    manifest: dict[str, dict[str, str | int]] = {}
    for source, retained in ((run, "source.urrun"),
                             (sidecar, "source.urrun.urmatch")):
        if source.is_symlink() or not source.is_file():
            raise ValueError("two-pad evidence: source must be a regular file")
        data = source.read_bytes()
        if not 0 < len(data) <= 1024 * 1024:
            raise ValueError("two-pad evidence: source size outside CI limit")
        digest = hashlib.sha256(data).hexdigest()
        destination = evidence / retained
        destination.write_bytes(data)
        if hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
            raise ValueError("two-pad evidence: retained byte mismatch")
        digests[source.name] = digest
        manifest[retained] = {
            "original_name": source.name,
            "sha256": digest,
            "size": len(data),
        }
    (evidence / "manifest.json").write_text(
        json.dumps({"scope": "CI synthetic two-controller source-earned match",
                    "files": manifest}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return digests


def run(exe: Path, rom: Path, out: Path, video: str, timeout: int) -> dict:
    exe, rom, out = exe.resolve(strict=True), rom.resolve(strict=True), out.resolve()
    # The product ignores pads while the window is unfocused (#2334); a hosted
    # window may never get focus, so these virtual-pad runs opt back in.
    os.environ["SNESRECOMP_UR_BACKGROUND_PAD_INPUT"] = "1"
    if out.exists():
        raise ValueError("output directory must not pre-exist")
    out.mkdir(parents=True)
    # The REAL Win32 P1/P2 creation, stock GO, source-earned paired result
    # and canonical .urrun/.urmatch archive must all survive a non-ACP root.
    # A successful Unicode 1P Records route alone does not cover 2P writes.
    user = out / "user_2p_漢字-🚲"
    user.mkdir()
    run_game(exe, rom, user, out / "create_p1", "4", QUIET, video, timeout)
    run_game(exe, rom, user, out / "create_p2", "5", QUIET, video, timeout)
    if not (user / "profiles-v1.txt").is_file():
        raise ValueError("the two-racer roster was not created")

    log = run_game(exe, rom, user, out / "keyboard_plus_pad", "15", POSITIVE_JOIN, video, timeout)
    try:
        verify_keyboard_plus_pad(log)
    except ValueError as exc:
        # The runner's work/log.txt survives locally but CI does not upload
        # it on failure. Surface only source-owned route markers so the next
        # native failure distinguishes timeout/rejection from late admission.
        raise ValueError(
            f"{exc}; native route milestones: {route_milestones(log)!r}"
        ) from exc

    # Two actual host seats and two distinct virtual-device A edges.
    log = run_game(exe, rom, user, out / "two_virtual_pads", "19",
                   POSITIVE_JOIN, video, timeout)
    try:
        verify_two_virtual_pads(log)
    except ValueError as exc:
        raise ValueError(
            f"{exc}; native route milestones: {route_milestones(log)!r}"
        ) from exc

    log = run_game(exe, rom, user, out / "p2_owner_leaves", "16", JOIN, video, timeout)
    try:
        verify_owner_disconnect(log)
    except ValueError as exc:
        # Preserve the native host's exact seat evidence beside the root's
        # join markers. stdout (host) and stderr (root) are separately captured
        # and concatenated, so log offsets cannot establish cross-stream
        # chronology; inspect both native event streams independently.
        evidence = [line for line in log.splitlines()
                    if "UR_CONTROLLER_SEAT " in line or
                    "UR_BALDOSA_MODERN_ROOT join_" in line]
        raise ValueError(
            f"{exc}; host/root seat evidence (log order, max 40): "
            f"{evidence[:40]!r}; inspect retained p2_owner_leaves/log.txt"
        ) from exc

    log = run_game(exe, rom, user, out / "join_cancelled", "17", JOIN, video, timeout)
    ordered(log, ("UR_BALDOSA_MODERN_ROOT join_pad_moved from=1 to=2",
                  "UR_BALDOSA_MODERN_ROOT join_closed=1",
                  "UR_BALDOSA_MODERN_ROOT join_pad_returned from=2 to=1"), "join cancelled")
    if len(lines(log, r"UR_CONTROLLER_SEAT move instance=\d+ from=1 to=0")) != 1:
        raise ValueError("join cancelled: the host did not move the pad back to seat 1 once")
    if log.count("UR_BALDOSA_MODERN_ROOT join_opened=1 players=2") != 2 or \
            log.rindex("UR_BALDOSA_MODERN_ROOT join_opened=1 players=2") < \
            log.index("UR_BALDOSA_MODERN_ROOT join_pad_returned"):
        raise ValueError("join cancelled: the returned pad did not drive the root")
    reject_unexpected_stock_route(log, "join cancelled")

    log = run_game(exe, rom, user, out / "lone_p2_pad", "18", JOIN, video, timeout)
    ordered(log, ("UR_BALDOSA_MODERN_ROOT lone_pad_promoted from=2 to=1",
                  "UR_BALDOSA_MODERN_ROOT join_opened=1 players=2"), "lone P2 pad")
    if len(lines(log, r"UR_CONTROLLER_SEAT move instance=\d+ from=1 to=0")) != 1:
        raise ValueError("lone P2 pad: the host did not move the pad to seat 1 once")
    reject_unexpected_stock_route(log, "lone P2 pad")

    # Unlike separate 15-19/24-28 receipts, this is a single continuous
    # SDL virtual-pad title -> five destinations -> original stock admission.
    log = run_game(exe, rom, user, out / "five_destination_pad", "29",
                   POSITIVE_JOIN, video, timeout)
    try:
        verify_five_destination_pad_journey(log)
    except ValueError as exc:
        raise ValueError(
            f"{exc}; native route milestones: {route_milestones(log)!r}; "
            "inspect retained five_destination_pad/log.txt"
        ) from exc

    # Mode 33 closes the keyboard-free 2P gap left by mode 19: the same
    # real SDL P1 enters title, painted Practice and painted Multiplayer;
    # a distinct SDL P2 then confirms and the ORIGINAL guest admits 0x3d.
    log = run_game(exe, rom, user, out / "controller_only_two_pad_root", "33",
                   POSITIVE_JOIN, video, timeout)
    try:
        verify_controller_only_two_pad_root(log)
    except ValueError as exc:
        raise ValueError(
            f"{exc}; native route milestones: {route_milestones(log)!r}; "
            "inspect retained controller_only_two_pad_root/log.txt"
        ) from exc

    # Mode 34 continues the very same keyboard-free two-pad journey into
    # original source GO, drives both players through actual SDL events and
    # requires a real source-scored paired result. No guest-input script.
    pair_archive = user / "multiplayer-runs"
    prior_pairs = set(pair_archive.iterdir()) if pair_archive.is_dir() else set()
    log = run_game(exe, rom, user, out / "controller_only_two_pad_race", "34",
                   TWO_PAD_RACE, video, max(timeout, 360))
    try:
        two_pad_source_result = verify_controller_only_two_pad_race(log)
    except ValueError as exc:
        source = [line for line in log.splitlines()
                  if line.startswith("UR_BALDOSA_MODERN_TWO_PAD_RACE ")
                  or line.startswith("UR_BALDOSA_NATIVE_RESULT ")
                  or line.startswith("UR_BALDOSA_NATIVE_MATCH ")]
        raise ValueError(
            f"{exc}; 2P source trace: {source[-25:]!r}; "
            "inspect retained controller_only_two_pad_race/log.txt"
        ) from exc
    after_pairs = set(pair_archive.iterdir()) if pair_archive.is_dir() else set()
    new_pairs = after_pairs - prior_pairs
    new_runs = [p for p in new_pairs if p.name.endswith(".urrun")]
    if (len(new_pairs) != 2 or len(new_runs) != 1 or prior_pairs - after_pairs
            or {p.name for p in new_pairs} !=
            {new_runs[0].name, new_runs[0].name + ".urmatch"}
            or any(p.is_symlink() or not p.is_file() or p.stat().st_size == 0
                   for p in new_pairs)):
        raise ValueError("two-pad race: one new canonical source-earned pair required")
    # Retain the exact synthetic CI pair so an independent reviewer can
    # recompute the hashes and inspect both raw canonical records.
    two_pad_pair_sha256 = retain_two_pad_ci_pair(
        new_pairs, new_runs[0], out
    )

    # Independent fourth real process on the SAME non-ACP P1/P2 user root:
    # actually navigate 1P -> 2P Records -> 1P, require the source-earned
    # historical match to render, and reject all archive mutation/republication.
    # No copy of the pair is installed: the existing on-disk native writer is
    # the only authority for the files the new process reads.
    pair_sha_before_cold = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in after_pairs
    }
    cold_pair_log = run_game(
        exe, rom, user, out / "two_pad_unicode_cold_records", "1",
        POSITIVE_JOIN, video, timeout
    )
    try:
        source_paired_records_reopened(cold_pair_log, selected_profile="mike")
        if len(re.findall(
            r"(?m)^UR_BALDOSA_MODERN_ROOT records_last_2p="
            r".+ source=historical_paired_archive\r?$", cold_pair_log
        )) != 1:
            raise ValueError(
                "cold 2P Records did not display exactly one historical source match"
            )
    except ValueError as exc:
        raise ValueError(
            f"{exc}; inspect retained two_pad_unicode_cold_records/log.txt"
        ) from exc
    if not pair_archive.is_dir() or set(pair_archive.iterdir()) != after_pairs:
        raise ValueError("cold 2P Records added, removed or renamed an earned pair")
    pair_sha_after_cold = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in pair_archive.iterdir()
    }
    if pair_sha_after_cold != pair_sha_before_cold:
        raise ValueError("cold 2P Records rewrote the source-earned pair")

    # Separate CI-only mode 30 uses the same SDL virtual-pad route and
    # probes original X backtrack followed by physical B reentry at MAIN D7.
    # Keep mode 29's previously qualified admission receipt independently.
    log = run_game(exe, rom, user, out / "five_destination_return", "30",
                   POSITIVE_JOIN, video, timeout)
    try:
        verify_five_destination_pad_return(log)
    except ValueError as exc:
        source = [line for line in log.splitlines()
                  if line.startswith("UR_BALDOSA_MODERN_PAD_RETURN ") or
                  "UR_BALDOSA_MODERN_ROOT reopened" in line]
        raise ValueError(
            f"{exc}; guest return source trace: {source[-25:]!r}; "
            "inspect retained five_destination_return/log.txt"
        ) from exc

    # Unlike the old stock GO script, this native guest receives every
    # original stock/race button edge from the same SDL virtual P1.
    archive = user / "runs" / "mike"
    existing = set(archive.glob("*.urrun")) if archive.is_dir() else set()
    log = run_game(exe, rom, user, out / "five_destination_earned_race", "31",
                   PAD_RACE, video, max(timeout, 300))
    try:
        verify_five_destination_pad_race(log)
    except ValueError as exc:
        raise ValueError(
            f"{exc}; inspect retained five_destination_earned_race/log.txt"
        ) from exc
    after = set(archive.glob("*.urrun")) if archive.is_dir() else set()
    new_runs = after - existing
    if (len(new_runs) != 1 or existing - after or
            any(path.is_symlink() or not path.is_file() or
                path.stat().st_size == 0 for path in new_runs)):
        raise ValueError("pad earned race: exactly one new canonical .urrun required")
    earned_sha256 = hashlib.sha256(next(iter(new_runs)).read_bytes()).hexdigest()

    # Run the stricter post-result journey in its own fresh canonical user
    # directory. Two source-earned races may produce identical archive names;
    # sharing the first user's directory could falsely report no new record.
    # Exercise a REAL Windows non-ACP user root on the full original guest
    # P1/P2 named-profile cold boots and source-earned return-to-Records.
    # This is isolated from the earlier two-pad acceptance journeys; no player
    # save or test-generated score is copied between the two roots.
    return_user = out / "user_earned_return_漢字-🚲"
    return_user.mkdir()
    run_game(exe, rom, return_user, out / "return_create_p1",
             "4", QUIET, video, timeout)
    run_game(exe, rom, return_user, out / "return_create_p2",
             "5", QUIET, video, timeout)
    return_archive = return_user / "runs" / "mike"
    return_existing = (set(return_archive.glob("*.urrun"))
                       if return_archive.is_dir() else set())
    # Only mode 32 needs the bounded actual mapped-input isolation witness.
    # Keep the diagnostic disabled for every other native acceptance mode.
    prior_isolation = os.environ.get("UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS")
    try:
        os.environ["UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS"] = "1"
        return_log = run_game(exe, rom, return_user,
                              out / "five_destination_earned_return", "32",
                              PAD_RACE_RETURN, video, max(timeout, 360))
    finally:
        if prior_isolation is None:
            os.environ.pop("UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS", None)
        else:
            os.environ["UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS"] = prior_isolation
    try:
        verify_five_destination_pad_post_result(return_log)
    except ValueError as exc:
        source = [line for line in return_log.splitlines()
                  if line.startswith("UR_BALDOSA_MODERN_PAD_POST ")
                  or line.startswith("UR_BALDOSA_MODERN_ROOT reopened")
                  or line.startswith("UR_BALDOSA_MODERN_ROOT records_")]
        raise ValueError(
            f"{exc}; source return trace: {source[-35:]!r}; "
            "inspect retained five_destination_earned_return/log.txt"
        ) from exc
    return_after = (set(return_archive.glob("*.urrun"))
                    if return_archive.is_dir() else set())
    return_new = return_after - return_existing
    if (len(return_new) != 1 or return_existing - return_after or
            any(p.is_symlink() or not p.is_file() or p.stat().st_size == 0
                for p in return_new)):
        raise ValueError("pad earned return: exactly one new canonical .urrun required")
    return_earned_sha256 = hashlib.sha256(
        next(iter(return_new)).read_bytes()).hexdigest()

    # Fresh OS process, same real Windows native PE, same non-ACP user root.
    # An earned Records panel in the scoring process alone cannot prove that
    # the archived result survives a cold boot and the full native menu path.
    cold_log = run_game(exe, rom, return_user,
                        out / "earned_return_cold_records", "29",
                        POSITIVE_JOIN, video, timeout)
    try:
        verify_five_destination_pad_journey(cold_log)
        visible = re.findall(
            r"(?m)^UR_BALDOSA_MODERN_ROOT records_opened=1 "
            r"profile=selected validated=([0-9]+) unavailable=([0-9]+)\r?$",
            cold_log)
        if visible != [("1", "0")]:
            raise ValueError(
                "cold earned Records: one source-earned record must reopen "
                f"as validated=1 unavailable=0, got {visible!r}")
    except ValueError as exc:
        raise ValueError(
            f"{exc}; inspect retained earned_return_cold_records/log.txt"
        ) from exc
    cold_runs = (set(return_archive.glob("*.urrun"))
                 if return_archive.is_dir() else set())
    if cold_runs != return_after or hashlib.sha256(
            next(iter(return_new)).read_bytes()).hexdigest() != return_earned_sha256:
        raise ValueError(
            "cold earned Records: the guest boot/navigation changed the "
            "immutable source-earned run archive")

    # Retain the *actual source-earned* run bytes from the live Windows PE,
    # not a synthetic replacement. The replay-stage verifier runs against
    # the original Unicode path; this evidence copy is only for independent
    # after-the-fact hash/format inspection and contains no ROM/player data.
    earned_evidence = (out / "earned_return_cold_records" /
                       "earned_run" / "source.urrun")
    earned_evidence.parent.mkdir(parents=True, exist_ok=False)
    earned_bytes = next(iter(return_new)).read_bytes()
    if hashlib.sha256(earned_bytes).hexdigest() != return_earned_sha256:
        raise ValueError("earned replay source changed before retention")
    earned_evidence.write_bytes(earned_bytes)
    if hashlib.sha256(earned_evidence.read_bytes()).hexdigest() != return_earned_sha256:
        raise ValueError("retained source-earned replay evidence not byte-identical")

    run_native_live_lease(exe, rom, out, video, timeout)

    # Independent disposable root; do not change the ordinary 2P evidence
    # subsequently consumed by the separate native Unicode Records reader.
    tournament_user = out / "tournament_user_漢字-🚲"
    tournament_user.mkdir()
    run_game(exe, rom, tournament_user, out / "tournament_create_p1",
             "4", QUIET, video, timeout)
    run_game(exe, rom, tournament_user, out / "tournament_create_p2",
             "5", QUIET, video, timeout)
    tournament_log = run_game(exe, rom, tournament_user, out / "tournament_play",
                              "39", TWO_PAD_RACE, video, max(timeout, 360))
    verify_tournament_freeze(tournament_log)
    verify_tournament_p2_modal_input(tournament_log)
    tournament_result = verify_controller_only_two_pad_race(tournament_log)
    verify_tournament_setup_retry(tournament_log)
    if "stage=local-tournament " not in tournament_log:
        raise ValueError("Tournament panel was never painted")
    if "receipt=rejected" in tournament_log or "receipt=pending" in tournament_log:
        raise ValueError("Tournament receipt did not settle cleanly")
    tournament_archive = tournament_user / "multiplayer-runs"
    pair = set(tournament_archive.iterdir())
    tournament_runs = [p for p in pair if p.name.endswith(".urrun")]
    if (len(pair) != 2 or len(tournament_runs) != 1
            or {p.name for p in pair} !=
            {tournament_runs[0].name, tournament_runs[0].name + ".urmatch"}
            or any(p.is_symlink() or not p.is_file() or p.stat().st_size == 0 for p in pair)):
        raise ValueError("Tournament must publish exactly one new ordinary pair")
    tournament_root = tournament_user / "local-tournaments"
    links = list(tournament_root.rglob("*.urfixture"))
    if len(links) != 1 or links[0].name != "fixture-0.urfixture":
        raise ValueError("Tournament must commit exactly one fixture-zero receipt")
    link = links[0].read_text(encoding="ascii").splitlines()
    if (len(link) != 4 or link[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
            or link[1] != "run " + tournament_runs[0].name.encode("ascii").hex()
            or not link[2].startswith("receipt ") or not link[3].startswith("checksum ")):
        raise ValueError("Tournament receipt does not identify the newly earned run")
    # Retain only test-owned receipt and paired Records, not ROM/SRAM.
    evidence = out / "tournament_play" / "earned_fixture"
    evidence.mkdir()
    for p in (*pair, links[0]):
        (evidence / p.name).write_bytes(p.read_bytes())

    def tournament_bytes():
        return {str(p.relative_to(tournament_user)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (*tournament_archive.iterdir(), *tournament_root.rglob("*.urfixture"))}

    before_tournament_cold = tournament_bytes()
    cold_tournament = run_game(exe, rom, tournament_user, out / "tournament_cold",
                               "40", POSITIVE_JOIN, video, timeout)
    verify_tournament_freeze(cold_tournament)
    winner = tournament_result["winner"]
    expected_standings = {0: "EVENT TIED ON 1 PTS", 1: "CHAMPION: MIKE",
                          2: "CHAMPION: ANDREW"}[winner]
    expected_history = {0: "TIE  2 RACERS", 1: "MIKE WON  2 RACERS",
                        2: "ANDREW WON  2 RACERS"}[winner]
    verify_cold_tournament_pages(cold_tournament, expected_standings, expected_history)
    reject_unexpected_stock_route(cold_tournament, "cold tournament")
    if ("event_created=1" in cold_tournament or "fixture_armed=" in cold_tournament
            or "receipt=committed" in cold_tournament
            or tournament_bytes() != before_tournament_cold):
        raise ValueError("Cold tournament mutated or republished credited evidence")
    (evidence / "manifest.json").write_text(json.dumps({
        "source_result": tournament_result,
        "standing": expected_standings, "history": expected_history,
        "sha256": before_tournament_cold, "release_gate_credit": 0,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Independently exercise hotplug on the completed, read-only incumbent.
    # Check definitions as well as the raw/typed run and immutable receipt.
    def hotplug_bytes():
        return (tournament_bytes(), {
            str(p.relative_to(tournament_user)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in tournament_root.rglob("*") if p.is_file()})
    before_hotplug = hotplug_bytes()
    hotplug_log = run_game(exe, rom, tournament_user, out / "tournament_p2_hotplug",
                          "40", POSITIVE_JOIN, video, timeout,
                          tournament_variant="p2-hotplug")
    verify_tournament_p2_hotplug(hotplug_log)
    if hotplug_bytes() != before_hotplug:
        raise ValueError("Tournament hotplug mutated incumbent evidence")

    # A third genuine native profile is added before the completed event is
    # replaced. The previous cold journey remains a separate unchanged control.
    from baldosa_native_existing_p1_ui_probe import require_third_creation
    third = run_game(exe, rom, tournament_user, out / "tournament_add_third",
                     "41", QUIET, video, timeout)
    require_third_creation(third)
    active = tournament_root / "active.urtournament"
    old_active = active.read_bytes()
    old_id = old_active.decode("ascii").splitlines()[1].removeprefix("instance ")
    if not re.fullmatch(r"[0-9a-f]{32}", old_id):
        raise ValueError("Invalid original active tournament identity")
    old_session = tournament_root / old_id / "session.urtournament"
    if old_session.read_bytes() != old_active:
        raise ValueError("Original active and immutable definition disagree")
    old_hashes = tournament_bytes()
    successor = run_game(exe, rom, tournament_user, out / "tournament_successor",
                         "40", POSITIVE_JOIN, video, timeout,
                         tournament_variant="successor")
    verify_tournament_freeze(successor)
    ordered(successor, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        "UR_BALDOSA_TOURNAMENT_COLD standings=" + expected_standings,
        "UR_BALDOSA_TOURNAMENT_COLD history=" + expected_history,
        "UR_BALDOSA_TOURNAMENT_SUCCESSOR setup=1 incumbent_complete=1",
        "UR_BALDOSA_NATIVE_TOURNAMENT event_created=1",
        "UR_BALDOSA_TOURNAMENT_SUCCESSOR fixtures=6 entrants=3 legs=2 credited=0",
    ), "native three-entrant successor")
    reject_unexpected_stock_route(successor, "successor setup")
    new_active = active.read_bytes()
    definition = new_active.decode("ascii").splitlines()
    new_id = definition[1].removeprefix("instance ")
    if (definition[0] != "UR-LOCAL-TOURNAMENT-SESSION/2" or
            not re.fullmatch(r"[0-9a-f]{32}", new_id) or new_id == old_id or
            definition[2] != "legs 2" or
            sorted(bytes.fromhex(row[8:]).decode("ascii") for row in definition
                   if row.startswith("entrant ")) != ["andrew", "martin", "mike"] or
            [row for row in definition if row.startswith("course ")] !=
            ["course course:01", "course course:04"] or
            (tournament_root / new_id / "session.urtournament").read_bytes() != new_active):
        raise ValueError("Native successor did not persist the selected three-racer two-leg schedule")
    if (old_session.read_bytes() != old_active or tournament_bytes() != old_hashes or
            list((tournament_root / new_id).rglob("*.urfixture"))):
        raise ValueError("Successor mutated previous history or credited an unplayed fixture")
    restored = run_game(exe, rom, tournament_user, out / "tournament_three_cold",
                        "40", POSITIVE_JOIN, video, timeout,
                        tournament_variant="restore-three")
    verify_cold_tournament_pages(restored, "LEAD SHARED 0 PTS 0/6", expected_history)
    reject_unexpected_stock_route(restored, "three-racer cold restore")
    if ("event_created=1" in restored or "fixture_armed=" in restored or
            "receipt=committed" in restored or active.read_bytes() != new_active or
            old_session.read_bytes() != old_active or tournament_bytes() != old_hashes):
        raise ValueError("Cold successor changed receipt or schedule authority")
    (evidence / "successor-manifest.json").write_text(json.dumps({
        "old_definition_sha256": hashlib.sha256(old_active).hexdigest(),
        "new_definition_sha256": hashlib.sha256(new_active).hexdigest(),
        "prior_receipts_and_records_sha256": old_hashes,
        "entrants": ["andrew", "martin", "mike"], "legs": 2,
        "fixtures": 6, "credited": 0, "prior_history": expected_history,
        "release_gate_credit": 0,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Score the first seated pair of the existing three-entrant event in a
    # separate native process. Compute the expected fixture independently
    # from the immutable entrant order, not the producer's selected cursor.
    entrants = [bytes.fromhex(row[8:]).decode("ascii") for row in definition
                if row.startswith("entrant ")]
    pair_order = [(1, 2), (0, 2), (0, 1)]
    fixture_index = next(i for i, (a, b) in enumerate(pair_order)
                         if {entrants[a], entrants[b]} == {"mike", "andrew"})
    course = ("course:01", "course:04")[fixture_index % 2]
    scored = run_game(exe, rom, tournament_user, out / "tournament_three_score",
                      "39", TWO_PAD_RACE, video, max(timeout, 360),
                      tournament_variant="score-three")
    score_result = verify_controller_only_two_pad_race(scored, course=course)
    verify_successor_finish_chronology(scored, score_result)
    ordered(scored, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        f"UR_BALDOSA_TOURNAMENT_SUCCESSOR playing={fixture_index} course={course} p1=mike p2=andrew",
        f"UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed={fixture_index}",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
        "UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed",
    ), "native three-entrant first scored fixture")
    if any(token in scored for token in ("event_created=1", "receipt=rejected", "receipt=pending")):
        raise ValueError("Scored successor was replaced or receipt did not settle")
    new_links = list((tournament_root / new_id).rglob("*.urfixture"))
    after_score = tournament_bytes()
    added = set(after_score) - set(old_hashes)
    new_pair = [p for p in tournament_archive.glob("*.urrun")
                if str(p.relative_to(tournament_user)) in added]
    if (len(new_links) != 1 or new_links[0].name != f"fixture-{fixture_index}.urfixture"
            or len(new_pair) != 1 or len(added) != 3
            or any(after_score.get(k) != v for k, v in old_hashes.items())
            or active.read_bytes() != new_active or old_session.read_bytes() != old_active
            or (tournament_root / new_id / "session.urtournament").read_bytes() != new_active):
        raise ValueError("Successor score changed old results or credited the wrong fixture")
    match_path = new_pair[0].with_name(new_pair[0].name + ".urmatch")
    if added != {str(p.relative_to(tournament_user)) for p in (new_pair[0], match_path, new_links[0])}:
        raise ValueError("Successor did not retain one complete new ordinary pair and receipt")
    score_link = new_links[0].read_text(encoding="ascii").splitlines()
    if (len(score_link) != 4 or score_link[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
            or score_link[1] != "run " + new_pair[0].name.encode("ascii").hex()
            or not score_link[2].startswith("receipt ") or not score_link[3].startswith("checksum ")):
        raise ValueError("Successor receipt did not identify its actual source-earned run")
    for p in (new_pair[0], match_path, new_links[0]):
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise ValueError("Missing successor result bytes")
        (evidence / ("successor-" + p.name)).write_bytes(p.read_bytes())
    score_standings = {0: "LEAD SHARED 1 PTS 1/6",
                       1: "LEADS: MIKE 3 PTS 1/6",
                       2: "LEADS: ANDREW 3 PTS 1/6"}[score_result["winner"]]
    score_cold = run_game(exe, rom, tournament_user, out / "tournament_three_score_cold",
                          "40", POSITIVE_JOIN, video, timeout,
                          tournament_variant="restore-three-scored")
    verify_cold_tournament_pages(score_cold, score_standings, expected_history)
    reject_unexpected_stock_route(score_cold, "scored successor cold restore")
    if (any(token in score_cold for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or tournament_bytes() != after_score or active.read_bytes() != new_active):
        raise ValueError("Cold scored successor mutated receipt authority")
    (evidence / "successor-score-manifest.json").write_text(json.dumps({
        "fixture_index": fixture_index, "course": course, "p1": "mike", "p2": "andrew",
        "source_result": score_result, "standings": score_standings, "history": expected_history,
        "sha256": after_score, "release_gate_credit": 0,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Isolate the actual one-of-six scored event so this replacement witness
    # cannot disturb the existing six-fixture progression. Both roots are
    # disposable CI data; only bounded hashes and route receipts are retained.
    end_user = out / "tournament_end_event_user_漢字-🚲"
    shutil.copytree(tournament_user, end_user)
    end_root = end_user / "local-tournaments"
    end_active = end_root / "active.urtournament"

    def end_snapshot():
        paths = [*end_root.rglob("*.urtournament"), *end_root.rglob("*.urfixture"),
                 *(end_user / "multiplayer-runs").glob("*")]
        if any(p.is_symlink() or not p.is_file() for p in paths):
            raise ValueError("End Event state is not ordinary test-owned files")
        return {p.relative_to(end_user).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in paths}

    end_before = end_snapshot()
    end_markers = (
        f"UR_BALDOSA_END_EVENT incumbent={new_id} fixtures=6 credited=1",
        "UR_BALDOSA_END_EVENT armed=1",
        "UR_BALDOSA_END_EVENT navigation_disarmed=1",
        "UR_BALDOSA_END_EVENT armed=2",
        "UR_BALDOSA_END_EVENT setup=1",
        "UR_BALDOSA_END_EVENT cancelled=1",
    )
    end_route_receipts = {}
    for variant in ("end-event-cancel", "end-event-replace", "end-event-cold"):
        log = run_game(exe, rom, end_user, out / ("tournament_" + variant),
                       "40", POSITIVE_JOIN, video, timeout, tournament_variant=variant)
        verify_tournament_freeze(log)
        reject_unexpected_stock_route(log, variant)
        if any(m in log for m in ("fixture_armed=", "receipt=committed",
                                  "receipt=rejected", "receipt=pending")):
            raise ValueError("End Event unexpectedly admitted or credited a race")
        end_route_receipts[variant] = [line for line in log.splitlines()
                                      if line.startswith("UR_BALDOSA_END_EVENT ")]
        history_marker = "UR_BALDOSA_END_EVENT history=" + expected_history
        if variant == "end-event-cancel":
            ordered(log, (*end_markers, history_marker), variant)
            if "event_created=1" in log or end_snapshot() != end_before:
                raise ValueError("End Event cancellation changed durable authority")
        elif variant == "end-event-replace":
            found = re.findall(r"(?m)^UR_BALDOSA_END_EVENT replacement=([0-9a-f]{32}) fixtures=1 credited=0$", log)
            if len(found) != 1 or found[0] in (old_id, new_id):
                raise ValueError("Replacement lacks unique new event identity")
            replacement_id = found[0]
            ordered(log, (*end_markers, "UR_BALDOSA_END_EVENT setup=2",
                          "UR_BALDOSA_NATIVE_TOURNAMENT event_created=1",
                          f"UR_BALDOSA_END_EVENT replacement={replacement_id} fixtures=1 credited=0",
                          history_marker), variant)
            replacement_active = end_active.read_bytes()
            replacement_session = end_root / replacement_id / "session.urtournament"
            replacement_lines = replacement_active.decode("ascii").splitlines()
            # Single-leg sessions deliberately use canonical v1 encoding,
            # with an implicit leg count; v2 requires at least two legs.
            if (replacement_lines[:3] != ["UR-LOCAL-TOURNAMENT-SESSION/1",
                                          "instance " + replacement_id, "entrants 2"] or
                    sum(row.startswith("entrant ") for row in replacement_lines) != 2 or
                    any(row.startswith("legs ") for row in replacement_lines) or
                    replacement_session.read_bytes() != replacement_active or
                    list(replacement_session.parent.rglob("*.urfixture"))):
                raise ValueError("Replacement did not persist a canonical unplayed single-leg event")
            end_after = end_snapshot()
            active_key = end_active.relative_to(end_user).as_posix()
            session_key = replacement_session.relative_to(end_user).as_posix()
            if (set(end_after) - set(end_before) != {session_key} or
                    set(end_before) - set(end_after) or
                    end_after[active_key] == end_before[active_key] or
                    any(end_after.get(k) != v for k, v in end_before.items() if k != active_key)):
                raise ValueError("Replacement changed abandoned/completed evidence")
        else:
            ordered(log, (f"UR_BALDOSA_END_EVENT incumbent={replacement_id} fixtures=1 credited=0",
                          history_marker), variant)
            if "event_created=1" in log or end_snapshot() != end_after:
                raise ValueError("Cold replacement changed persisted evidence")
    if tournament_bytes() != after_score or active.read_bytes() != new_active:
        raise ValueError("End Event probe changed the independent progression root")
    end_event_receipt = {"incumbent": new_id, "replacement": replacement_id,
                         "prior_history": expected_history, "before": end_before,
                         "after": end_after, "cancel_unchanged": True,
                         "cold_unchanged": True, "routes": end_route_receipts,
                         "release_gate_credit": 0}

    # A different opponent in the same persisted event, chosen by P2's
    # own join cursor. Independently identify its first-leg fixture.
    alternate_index = next(i for i, (a, b) in enumerate(pair_order)
                           if {entrants[a], entrants[b]} == {"mike", "martin"})
    alternate_course = ("course:01", "course:04")[alternate_index % 2]
    alternate = run_game(exe, rom, tournament_user, out / "tournament_three_alternate",
                         "39", TWO_PAD_RACE, video, max(timeout, 360),
                         tournament_variant="score-three-martin")
    alternate_result = verify_controller_only_two_pad_race(
        alternate, course=alternate_course, opponent="martin")
    verify_successor_finish_chronology(alternate, alternate_result)
    ordered(alternate, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        f"UR_BALDOSA_TOURNAMENT_SUCCESSOR playing={alternate_index} course={alternate_course} p1=mike p2=martin",
        f"UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed={alternate_index}",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
        "UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed",
    ), "native three-entrant alternate scored fixture")
    if any(token in alternate for token in ("event_created=1", "receipt=rejected", "receipt=pending")):
        raise ValueError("Alternate fixture replaced the event or did not settle")
    alternate_links = list((tournament_root / new_id).rglob("*.urfixture"))
    after_alternate = tournament_bytes()
    added = set(after_alternate) - set(after_score)
    alternate_runs = [p for p in tournament_archive.glob("*.urrun")
                      if str(p.relative_to(tournament_user)) in added]
    if ({p.name for p in alternate_links} !=
            {f"fixture-{fixture_index}.urfixture", f"fixture-{alternate_index}.urfixture"}
            or len(alternate_links) != 2 or len(alternate_runs) != 1 or len(added) != 3
            or any(after_alternate.get(k) != v for k, v in after_score.items())
            or active.read_bytes() != new_active or old_session.read_bytes() != old_active
            or (tournament_root / new_id / "session.urtournament").read_bytes() != new_active):
        raise ValueError("Alternate fixture changed previous results or schedule")
    alternate_run = alternate_runs[0]
    alternate_match = alternate_run.with_name(alternate_run.name + ".urmatch")
    alternate_link = next(p for p in alternate_links
                          if p.name == f"fixture-{alternate_index}.urfixture")
    if added != {str(p.relative_to(tournament_user))
                 for p in (alternate_run, alternate_match, alternate_link)}:
        raise ValueError("Alternate fixture did not publish exactly one ordinary pair and receipt")
    link_rows = alternate_link.read_text(encoding="ascii").splitlines()
    if (len(link_rows) != 4 or link_rows[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
            or link_rows[1] != "run " + alternate_run.name.encode("ascii").hex()
            or not link_rows[2].startswith("receipt ") or not link_rows[3].startswith("checksum ")):
        raise ValueError("Alternate receipt did not bind the newly earned run")
    for p in (alternate_run, alternate_match, alternate_link):
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise ValueError("Missing alternate result bytes")
        (evidence / ("alternate-" + p.name)).write_bytes(p.read_bytes())

    # Independent standings calculation: 3 points per win, 1 per draw;
    # equal points and wins share rank. No use of the native notice as oracle.
    points = dict.fromkeys(entrants, 0)
    wins = dict.fromkeys(entrants, 0)
    for opponent, result in (("andrew", score_result), ("martin", alternate_result)):
        if result["winner"] == 0:
            points["mike"] += 1
            points[opponent] += 1
        else:
            name = "mike" if result["winner"] == 1 else opponent
            points[name] += 3
            wins[name] += 1
    top = max((points[name], wins[name]) for name in entrants)
    leaders = [name for name in entrants if (points[name], wins[name]) == top]
    alternate_standings = (f"LEADS: {leaders[0].upper()}" if len(leaders) == 1
                           else "LEAD SHARED") + f" {top[0]} PTS 2/6"
    alternate_cold = run_game(exe, rom, tournament_user,
                              out / "tournament_three_alternate_cold",
                              "40", POSITIVE_JOIN, video, timeout,
                              tournament_variant="restore-three-twice")
    verify_cold_tournament_pages(alternate_cold, alternate_standings, expected_history)
    reject_unexpected_stock_route(alternate_cold, "alternate successor cold restore")
    if (any(token in alternate_cold for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or tournament_bytes() != after_alternate or active.read_bytes() != new_active
            or old_session.read_bytes() != old_active):
        raise ValueError("Cold alternate successor mutated receipt authority")
    (evidence / "successor-alternate-manifest.json").write_text(json.dumps({
        "fixture_index": alternate_index, "course": alternate_course,
        "p1": "mike", "p2": "martin", "source_result": alternate_result,
        "standings": alternate_standings, "history": expected_history,
        "sha256": after_alternate, "release_gate_credit": 0,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Reverse the actual seats via the supported next-process profile
    # selector, then the second pad chooses Mike in the ordinary join.
    # No manual selector/save edits or fabricated results.
    from baldosa_native_existing_p1_ui_probe import require_switch
    from baldosa_native_first_racer_probe import verify_boot_sram
    selector = tournament_user / "host-state-v1.txt"
    catalog = tournament_user / "profiles-v1.txt"
    before_selector, before_catalog = selector.read_bytes(), catalog.read_bytes()
    andrew_sram = (tournament_user / "saves" / "profile-andrew" / "save.srm").read_bytes()
    switch = run_game(exe, rom, tournament_user, out / "tournament_select_andrew",
                      "7", QUIET, video, timeout)
    require_switch(switch, "mike", "andrew")
    if (selector.read_bytes() == before_selector or catalog.read_bytes() != before_catalog
            or tournament_bytes() != after_alternate or active.read_bytes() != new_active):
        raise ValueError("P1 switch changed tournament or catalog authority")
    # The second leg repeats the circle order with swapped seats; the
    # course pool continues cycling across legs.
    reverse_index = fixture_index + len(pair_order)
    reverse_course = ("course:01", "course:04")[reverse_index % 2]
    reverse = run_game(exe, rom, tournament_user, out / "tournament_three_reversed",
                       "39", TWO_PAD_RACE, video, max(timeout, 360),
                       tournament_variant="score-three-reversed")
    # A rejected tournament receipt can still leave a genuine ordinary Records
    # pair. Retain that exact pair before any success-only assertions, so a
    # checksum collision with another fixture can be distinguished from a
    # participant, course, checkpoint or storage rejection.
    if "UR_BALDOSA_NATIVE_TOURNAMENT receipt=rejected" in reverse:
        rejected_snapshot = tournament_bytes()
        rejected_added = set(rejected_snapshot) - set(after_alternate)
        rejected_runs = [p for p in tournament_archive.glob("*.urrun")
                         if str(p.relative_to(tournament_user)) in rejected_added]
        if len(rejected_runs) == 1:
            rejected_run = rejected_runs[0]
            rejected_match = rejected_run.with_name(rejected_run.name + ".urmatch")
            rejected_pair = (rejected_run, rejected_match)
            if all(not p.is_symlink() and p.is_file()
                   and str(p.relative_to(tournament_user)) in rejected_added
                   for p in rejected_pair):
                for p in rejected_pair:
                    (evidence / ("rejected-reversed-" + p.name)).write_bytes(p.read_bytes())
                (evidence / "successor-rejected-reversed-manifest.json").write_text(
                    json.dumps({
                        "fixture_index": reverse_index,
                        "course": reverse_course,
                        "sha256": {k: rejected_snapshot[k] for k in sorted(rejected_added)},
                        "prior_bytes_unchanged": all(rejected_snapshot.get(k) == v
                                                     for k, v in after_alternate.items()),
                        "same_run_bytes_as_alternate": rejected_run.read_bytes() == alternate_run.read_bytes(),
                        "same_match_bytes_as_alternate": rejected_match.read_bytes() == alternate_match.read_bytes(),
                        "release_gate_credit": 0,
                    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    verify_boot_sram(reverse, andrew_sram, profile="andrew")
    reverse_result = verify_controller_only_two_pad_race(
        reverse, course=reverse_course, opponent="mike", p1_profile="andrew")
    verify_successor_finish_chronology(reverse, reverse_result)
    ordered(reverse, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        f"UR_BALDOSA_TOURNAMENT_SUCCESSOR playing={reverse_index} course={reverse_course} p1=andrew p2=mike",
        f"UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed={reverse_index}",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
        "UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed",
    ), "native successor reversed seats")
    if any(token in reverse for token in ("event_created=1", "receipt=rejected", "receipt=pending")):
        raise ValueError("Reversed fixture replaced the event or did not settle")
    reverse_links = list((tournament_root / new_id).rglob("*.urfixture"))
    after_reverse = tournament_bytes()
    added = set(after_reverse) - set(after_alternate)
    reverse_runs = [p for p in tournament_archive.glob("*.urrun")
                    if str(p.relative_to(tournament_user)) in added]
    if ({p.name for p in reverse_links} !=
            {f"fixture-{i}.urfixture" for i in (fixture_index, alternate_index, reverse_index)}
            or len(reverse_links) != 3 or len(reverse_runs) != 1 or len(added) != 3
            or any(after_reverse.get(k) != v for k, v in after_alternate.items())
            or active.read_bytes() != new_active or old_session.read_bytes() != old_active
            or (tournament_root / new_id / "session.urtournament").read_bytes() != new_active):
        raise ValueError("Reversed fixture changed previous results or schedule")
    reverse_run = reverse_runs[0]
    reverse_match = reverse_run.with_name(reverse_run.name + ".urmatch")
    reverse_link = next(p for p in reverse_links if p.name == f"fixture-{reverse_index}.urfixture")
    if added != {str(p.relative_to(tournament_user))
                 for p in (reverse_run, reverse_match, reverse_link)}:
        raise ValueError("Reversed fixture did not publish exactly one pair and receipt")
    link_rows = reverse_link.read_text(encoding="ascii").splitlines()
    if (len(link_rows) != 4 or link_rows[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
            or link_rows[1] != "run " + reverse_run.name.encode("ascii").hex()
            or not link_rows[2].startswith("receipt ") or not link_rows[3].startswith("checksum ")):
        raise ValueError("Reversed receipt did not bind the new run")
    for p in (reverse_run, reverse_match, reverse_link):
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise ValueError("Missing reversed result bytes")
        (evidence / ("reversed-" + p.name)).write_bytes(p.read_bytes())

    # Accumulate independently by actual seat identity, not fixture position.
    if reverse_result["winner"] == 0:
        points["andrew"] += 1
        points["mike"] += 1
    else:
        name = ("andrew", "mike")[reverse_result["winner"] - 1]
        points[name] += 3
        wins[name] += 1
    top = max((points[name], wins[name]) for name in entrants)
    leaders = [name for name in entrants if (points[name], wins[name]) == top]
    reverse_standings = (f"LEADS: {leaders[0].upper()}" if len(leaders) == 1
                         else "LEAD SHARED") + f" {top[0]} PTS 3/6"
    reverse_cold = run_game(exe, rom, tournament_user, out / "tournament_three_reversed_cold",
                            "40", POSITIVE_JOIN, video, timeout,
                            tournament_variant="restore-three-thrice")
    verify_cold_tournament_pages(reverse_cold, reverse_standings, expected_history)
    reject_unexpected_stock_route(reverse_cold, "reversed successor cold restore")
    if (any(token in reverse_cold for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or tournament_bytes() != after_reverse or active.read_bytes() != new_active
            or old_session.read_bytes() != old_active or catalog.read_bytes() != before_catalog):
        raise ValueError("Cold reversed successor mutated authority")
    (evidence / "successor-reversed-manifest.json").write_text(json.dumps({
        "fixture_index": reverse_index, "course": reverse_course,
        "p1": "andrew", "p2": "mike", "source_result": reverse_result,
        "standings": reverse_standings, "history": expected_history,
        "sha256": after_reverse, "release_gate_credit": 0,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Fourth distinct fixture: cold Andrew, ordinary P2 join selects Martin.
    # Select its first unplayed meeting from the immutable schedule, not the
    # reported native cursor. Retain all previously credited evidence.
    fourth_index = next(i for i, (a, b) in enumerate(pair_order)
                        if {entrants[a], entrants[b]} == {"andrew", "martin"})
    fourth_course = ("course:01", "course:04")[fourth_index % 2]
    andrew_before = (tournament_user / "saves" / "profile-andrew" / "save.srm").read_bytes()
    fourth = run_game(exe, rom, tournament_user, out / "tournament_three_fourth",
                      "39", TWO_PAD_RACE, video, max(timeout, 360),
                      tournament_variant="score-three-andrew-martin")
    verify_boot_sram(fourth, andrew_before, profile="andrew")
    fourth_result = verify_controller_only_two_pad_race(
        fourth, course=fourth_course, opponent="martin", p1_profile="andrew")
    verify_successor_finish_chronology(fourth, fourth_result)
    ordered(fourth, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        f"UR_BALDOSA_TOURNAMENT_SUCCESSOR playing={fourth_index} course={fourth_course} p1=andrew p2=martin",
        f"UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed={fourth_index}",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
        "UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed",
    ), "native successor fourth fixture")
    if any(token in fourth for token in ("event_created=1", "receipt=rejected", "receipt=pending")):
        raise ValueError("Fourth fixture replaced the event or did not settle")
    fourth_links = list((tournament_root / new_id).rglob("*.urfixture"))
    after_fourth = tournament_bytes()
    added = set(after_fourth) - set(after_reverse)
    fourth_runs = [p for p in tournament_archive.glob("*.urrun")
                   if str(p.relative_to(tournament_user)) in added]
    if ({p.name for p in fourth_links} !=
            {f"fixture-{i}.urfixture" for i in
             (fixture_index, alternate_index, reverse_index, fourth_index)}
            or len(fourth_links) != 4 or len(fourth_runs) != 1 or len(added) != 3
            or any(after_fourth.get(k) != v for k, v in after_reverse.items())
            or active.read_bytes() != new_active or old_session.read_bytes() != old_active
            or (tournament_root / new_id / "session.urtournament").read_bytes() != new_active
            or catalog.read_bytes() != before_catalog):
        raise ValueError("Fourth fixture changed previous results or schedule")
    fourth_run = fourth_runs[0]
    fourth_match = fourth_run.with_name(fourth_run.name + ".urmatch")
    fourth_link = next(p for p in fourth_links if p.name == f"fixture-{fourth_index}.urfixture")
    if added != {str(p.relative_to(tournament_user))
                 for p in (fourth_run, fourth_match, fourth_link)}:
        raise ValueError("Fourth fixture did not publish exactly one pair and receipt")
    link_rows = fourth_link.read_text(encoding="ascii").splitlines()
    if (len(link_rows) != 4 or link_rows[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
            or link_rows[1] != "run " + fourth_run.name.encode("ascii").hex()
            or not link_rows[2].startswith("receipt ") or not link_rows[3].startswith("checksum ")):
        raise ValueError("Fourth receipt did not bind the new run")
    for p in (fourth_run, fourth_match, fourth_link):
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise ValueError("Missing fourth result bytes")
        (evidence / ("fourth-" + p.name)).write_bytes(p.read_bytes())
    if fourth_result["winner"] == 0:
        points["andrew"] += 1
        points["martin"] += 1
    else:
        name = ("andrew", "martin")[fourth_result["winner"] - 1]
        points[name] += 3
        wins[name] += 1
    top = max((points[name], wins[name]) for name in entrants)
    leaders = [name for name in entrants if (points[name], wins[name]) == top]
    fourth_standings = (f"LEADS: {leaders[0].upper()}" if len(leaders) == 1
                        else "LEAD SHARED") + f" {top[0]} PTS 4/6"
    fourth_cold = run_game(exe, rom, tournament_user, out / "tournament_three_fourth_cold",
                           "40", POSITIVE_JOIN, video, timeout,
                           tournament_variant="restore-three-four")
    verify_cold_tournament_pages(fourth_cold, fourth_standings, expected_history)
    reject_unexpected_stock_route(fourth_cold, "fourth successor cold restore")
    if (any(token in fourth_cold for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or tournament_bytes() != after_fourth or active.read_bytes() != new_active
            or old_session.read_bytes() != old_active or catalog.read_bytes() != before_catalog):
        raise ValueError("Cold fourth successor mutated authority")
    (evidence / "successor-fourth-manifest.json").write_text(json.dumps({
        "fixture_index": fourth_index, "course": fourth_course,
        "p1": "andrew", "p2": "martin", "source_result": fourth_result,
        "standings": fourth_standings, "history": expected_history,
        "sha256": after_fourth, "release_gate_credit": 0,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Reverse the Mike/Martin fixture after activating Martin normally.
    selector_before_martin = selector.read_bytes()
    andrew_before_switch = (tournament_user / "saves" / "profile-andrew" / "save.srm").read_bytes()
    switch_martin = run_game(exe, rom, tournament_user, out / "tournament_select_martin",
                             "42", QUIET, video, timeout)
    verify_boot_sram(switch_martin, andrew_before_switch, profile="andrew")
    require_switch(switch_martin, "andrew", "martin", opened="mike")
    if (selector.read_bytes() == selector_before_martin or catalog.read_bytes() != before_catalog
            or tournament_bytes() != after_fourth or active.read_bytes() != new_active
            or old_session.read_bytes() != old_active):
        raise ValueError("Martin P1 switch changed tournament or catalog authority")
    fifth_index = alternate_index + len(pair_order)
    fifth_course = ("course:01", "course:04")[fifth_index % 2]
    martin_before = (tournament_user / "saves" / "profile-martin" / "save.srm").read_bytes()
    fifth = run_game(exe, rom, tournament_user, out / "tournament_three_fifth",
                      "39", TWO_PAD_RACE, video, max(timeout, 360),
                      tournament_variant="score-three-martin-mike")
    verify_boot_sram(fifth, martin_before, profile="martin")
    fifth_result = verify_controller_only_two_pad_race(
        fifth, course=fifth_course, opponent="mike", p1_profile="martin")
    verify_successor_finish_chronology(fifth, fifth_result)
    ordered(fifth, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        f"UR_BALDOSA_TOURNAMENT_SUCCESSOR playing={fifth_index} course={fifth_course} p1=martin p2=mike",
        f"UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed={fifth_index}",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
        "UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed",
    ), "native successor fifth fixture")
    if any(token in fifth for token in ("event_created=1", "receipt=rejected", "receipt=pending")):
        raise ValueError("Fifth fixture replaced the event or did not settle")
    fifth_links = list((tournament_root / new_id).rglob("*.urfixture"))
    after_fifth = tournament_bytes()
    added = set(after_fifth) - set(after_fourth)
    fifth_runs = [p for p in tournament_archive.glob("*.urrun")
                   if str(p.relative_to(tournament_user)) in added]
    if ({p.name for p in fifth_links} !=
            {f"fixture-{i}.urfixture" for i in
             (fixture_index, alternate_index, reverse_index, fourth_index, fifth_index)}
            or len(fifth_links) != 5 or len(fifth_runs) != 1 or len(added) != 3
            or any(after_fifth.get(k) != v for k, v in after_fourth.items())
            or active.read_bytes() != new_active or old_session.read_bytes() != old_active
            or (tournament_root / new_id / "session.urtournament").read_bytes() != new_active
            or catalog.read_bytes() != before_catalog):
        raise ValueError("Fifth fixture changed previous results or schedule")
    fifth_run = fifth_runs[0]
    fifth_match = fifth_run.with_name(fifth_run.name + ".urmatch")
    fifth_link = next(p for p in fifth_links if p.name == f"fixture-{fifth_index}.urfixture")
    if added != {str(p.relative_to(tournament_user))
                 for p in (fifth_run, fifth_match, fifth_link)}:
        raise ValueError("Fifth fixture did not publish exactly one pair and receipt")
    link_rows = fifth_link.read_text(encoding="ascii").splitlines()
    if (len(link_rows) != 4 or link_rows[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
            or link_rows[1] != "run " + fifth_run.name.encode("ascii").hex()
            or not link_rows[2].startswith("receipt ") or not link_rows[3].startswith("checksum ")):
        raise ValueError("Fifth receipt did not bind the new run")
    for p in (fifth_run, fifth_match, fifth_link):
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise ValueError("Missing fifth result bytes")
        (evidence / ("fifth-" + p.name)).write_bytes(p.read_bytes())
    if fifth_result["winner"] == 0:
        points["martin"] += 1
        points["mike"] += 1
    else:
        name = ("martin", "mike")[fifth_result["winner"] - 1]
        points[name] += 3
        wins[name] += 1
    top = max((points[name], wins[name]) for name in entrants)
    leaders = [name for name in entrants if (points[name], wins[name]) == top]
    fifth_standings = (f"LEADS: {leaders[0].upper()}" if len(leaders) == 1
                        else "LEAD SHARED") + f" {top[0]} PTS 5/6"
    fifth_cold = run_game(exe, rom, tournament_user, out / "tournament_three_fifth_cold",
                           "40", POSITIVE_JOIN, video, timeout,
                           tournament_variant="restore-three-five")
    verify_cold_tournament_pages(fifth_cold, fifth_standings, expected_history)
    reject_unexpected_stock_route(fifth_cold, "fifth successor cold restore")
    if (any(token in fifth_cold for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or tournament_bytes() != after_fifth or active.read_bytes() != new_active
            or old_session.read_bytes() != old_active or catalog.read_bytes() != before_catalog):
        raise ValueError("Cold fifth successor mutated authority")
    (evidence / "successor-fifth-manifest.json").write_text(json.dumps({
        "fixture_index": fifth_index, "course": fifth_course,
        "p1": "martin", "p2": "mike", "source_result": fifth_result,
        "standings": fifth_standings, "history": expected_history,
        "sha256": after_fifth, "release_gate_credit": 0,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    sixth_index = fourth_index + len(pair_order)
    sixth_course = ("course:01", "course:04")[sixth_index % 2]
    martin_before = (tournament_user / "saves" / "profile-martin" / "save.srm").read_bytes()
    sixth = run_game(exe, rom, tournament_user, out / "tournament_three_sixth",
                      "39", TWO_PAD_RACE, video, max(timeout, 360),
                      tournament_variant="score-three-martin-andrew")
    verify_boot_sram(sixth, martin_before, profile="martin")
    sixth_result = verify_controller_only_two_pad_race(
        sixth, course=sixth_course, opponent="andrew", p1_profile="martin")
    verify_successor_finish_chronology(sixth, sixth_result)
    ordered(sixth, (
        "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
        f"UR_BALDOSA_TOURNAMENT_SUCCESSOR playing={sixth_index} course={sixth_course} p1=martin p2=andrew",
        f"UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed={sixth_index}",
        "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
        "UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed",
    ), "native successor sixth fixture")
    if any(token in sixth for token in ("event_created=1", "receipt=rejected", "receipt=pending")):
        raise ValueError("Sixth fixture replaced the event or did not settle")
    sixth_links = list((tournament_root / new_id).rglob("*.urfixture"))
    after_sixth = tournament_bytes()
    added = set(after_sixth) - set(after_fifth)
    sixth_runs = [p for p in tournament_archive.glob("*.urrun")
                   if str(p.relative_to(tournament_user)) in added]
    if ({p.name for p in sixth_links} !=
            {f"fixture-{i}.urfixture" for i in
             (fixture_index, alternate_index, reverse_index, fourth_index, fifth_index, sixth_index)}
            or len(sixth_links) != 6 or len(sixth_runs) != 1 or len(added) != 3
            or any(after_sixth.get(k) != v for k, v in after_fifth.items())
            or active.read_bytes() != new_active or old_session.read_bytes() != old_active
            or (tournament_root / new_id / "session.urtournament").read_bytes() != new_active
            or catalog.read_bytes() != before_catalog):
        raise ValueError("Sixth fixture changed previous results or schedule")
    sixth_run = sixth_runs[0]
    sixth_match = sixth_run.with_name(sixth_run.name + ".urmatch")
    sixth_link = next(p for p in sixth_links if p.name == f"fixture-{sixth_index}.urfixture")
    if added != {str(p.relative_to(tournament_user))
                 for p in (sixth_run, sixth_match, sixth_link)}:
        raise ValueError("Sixth fixture did not publish exactly one pair and receipt")
    link_rows = sixth_link.read_text(encoding="ascii").splitlines()
    if (len(link_rows) != 4 or link_rows[0] != "UR-LOCAL-TOURNAMENT-RESULT-LINK/1"
            or link_rows[1] != "run " + sixth_run.name.encode("ascii").hex()
            or not link_rows[2].startswith("receipt ") or not link_rows[3].startswith("checksum ")):
        raise ValueError("Sixth receipt did not bind the new run")
    for p in (sixth_run, sixth_match, sixth_link):
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise ValueError("Missing sixth result bytes")
        (evidence / ("sixth-" + p.name)).write_bytes(p.read_bytes())
    sixth_cold = run_game(exe, rom, tournament_user, out / "tournament_three_sixth_cold",
                           "40", POSITIVE_JOIN, video, timeout,
                           tournament_variant="restore-three-complete")
    verify_tournament_freeze(sixth_cold)
    sixth_standings, final_history, final_rows = verify_completed_tournament(
        sixth_cold, [
            ("mike", "andrew", score_result), ("mike", "martin", alternate_result),
            ("andrew", "mike", reverse_result), ("andrew", "martin", fourth_result),
            ("martin", "mike", fifth_result), ("martin", "andrew", sixth_result),
        ], expected_history)
    reject_unexpected_stock_route(sixth_cold, "sixth successor cold restore")
    if (any(token in sixth_cold for token in ("event_created=1", "fixture_armed=", "receipt=committed"))
            or tournament_bytes() != after_sixth or active.read_bytes() != new_active
            or old_session.read_bytes() != old_active or catalog.read_bytes() != before_catalog):
        raise ValueError("Cold sixth successor mutated authority")
    (evidence / "successor-sixth-manifest.json").write_text(json.dumps({
        "fixture_index": sixth_index, "course": sixth_course,
        "p1": "martin", "p2": "andrew", "source_result": sixth_result,
        "standings": sixth_standings, "history": final_history, "rows": final_rows,
        "sha256": after_sixth, "release_gate_credit": 0,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    receipt = {
        "tournament_end_event": end_event_receipt,
        "tournament_native_three_entrant_sixth_score": sixth_result,
        "tournament_native_three_entrant_completed_standings": final_rows,
        "tournament_native_three_entrant_fifth_score": fifth_result,
        "tournament_native_three_entrant_fourth_score": fourth_result,
        "tournament_native_three_entrant_reversed_score": reverse_result,
        "tournament_native_three_entrant_alternate_score": alternate_result,
        "tournament_native_three_entrant_first_score": score_result,
        "tournament_native_three_entrant_successor": "six unplayed fixtures cold-restored; prior history unchanged",
        "tournament_native_earned_fixture_cold_history": tournament_result,
        "five_destination_earned_race": "one_sdl_p1_real_original_go_source_settled_1p_record",
        "five_destination_earned_return": "one_sdl_p1_source_earned_1p_post_result_root_records",
        "earned_return_run_sha256": return_earned_sha256,
        "source_earned_unicode_replay_archive_retained_sha256": return_earned_sha256,
        "earned_return_unicode_root": "real_win32_non_acp_named_p1_p2_cold_boot_source_earned_records",
        "earned_return_cold_records": "fresh_native_process_unicode_root_validated_one_unchanged_urrun",
        "earned_run_sha256": earned_sha256,
        "five_destination_return": "one_sdl_p1_stock_x_back_then_main_b_reopens_painted_root",
        "controller_only_two_pad_root": "two_sdl_pads_title_practice_multiplayer_original_2p_admission",
        "controller_only_two_pad_race": "two_sdl_pads_original_2p_go_and_source_earned_pair",
        "controller_only_two_pad_race_result": two_pad_source_result,
        "controller_only_two_pad_race_pair_sha256": two_pad_pair_sha256,
        "primary_unicode_root": "real_win32_non_acp_p1_p2_stock_go_earned_pair",
        "primary_unicode_2p_cold_records": "fresh_win32_process_historical_pair_readonly_sha_unchanged",
        "lone_p2_pad": "remaining_p2_pad_promoted_to_p1_and_drives_root",
        "five_destination_pad": "one_sdl_p1_title_practice_multiplayer_records_options_play_stock_1p",
        "keyboard_plus_pad": "pad_moved_to_p2_and_stock_2p_entered",
        "two_virtual_pads": "distinct_host_seats_and_guest_2p_entry",
        "join_cancelled": "moved_pad_returned_to_p1_and_drives_root",
        "p2_owner_leaves": "p2_confirmation_withdrawn_no_2p",
        "exe_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
        "rom_sha256": hashlib.sha256(rom.read_bytes()).hexdigest(),
        "video_driver": video,
        "source_commit": os.environ.get("GITHUB_SHA"),
        "scope": "Modern 2P join and one continuous five-destination title-to-stock "
                 "journey, actual two-pad source-scored match and stock-to-Modern return with SDL virtual "
                 "gamepads; mode 31 additionally earns a source-settled 1P "
                 "record; mode 32 attempts the same-controller post-result "
                 "root/earned-Records return. Physical controllers, genuine "
                 "Repeat, physical 2P, and release acceptance remain outstanding",
    }
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--video", default="windows")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    print(json.dumps(run(args.exe, args.rom, args.out, args.video, args.timeout), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
