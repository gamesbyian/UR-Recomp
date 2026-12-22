#!/usr/bin/env python3
"""Short actual Win32 native exact-word transport controls; no course credit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

def verify(exe, rom, output):
    exe, rom = exe.resolve(strict=True), rom.resolve(strict=True)
    output.mkdir(parents=True, exist_ok=False)
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    # The mixed case independently checks the existing implicit press release,
    # while explicit zero and adjacent nonzero holds must stay exact.
    cases = (
        ("exact", "holdword 001 2\nholdword 100 1\nholdword 000 2\nholdword 240 1\nquit\n",
         [1, 1, 0x100, 0, 0, 0x240], 0, True),
        ("mixed", "press b 1\nholdword 100 2\npress x 1\nquit\n",
         [1, 0, 0x100, 0x100, 0x200, 0], 0, True),
        ("zero", "holdword 000 1\nquit\n", [0], 0, True),
        ("invalid", "holdword 001 2\nholdword 000 0\nquit\n", [], 3, True),
        ("ordinary", "press b 2\npress a 1\nquit\n", [], 0, True),
        ("silent", "holdword 001 1\nquit\n", [], 0, False),
    )
    report = {"exe_sha256": digest, "cases": {}, "course_credit": 0}
    with tempfile.TemporaryDirectory(prefix="ur-nogap-") as temp:
        for name, script, expected, exit_code, witness in cases:
            work = Path(temp) / name
            work.mkdir()
            user = work / "user"
            user.mkdir()
            config = work / "config.ini"
            config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n", encoding="ascii")
            route = work / "input.script"
            route.write_text(script, encoding="ascii")
            env = dict(os.environ, SNESRECOMP_USER_DATA_DIR=str(user),
                       UR_EXECUTION_MODE="authentic", UR_NOGAP_GUEST_WITNESS="1" if witness else "0",
                       SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="windows")
            outcome = subprocess.run(
                [str(exe), "--no-launcher", "--config", str(config), "--script", str(route), str(rom)],
                cwd=work, env=env, capture_output=True, text=True, errors="replace", timeout=60)
            log = outcome.stdout + "\n" + outcome.stderr
            rows = [(int(f), int(w, 16)) for f, w in re.findall(
                r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$", log, re.M)]
            expected_rows = [(i + 1, 0x40000000 | w) for i, w in enumerate(expected)]
            report["cases"][name] = {"exit": outcome.returncode, "completed_words": rows,
                                     "expected_words": expected_rows,
                                     "invalid_refused": "script: invalid or excessive holdword" in log}
            (output / "transport.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            if outcome.returncode != exit_code or rows != expected_rows:
                raise ValueError(f"{name}: actual native completed frames or exit mismatch: {report['cases'][name]}")
            if name == "invalid" and not report["cases"][name]["invalid_refused"]:
                raise ValueError("malformed prefix was not refused")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != digest:
        raise ValueError("executed PE changed")
    print("Win32 exact-word transport controls passed; no physical or complete-course credit.")


def verify_two_player_route(exe, rom, output, script):
    """Same linked PE, actual stock route, independent cold roots and full traces.

    Append one explicit neutral word solely to opt in to the completed-frame
    witness. The preceding pinned route and its original dumps are untouched.
    No guest writes, frontend automation, or physical-controller claim.
    """
    from baldosa_windows_native_pause_route import frame_crcs

    exe, rom, script = (p.resolve(strict=True) for p in (exe, rom, script))
    original = script.read_text(encoding="ascii")
    if not original.rstrip().endswith("\nquit") or original.splitlines().count("quit") != 1:
        raise ValueError("expected original two-player route with final quit")
    route_text = original.rstrip()[:-4] + "holdword 000 1\nquit\n"
    route_sha = hashlib.sha256(route_text.encode("ascii")).hexdigest()
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    report = {
        "source_commit": os.environ.get("GITHUB_SHA"),
        "exe_sha256": digest,
        "original_script_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
        "witness_script_sha256": route_sha,
        "modes": {},
        "course_credit": 0,
    }
    comparison = output / "mode-comparison.json"
    for mode in ("authentic", "modern"):
        with tempfile.TemporaryDirectory(prefix="ur-j06-" + mode + "-") as temp:
            work = Path(temp)
            user, fd, dump = (work / name for name in ("user", "fd", "dump"))
            for directory in (user, fd, dump):
                directory.mkdir()
            config = work / "config.ini"
            config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n", encoding="ascii")
            route = work / "input.script"
            route.write_bytes(route_text.encode("ascii"))
            env = dict(os.environ, SNESRECOMP_USER_DATA_DIR=str(user),
                       UR_EXECUTION_MODE=mode, UR_BALDOSA_MODERN_INPUT="1",
                       UR_BALDOSA_MODERN_ROOT="0", UR_BALDOSA_MODERN_PROFILE_SELECT="0",
                       UR_NOGAP_GUEST_WITNESS="1", SNESRECOMP_FRAMEDUMP_PIXELS="0",
                       SNESRECOMP_DUMP_DIR=str(dump),
                       SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="windows")
            outcome = subprocess.run(
                [str(exe), "--no-launcher", "--config", str(config),
                 "--script", str(route), "--framedump", str(fd), str(rom)],
                cwd=work, env=env, capture_output=True, text=True, errors="replace", timeout=95)
            log = outcome.stdout + "\n" + outcome.stderr
            (output / (mode + ".log")).write_text(log, encoding="utf-8")
            rows = [(int(f), int(w, 16)) for f, w in re.findall(
                r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$", log, re.M)]
            crcs = frame_crcs(fd) if any(fd.glob("frame_*.json")) else []
            report["modes"][mode] = {"exit": outcome.returncode, "completed_words": rows,
                                     "wram_crcs": crcs}
            comparison.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            if outcome.returncode or len(rows) < 2473 or len(rows) != len(crcs):
                raise ValueError(f"{mode}: incomplete actual two-player route trace")
            if [f for f, _ in rows] != list(range(1, len(rows) + 1)):
                raise ValueError(f"{mode}: missing or repeated completed frame")
            words = [w for _, w in rows]
            if any(w & 0xc0000000 != 0xc0000000 for w in words):
                raise ValueError(f"{mode}: a scripted seat disconnected")
            if not {0x8000, 0x80000, 0x80080}.issubset({w & 0xffffff for w in words}):
                raise ValueError(f"{mode}: missing P2 Start/Right or joint Right input")
            if words[-1] != 0xc0000000:
                raise ValueError(f"{mode}: final exact idle word was not delivered")
            for tag in ("go", "t060", "t120", "t240", "t480"):
                if not re.search(r"script f=\d+ dump " + tag + r" ok", log):
                    raise ValueError(f"{mode}: missing original stock route dump {tag}")
    if report["modes"]["authentic"] != report["modes"]["modern"]:
        raise ValueError("Authentic and Modern stock script completed words/WRAM differ")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != digest:
        raise ValueError("executed PE changed")
    report["equal"] = True
    comparison.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Authentic/Modern actual two-seat stock script completed words and WRAM agree.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--two-player-script", type=Path)
    args = parser.parse_args()
    verify(args.exe, args.rom, args.out)
    if args.two_player_script:
        verify_two_player_route(args.exe, args.rom, args.out, args.two_player_script)
