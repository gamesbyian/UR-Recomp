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

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    verify(args.exe, args.rom, args.out)
