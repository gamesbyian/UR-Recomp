#!/usr/bin/env python3
"""Single isolated native AOT earned Switcher replay diagnostic; Linux host only."""
import argparse
import json
import os
from pathlib import Path
from baldosa_native_first_racer_real_run_probe import (
    P1, run, run_game, records_tree, require_regular_file, sha256,
)

def switcher_replay_experiment(exe: Path, rom: Path, fixture: Path,
                               output: Path, *, video: str, timeout: int,
                               receipt: dict) -> None:
    # Isolated diagnostic, in addition to the ordinary CI export journey.
    # Earn the entire route rather than import or edit profile bytes.
    old_trace = os.environ.get("UR_BALDOSA_EARNED_TOUR_TRACE")
    os.environ["UR_BALDOSA_EARNED_TOUR_TRACE"] = "1"
    try:
        run(exe, rom, fixture, output, video=video, timeout=timeout,
            earned_tour=True, fourth_event=True)
    finally:
        if old_trace is None:
            os.environ.pop("UR_BALDOSA_EARNED_TOUR_TRACE", None)
        else:
            os.environ["UR_BALDOSA_EARNED_TOUR_TRACE"] = old_trace
    user = output / "Brand New Player With Spaces"
    archive = user / "runs" / P1
    paths = sorted(archive.glob("*.urrun"))
    if len(paths) != 2:
        raise ValueError("Expected two genuinely earned race archives")
    source = paths[-1]
    record = require_regular_file(source, "Switcher record").decode("ascii")
    trace = require_regular_file(Path(str(source) + ".urghost"),
                                 "Switcher ghost").decode("ascii")
    fields = dict(line.split(" ", 1) for line in record.splitlines()
                  if " " in line)
    if fields.get("course") != "course:04" or fields.get("mode") != "race-1p":
        raise ValueError("Displayed recent archive is not the earned Switcher race")
    frame_count = int(fields["frame_count"])
    ticks = int(fields["elapsed_ticks60"])
    def checksum(lines, value):
        for byte in ("\n".join(lines) + "\n").encode("ascii"):
            value = ((value ^ byte) * 1099511628211) & 0xffffffffffffffff
        return f"checksum {value:016x}"
    # Use the production wire format, independently check both checksums.
    record_lines = record.splitlines()
    ghost_lines = trace.splitlines()
    if (record_lines[-1] != checksum(record_lines[:-1], 14695981039346656037)
            or ghost_lines[0] != "URRUN_GHOST_TRACE 1"
            or ghost_lines[1] != "run_checksum " + fields["checksum"]
            or ghost_lines[-2] != "END"
            or ghost_lines[-1] != checksum(ghost_lines[:-1], 1469598103934665603)):
        raise ValueError("Source record or sidecar failed integrity checks")
    rows = [line.split() for line in ghost_lines[2:-2]]
    if not rows or any(len(row) != 16 or row[0] != "sample" for row in rows):
        raise ValueError("Missing source world trajectory")
    samples = [tuple(map(int, row[1:])) for row in rows]
    frames = [row[0] for row in samples]
    if (frames != list(range(len(frames))) or frames[-1] >= frame_count
            or len({row[1:3] for row in samples}) < 10 or ticks <= 0):
        raise ValueError("Source ghost lacks a real contiguous moving active window")
    receipt.update(source_record_checksum=fields["checksum"],
                   source_ghost_checksum=ghost_lines[-1].split()[1],
                   source_ghost_first_sample=samples[0],
                   source_ghost_last_sample=samples[-1],
                   source_ghost_distinct_positions=len({row[1:3] for row in samples}),
                   source_record_sha256=sha256(source),
                   source_ghost_sha256=sha256(Path(str(source) + ".urghost")),
                   frame_count=frame_count, active_samples=len(frames),
                   finish_ticks60=ticks, inactive_tail=frame_count-len(frames),
                   switcher_snapshots=json.loads(
                       (output / "switcher-snapshots.json").read_text(encoding="utf-8")))
    profile = user / "saves" / f"profile-{P1}"
    authority = [user / "host-state-v1.txt", user / "profiles-v1.txt",
                 profile / "save.srm", profile / "host-profile.txt"]
    before = {str(p.relative_to(user)): sha256(p) for p in authority}
    archives_before = records_tree(user, P1)
    receipt.update(authority_before=before, archive_before=archives_before)
    work = output / "private_switcher_replay"
    try:
        replay = run_game(exe, rom, user, work, "38",
                          "turbo on\nwait 12000\nquit\n",
                          video, max(timeout, 240))
    finally:
        log_path = work / "log.txt"
        if log_path.is_file():
            receipt["replay_markers"] = [
                line for line in log_path.read_text(encoding="utf-8").splitlines()
                if any(marker in line for marker in (
                    "UR_BALDOSA_PRIVATE_REPLAY", "practice_sram_restored=",
                    "UR_BALDOSA_NATIVE_RUN CAPTURED=", "UR_BALDOSA_NATIVE_RESULT observed=",
                    "UR_BALDOSA_NATIVE_GHOST saved=", "records_opened=1",
                    "replay_refused="))][:100]
        receipt.update(authority_after={
            str(p.relative_to(user)): sha256(p) for p in authority},
            archive_after=records_tree(user, P1))
    required = ("UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=2 unavailable=0",
                "UR_BALDOSA_PRIVATE_REPLAY armed=1 course=4",
                "UR_BALDOSA_PRIVATE_REPLAY admitted=1",
                "UR_BALDOSA_PRIVATE_REPLAY settled=1 exact_record_bytes=1",
                "practice_sram_restored=1",
                "UR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1")
    if any(replay.count(marker) != 1 for marker in required):
        raise ValueError("Private Switcher replay did not settle exact record bytes")
    if any(marker in replay for marker in (
            "UR_BALDOSA_NATIVE_RUN CAPTURED=1",
            "UR_BALDOSA_NATIVE_RESULT observed=1",
            "UR_BALDOSA_NATIVE_GHOST saved=1")):
        raise ValueError("Private replay published new career evidence")
    if (receipt["authority_after"] != before
            or receipt["archive_after"] != archives_before):
        raise ValueError("Private Switcher replay mutated career storage")
    receipt["private_replay_exact_record_and_career_isolation"] = True
    # Compare actual private observer output, not a second read of the source.
    start = "UR_FIDELITY_REPLAY_TRACE_BEGIN\n"
    end = "UR_FIDELITY_REPLAY_TRACE_END\n"
    if replay.count(start) != 1 or replay.count(end) != 1:
        raise ValueError("Missing or duplicated independent replay trajectory")
    observed = replay.split(start, 1)[1].split(end, 1)[0]
    observed_lines = observed.splitlines()
    if (len(observed_lines) < 5 or observed_lines[:2] != ghost_lines[:2]
            or observed_lines[-2] != "END"
            or observed_lines[-1] != checksum(observed_lines[:-1], 1469598103934665603)):
        raise ValueError("Actual replay trajectory failed source binding or checksum")
    actual_rows = [line.split() for line in observed_lines[2:-2]]
    if not actual_rows or any(len(row) != 16 or row[0] != "sample" for row in actual_rows):
        raise ValueError("Malformed actual replay sample")
    actual = [tuple(map(int, row[1:])) for row in actual_rows]
    if [row[0] for row in actual] != list(range(len(actual))):
        raise ValueError("Actual replay trajectory is not contiguous")
    from hashlib import sha256 as hash_bytes
    differences = [(i, a, b) for i, (a, b) in enumerate(zip(samples, actual)) if a != b]
    receipt.update(
        replay_active_samples=len(actual),
        replay_ghost_sha256=hash_bytes(observed.encode("ascii")).hexdigest(),
        replay_ghost_checksum=observed_lines[-1].split()[1],
        compared_samples=min(len(samples), len(actual)),
        differing_samples_in_overlap=len(differences),
        first_sample_differences=differences[:8],
        exact_active_trajectory_bytes=(observed == trace))
    if observed != trace:
        raise ValueError("Actual private replay trajectory differs from source")




if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("exe", "rom", "fixture", "work", "receipt"):
        ap.add_argument("--" + name, type=Path, required=True)
    args = ap.parse_args()
    receipt = {"scope": "actual-native-aot-linux-switcher-replay",
               "release_gate_credit": 0,
               "private_replay_exact_record_and_career_isolation": False}
    try:
        switcher_replay_experiment(args.exe.resolve(), args.rom.resolve(),
                                   args.fixture.resolve(), args.work.resolve(),
                                   video="x11", timeout=180, receipt=receipt)
    finally:
        args.receipt.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n",
                                encoding="utf-8")
