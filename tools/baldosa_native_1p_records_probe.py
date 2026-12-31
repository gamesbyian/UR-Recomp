#!/usr/bin/env python3
"""One real Baldosa Win32 Modern 1P result -> canonical Records -> fresh game read.

Reuses the executable, profile codec fixture, source stock script grammar and
read-only root presenter in baldosa_windows_native_pause_route.py. This is a
product integration witness; it makes NO original/native parity, controller
hardware, or release-certification assertion.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from baldosa_windows_native_pause_route import (
    USA_SHA256,
    native_modern_race_entry_script,
    verify_named_profile_boot_bytes,
    verify_native_profile_checkpoint,
    sha256,
)

PROFILE = "native-ci-rider"
FINISH_CONTROLS = (
    "press right 600",
    "press right+a 30",
    "press right 600",
    "press right+up 60",
    "press right 900",
    "press right+b 30",
    "press right 1200",
)


def source_finish_script() -> str:
    """Drive source stock inputs; result may have passed before route ends."""
    base = native_modern_race_entry_script(1)
    tail = "dump go\nquit\n"
    if not base.endswith(tail):
        raise ValueError("Native Modern stock GO grammar changed")
    return (base[:-len(tail)] + "dump go\n" +
            "\n".join(FINISH_CONTROLS) +
            "\nwait 60\n"
            "dump after-source-drive\nquit\n")


def source_result_published(log: str, *, profile: str = PROFILE) -> None:
    required = (
        "UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c",
        "UR_BALDOSA_NATIVE_RUN CAPTURED=1 mode=race-1p "
        f"profile={profile} course=course:01 ",
        "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p ",
    )
    if any(log.count(marker) != 1 for marker in required):
        raise ValueError("Real Modern guest did not uniquely publish source 1P result")
    result = re.search(
        r"(?m)^UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p "
        r"race_host=(\d+) result_host=(\d+) finish_ticks60=(\d+) "
        r"input_frames=(\d+) input_runs=(\d+) published=(\d+)$", log)
    if (not result or int(result[6]) != 1 or int(result[3]) <= 0 or
            int(result[1]) >= int(result[2]) or int(result[4]) == 0 or
            "UR_BALDOSA_NATIVE_RUN SAVE_PENDING=1" in log or
            "UR_BALDOSA_NATIVE_RUN NOT_SAVED=1" in log):
        raise ValueError("Original-source finish never committed a real 1P run")


def native_records_reopened(log: str, *, profile: str = PROFILE) -> None:
    required = (
        f"UR_BALDOSA_NATIVE_PROFILE APPLIED profile={profile} ",
        "UR_BALDOSA_MODERN_ROOT records_opened=1 "
        "profile=selected validated=1 unavailable=0",
    )
    if any(log.count(marker) != 1 for marker in required):
        raise ValueError("Fresh game process did not reopen exactly one new run")
    if ("UR_BALDOSA_NATIVE_RUN CAPTURED=1" in log or
            "UR_BALDOSA_NATIVE_RESULT observed=1" in log):
        raise ValueError("Read-only fresh-game Records session minted another run")


def run_game(exe: Path, rom: Path, work: Path, user: Path,
             *, script: str, video: str, timeout: int, root_smoke: str = "1") -> str:
    work.mkdir(parents=True, exist_ok=False)
    route = work / "stock-input-route.txt"
    route.write_text(script, encoding="ascii")
    config = work / "config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n", encoding="ascii")
    env = os.environ.copy()
    env.update({
        "SNESRECOMP_USER_DATA_DIR": str(user),
        "UR_EXECUTION_MODE": "modern",
        "UR_BALDOSA_MODERN_ROOT": "1",
        "UR_BALDOSA_MODERN_ROOT_KEY_SMOKE": root_smoke,
        "UR_BALDOSA_MODERN_PROFILE_SELECT": "1",
        "UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS": "1",
        "UR_BALDOSA_MODERN_INPUT": "1",
        "UR_BALDOSA_PAUSE_SMOKE": "0",
        "SDL_VIDEODRIVER": video,
        "SDL_AUDIODRIVER": "dummy",
    })
    if root_smoke == "38":
        env["UR_BALDOSA_PRIVATE_REPLAY_CAPTURE_DIR"] = str(work)
    try:
        process = subprocess.run(
            [str(exe), "--no-launcher", "--config", str(config),
             "--script", str(route), str(rom)], cwd=work, env=env,
            capture_output=True, text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Real stock source-result route timed out") from exc
    log = process.stdout + "\n" + process.stderr
    (work / "log.txt").write_text(log, encoding="utf-8")
    if process.returncode:
        raise RuntimeError(
            f"Native Windows guest exited {process.returncode}: {log[-2700:]}")
    return log


def replay_result_raster(work: Path, log: str, *,
                         stage: str = "replay-complete") -> dict[str, object]:
    """Require a real post-overlay source raster, not just a settlement log.

    This checks the visible centered yellow frame and text ink, not physical
    display output or independent OCR. The PAM is retained for visual review.
    """
    if stage not in ("replay-complete", "replay-stopped"):
        raise ValueError("Unknown replay witness stage")
    captures = list(work.glob("modern-native-replay-*.pam"))
    if stage == "replay-stopped":
        # A later mismatch may also be captured; it cannot substitute for
        # the actual active-race interruption strip.
        captures = [p for p in captures if p.name.startswith("modern-native-replay-stopped-")]
    if len(captures) != 1:
        raise ValueError("Expected one replay witness raster")
    path = captures[0]
    match = re.fullmatch(rf"modern-native-{stage}-(256|342)x224\.pam", path.name)
    if not match:
        raise ValueError("Missing expected replay witness raster")
    width = int(match[1])
    header = (f"P7\nWIDTH {width}\nHEIGHT 224\nDEPTH 4\nMAXVAL 255\n"
              "TUPLTYPE RGB_ALPHA\nENDHDR\n").encode("ascii")
    data = path.read_bytes()
    if not data.startswith(header) or len(data) != len(header) + width * 224 * 4:
        raise ValueError("Invalid replay result PAM")
    pixels = data[len(header):]
    fnv = 1469598103934665603
    for byte in pixels:
        fnv = ((fnv ^ byte) * 1099511628211) & 0xffffffffffffffff
    receipt = (rf"(?m)^UR_BALDOSA_MODERN_TITLE native_capture=1 stage={stage} "
               rf"guest_frame=\d+ raster={width}x224 rgba_fnv1a64={fnv:016x} path=")
    if len(re.findall(receipt, log)) != 1:
        raise ValueError("Replay raster missing exact native capture receipt")
    border = bytes.fromhex("f8f800ff" if stage == "replay-complete" else "989898ff")
    text_ink = bytes.fromhex("f8f800ff" if stage == "replay-complete" else "ffffffff")
    def pixel(x: int, y: int) -> bytes:
        offset = (y * width + x) * 4
        return pixels[offset:offset + 4]
    left = (width - 192) // 2
    if (any(pixel(x, 193) != border for x in range(left, left + 192)) or
            any(pixel(x, 213) != border for x in range(left, left + 192))):
        raise ValueError("Replay result raster lacks centered acknowledgement border")
    # Interior ink is separate from the border and must occupy multiple rows
    # and columns, rather than accepting a blank colored rectangle.
    ink = [(x, y) for y in range(199, 207) for x in range(left + 13, left + 179)
           if pixel(x, y) == text_ink]
    if len({x for x, _ in ink}) < 20 or len({y for _, y in ink}) < 3:
        raise ValueError("Replay result raster lacks visible acknowledgement text ink")
    return {"file": path.name, "source_width": width, "height": 224,
            "sha256": hashlib.sha256(data).hexdigest(),
            ("yellow_text_pixels" if stage == "replay-complete" else "white_text_pixels"): len(ink)}


def shortened_replay_record(record: bytes, frames: int = 120) -> bytes:
    """Fault-injection derivative for a disposable profile, never an earned run.

    Preserve the canonical provenance, result metadata and exact input prefix.
    Clip RLE runs to the new frame count and recalculate the artifact checksum.
    """
    lines = record.decode("ascii").splitlines()
    if lines[0] != "URRUN 1" or lines[-2] != "END":
        raise ValueError("Unexpected source record format")
    old_frames = [int(row.split()[1]) for row in lines if row.startswith("frame_count ")]
    if len(old_frames) != 1 or not 0 < frames < old_frames[0]:
        raise ValueError("Shortened replay must be a strict positive prefix")
    def checksum(body: bytes) -> str:
        # URRUN uses the full FNV-1a offset basis in completed_run_record.cpp.
        # Ghost traces and raster receipts intentionally use a different basis.
        value = 14695981039346656037
        for byte in body:
            value = ((value ^ byte) * 1099511628211) & 0xffffffffffffffff
        return f"{value:016x}"
    original_body = ("\n".join(lines[:-1]) + "\n").encode("ascii")
    if lines[-1] != "checksum " + checksum(original_body):
        raise ValueError("Source run checksum mismatch")
    clipped = []
    for row in lines[:-1]:
        if row.startswith("frame_count "):
            row = f"frame_count {frames}"
        elif row.startswith("input "):
            _, start, duration, p1, p2 = row.split()
            start, duration = int(start), int(duration)
            if start >= frames:
                continue
            row = f"input {start} {min(duration, frames - start)} {p1} {p2}"
        clipped.append(row)
    body = ("\n".join(clipped) + "\n").encode("ascii")
    return body + f"checksum {checksum(body)}\n".encode("ascii")


def run(exe: Path, rom: Path, fixture: Path, seed: Path, output: Path,
        *, video: str, timeout: int) -> dict[str, object]:
    for candidate in (exe, rom, fixture, seed):
        if not candidate.is_file() or candidate.is_symlink():
            raise ValueError(f"Missing or redirected verified input: {candidate}")
    if sha256(rom) != USA_SHA256 or seed.stat().st_size != 8192:
        raise ValueError("Missing exact USA ROM or 8192-byte stock SRAM seed")
    output.mkdir(parents=True, exist_ok=False)
    user = output / "Existing Modern Player Data With Spaces"
    user.mkdir()
    fixture_result = subprocess.run(
        [str(fixture), str(user), str(seed)], cwd=output,
        capture_output=True, text=True, timeout=timeout)
    if fixture_result.returncode:
        raise RuntimeError("Existing canonical Modern profile fixture failed: " +
                           fixture_result.stderr[-2000:])

    first = run_game(exe, rom, output / "played_native_event", user,
                     script=source_finish_script(), video=video,
                     timeout=timeout)
    source_result_published(first)
    archive = user / "runs" / PROFILE
    runs = list(archive.glob("*.urrun")) if archive.is_dir() else []
    if len(runs) != 1 or runs[0].is_symlink():
        raise ValueError("Real native 1P event did not create one canonical run")
    existing = runs[0].read_bytes()
    record_sha256 = hashlib.sha256(existing).hexdigest()
    if len(existing) == 0:
        raise ValueError("Guest published an empty Records artifact")
    ghost_path = Path(str(runs[0]) + ".urghost")
    if not ghost_path.is_file() or ghost_path.is_symlink():
        raise ValueError("Real native race did not publish its optional source ghost")
    ghost_bytes = ghost_path.read_bytes()
    ghost_lines = ghost_bytes.decode("ascii").splitlines()
    record_lines = existing.decode("ascii").splitlines()
    record_checksum = record_lines[-1].removeprefix("checksum ")
    frame_count = int(next(line.split()[1] for line in record_lines
                           if line.startswith("frame_count ")))
    if (ghost_lines[0] != "URRUN_GHOST_TRACE 1" or
            ghost_lines[1] != "run_checksum " + record_checksum or
            ghost_lines[-2] != "END"):
        raise ValueError("Ghost is not bound to the genuine source record")
    checksum = 1469598103934665603
    for byte in ("\n".join(ghost_lines[:-1]) + "\n").encode("ascii"):
        checksum = ((checksum ^ byte) * 1099511628211) & 0xffffffffffffffff
    if ghost_lines[-1] != f"checksum {checksum:016x}":
        raise ValueError("Ghost sidecar checksum failed")
    rows = [line.split() for line in ghost_lines[2:-2]]
    if not rows or any(len(row) != 16 or row[0] != "sample" for row in rows):
        raise ValueError("Missing or invalid source-world samples")
    samples = [tuple(map(int, row[1:])) for row in rows]
    frames = [row[0] for row in samples]
    if (frames != sorted(set(frames)) or frames[0] != 0 or
            frames[-1] >= frame_count or len(samples) < 100 or
            len({row[1:3] for row in samples}) < 10 or
            first.count("UR_BALDOSA_NATIVE_GHOST saved=1") != 1):
        raise ValueError("No genuine moving, frame-aligned native ghost evidence")
    verify_native_profile_checkpoint(fixture, user, PROFILE, first, timeout)
    selected_sram = user / "saves" / f"profile-{PROFILE}" / "save.srm"
    saved_sram = selected_sram.read_bytes()
    if len(saved_sram) != 8192:
        raise ValueError("Native source result damaged named 8192-byte SRAM")
    second = run_game(
        exe, rom, output / "fresh_game_records", user,
        script="turbo on\nwait 1800\nquit\n",
        video=video, timeout=timeout)
    verify_named_profile_boot_bytes(second, saved_sram)
    native_records_reopened(second)
    if runs[0].read_bytes() != existing or len(list(archive.glob("*.urrun"))) != 1:
        raise ValueError("Fresh game Records inspection changed the saved run")
    if (user / "saves/save.srm").exists():
        raise ValueError("Named native Records leaked into anonymous SRAM")
    verify_native_profile_checkpoint(fixture, user, PROFILE, second, timeout)
    # The production archive action itself owns playback; the script only
    # advances the ordinary guest. No environment record injection.
    authorities = [user / "host-state-v1.txt", user / "profiles-v1.txt",
                   selected_sram, selected_sram.parent / "host-profile.txt"]
    before = {path: path.read_bytes() for path in authorities}
    replay = run_game(exe, rom, output / "private_records_replay", user,
                      script="turbo on\nwait 10000\nquit\n", video=video,
                      timeout=max(timeout, 180), root_smoke="38")
    for marker in ("UR_BALDOSA_PRIVATE_REPLAY armed=1 course=1",
                   "UR_BALDOSA_PRIVATE_REPLAY admitted=1",
                   "UR_BALDOSA_PRIVATE_REPLAY settled=1 exact_record_bytes=1",
                   "practice_sram_restored=1",
                   "UR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1"):
        if replay.count(marker) != 1:
            raise ValueError("Private native replay evidence missing: " + marker + "\n" +
                             "\n".join(line for line in replay.splitlines()
                                       if "PRIVATE_REPLAY" in line or "practice_" in line)[-4000:])
    raster = replay_result_raster(output / "private_records_replay", replay)
    if any(marker in replay for marker in ("UR_BALDOSA_NATIVE_RUN CAPTURED=1",
                                            "UR_BALDOSA_NATIVE_RESULT observed=1")):
        raise ValueError("Private replay published career Records")
    if runs[0].read_bytes() != existing or len(list(archive.glob("*.urrun"))) != 1:
        raise ValueError("Private native replay changed the source archive")
    changed = []
    for path, old in before.items():
        actual = path.read_bytes()
        if actual != old:
            changed.append(f"{path.relative_to(user)}: "
                           f"{hashlib.sha256(old).hexdigest()} -> "
                           f"{hashlib.sha256(actual).hexdigest()}")
    if changed:
        raise ValueError("Private replay changed career authority bytes: " + "; ".join(changed))
    if (ghost_path.read_bytes() != ghost_bytes or
            len(list(archive.glob("*.urghost"))) != 1 or
            "UR_BALDOSA_NATIVE_GHOST saved=1" in replay):
        raise ValueError("Private playback mutated native ghost evidence")
    # Separate disposable profile tree: never change the genuine earned
    # archive or use the edited record as career evidence.
    stopped_user = output / "Disposable Interrupted Replay Profile"
    shutil.copytree(user, stopped_user)
    stopped_run = stopped_user / runs[0].relative_to(user)
    stopped_ghost = stopped_user / ghost_path.relative_to(user)
    stopped_ghost.unlink()  # original sidecar is bound to the original checksum
    shortened = shortened_replay_record(existing)
    stopped_run.write_bytes(shortened)
    stopped_before = {stopped_user / path.relative_to(user): old
                      for path, old in before.items()}
    stopped_work = output / "interrupted_private_replay"
    stopped = run_game(exe, rom, stopped_work, stopped_user,
                       script="turbo on\nwait 10000\nquit\n", video=video,
                       timeout=max(timeout, 180), root_smoke="38")
    for marker in ("UR_BALDOSA_PRIVATE_REPLAY armed=1 course=1",
                   "UR_BALDOSA_PRIVATE_REPLAY admitted=1",
                   "UR_BALDOSA_PRIVATE_REPLAY cancelled=guest_diverged_or_left_route",
                   "practice_sram_restored=1",
                   "UR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1"):
        if stopped.count(marker) != 1:
            raise ValueError("Interrupted private replay evidence missing: " + marker)
    stopped_raster = replay_result_raster(stopped_work, stopped, stage="replay-stopped")
    if any(marker in stopped for marker in ("UR_BALDOSA_NATIVE_RUN CAPTURED=1",
                                           "UR_BALDOSA_NATIVE_RESULT observed=1",
                                           "UR_BALDOSA_NATIVE_GHOST saved=1",
                                           "UR_BALDOSA_PRIVATE_REPLAY settled=1")):
        raise ValueError("Interrupted private replay published or claimed success")
    if (stopped_run.read_bytes() != shortened or
            set(stopped_run.parent.glob("*.urrun")) != {stopped_run} or
            list(stopped_run.parent.glob("*.urghost")) or
            any(path.read_bytes() != old for path, old in stopped_before.items())):
        raise ValueError("Interrupted private replay changed disposable career or archive")
    if (runs[0].read_bytes() != existing or ghost_path.read_bytes() != ghost_bytes or
            any(path.read_bytes() != old for path, old in before.items())):
        raise ValueError("Interrupted replay changed the original earned profile")
    evidence = output / "source-ghost"
    evidence.mkdir()
    (evidence / "source.urrun").write_bytes(existing)
    (evidence / "source.urrun.urghost").write_bytes(ghost_bytes)
    return {
        "scope": "native-windows-modern-real-guest-1p-product-integration",
        "source": "pinned Baldosa AOT stock 1P result, existing Modern codecs",
        "source_revision_note": "executable identity supplied by owning CI job",
        "first_process_source_result_published": True,
        "newly_persisted_urrun_count": 1,
        "new_run_sha256": record_sha256,
        "native_ghost_trace_sha256": hashlib.sha256(ghost_bytes).hexdigest(),
        "native_ghost_sample_count": len(samples),
        "second_native_game_process_reopened_exact_new_record": True,
        "second_process_reloaded_previous_native_sram": True,
        "private_records_replay_exact_bytes_and_career_isolation": True,
        "private_replay_result_source_raster": raster,
        "interrupted_replay_source_raster": stopped_raster,
        "interrupted_replay_disposable_record_sha256": hashlib.sha256(shortened).hexdigest(),
        "interrupted_replay_input_prefix_frames": 120,
        "interrupted_replay_career_and_archive_isolation": True,
        "original_native_strict_event_pass": False,
        "physical_controller_hardware_tested": False,
        "release_gate_credit": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("exe", "rom", "fixture", "seed", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--video", default="windows")
    parser.add_argument("--timeout", type=int, default=95)
    args = parser.parse_args()
    paths = [getattr(args, key).resolve()
             for key in ("exe", "rom", "fixture", "seed", "out")]
    data = run(*paths, video=args.video, timeout=args.timeout)
    report = paths[-1] / "report.json"
    report.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n",
                      encoding="utf-8")
    print("PASS: original native Windows 1P source result -> real saved run -> "
          "fresh game Records readback; no original/native or physical credit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
