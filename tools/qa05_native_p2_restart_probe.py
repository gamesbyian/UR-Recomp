"""Exact-native QA05 diagnostic; no physical-controller signoff."""
import os
import re
import subprocess
import sys
from pathlib import Path

exe, rom, script, out = map(lambda p: Path(p).resolve(), sys.argv[1:])
out.mkdir(parents=True, exist_ok=False)
user = out / "user"
user.mkdir()
config = out / "config.ini"
config.write_text("[Sound]\nEnableAudio = 0\n", encoding="ascii")
env = dict(os.environ, SNESRECOMP_USER_DATA_DIR=str(user),
    SDL_VIDEODRIVER="windows", SDL_AUDIODRIVER="dummy",
    SNESRECOMP_UR_BACKGROUND_PAD_INPUT="1",
    UR_EXECUTION_MODE="modern", UR_BALDOSA_MODERN_INPUT="1",
    UR_BALDOSA_MODERN_ROOT="0", UR_BALDOSA_PAUSE_SMOKE="1",
    UR_BALDOSA_PHYSICAL_PAUSE_SMOKE="1",
    UR_BALDOSA_PAUSE_PANEL_NAV_SMOKE="1",
    UR_BALDOSA_DELAYED_RESTART_SMOKE="1",
    UR_BALDOSA_RESTART_SAME_FRAME_SMOKE="0",
    UR_BALDOSA_PAUSE_SMOKE_AT_FRAME="1952",
    UR_BALDOSA_PAUSE_REQUIRE_RACE="1",
    UR_BALDOSA_QA05_P2_RESTART_SMOKE="1")
log = out / "native-game.log"
with log.open("w", encoding="utf-8") as stream:
    p = subprocess.run([str(exe), "--no-launcher", "--config", str(config),
        "--script", str(script), str(rom)], env=env, cwd=out,
        stdout=stream, stderr=subprocess.STDOUT, timeout=200)
data = log.read_text(encoding="utf-8", errors="replace")
print("\n".join(s for s in data.splitlines() if "UR_QA05" in s or
    "UR_BALDOSA_NATIVE_PAUSE" in s or "UR_BALDOSA_NATIVE_RESTART" in s))
assert p.returncode == 0, p.returncode
assert re.search(r"UR_BALDOSA_NATIVE_PAUSE ARMED .*live_race=1", data)
assert re.search(r"UR_BALDOSA_NATIVE_RESTART DELAYED .*paused=1 sram_equal=1 wram_rewound=1", data)
assert "UR_BALDOSA_NATIVE_PAUSE RESUMED " in data
assert data.count("UR_QA05_P2_RESTART host_owns=1") == 1
assert data.count("UR_QA05_P2_SEATED ") == 1
if os.environ.get("UR_BALDOSA_QA05_EARLY_START") == "1":
    # A fresh P2 Start during the countdown intentionally opens stock Continue.
    # Prove the paused countdown is frozen, then resumes after a new P2 edge.
    go = re.findall(r"UR_QA05_EARLY_GO frame=(\d+) stock_resume_at=(\d+)", data)
    assert len(go) == 1, go
    go_frame, resume_at = map(int, go[0])
    assert 16 <= resume_at <= 36, resume_at
    states = {int(elapsed): (int(frame), int(cursor, 16), int(countdown, 16), int(start, 16))
        for elapsed, frame, cursor, countdown, start in re.findall(
            r"UR_QA05_EARLY_STATE elapsed=(\d+) frame=(\d+) cursor=([0-9a-f]+) countdown=([0-9a-f]+).*? p2start=([0-9a-f]+)", data)}
    assert states[8][1] == 0 and states[8][2] > 0
    frozen = states[8][2]
    assert states[9][1:] == (1, frozen, 1), states[9]
    assert all(states[i][1:3] == (1, frozen) for i in range(9, resume_at + 1)), states
    assert states[resume_at][3] == 0, states[resume_at]
    assert states[resume_at + 1][1:] == (0, frozen, 1), states[resume_at + 1]
    assert any(cursor == 0 and countdown < frozen and frame < go_frame
        for elapsed, (frame, cursor, countdown, _) in states.items()
        if elapsed > resume_at + 4), states
    phases = [data.index("UR_QA05_P2_PHASE " + phase + "\n") for phase in
        ("release", "repress", "cleanup", "stock_resume", "stock_resume_release")]
    assert phases == sorted(phases) and phases[-1] < data.index("UR_QA05_EARLY_GO ")
    assert not re.search(r"APU sync timeout", data, re.IGNORECASE)
else:
    assert data.count("UR_QA05_P2_GO_BEFORE_REPRESS ") == 1
    assert data.index("UR_QA05_P2_PHASE release") < data.index("UR_QA05_P2_GO_BEFORE_REPRESS ") < data.index("UR_QA05_P2_PHASE repress")
phase = None
observed = {k: [] for k in ("held", "release", "repress", "stock_resume", "stock_resume_release")}
samples = []
for line in data.splitlines():
    m = re.fullmatch(r"UR_QA05_P2_PHASE (\w+)", line)
    if m:
        phase = m[1]
        continue
    m = re.fullmatch(r"UR_QA05_P2_FILTER sample=(\d+) frame=(\d+) incoming=([0-9a-f]{8}) filtered=([0-9a-f]{8}) guest=([0-9a-f]{8}) host_owns=0", line)
    if not m:
        continue
    n, frame = map(int, m.group(1, 2))
    incoming, filtered, guest = (int(x, 16) for x in m.group(3, 4, 5))
    assert (incoming & 0xff000000) == (filtered & 0xff000000) == (guest & 0xff000000) == 0xc0000000
    samples.append(n)
    if phase in observed:
        observed[phase].append(tuple(bool(x & 0x8000) for x in (incoming, filtered, guest)))
assert samples == list(range(1, len(samples)+1)), samples
assert len(samples) >= 12, samples
assert (True, False, False) in observed["held"], observed
assert all(not f and not g for _, f, g in observed["held"]), observed
assert (False, False, False) in observed["release"], observed
assert (True, True, True) in observed["repress"], observed
if os.environ.get("UR_BALDOSA_QA05_EARLY_START") == "1":
    assert (True, True, True) in observed["stock_resume"], observed
    assert (False, False, False) in observed["stock_resume_release"], observed
    print("QA05_P2_STOCK_COUNTDOWN_PAUSE_RESUME_PASS virtual=1 physical=0")
print("QA05_P2_NATIVE_MAPPED_LATCH_PASS virtual=1 physical=0")
