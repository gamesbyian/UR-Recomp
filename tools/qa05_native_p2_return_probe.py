"""Native SDL P2 replacement after disconnect pause; virtual only."""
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
mode = os.environ.get("UR_QA05_RETURN_MODE", "return")
assert mode in ("return", "return-pad", "return-p2-pad"), mode
scope = os.environ.get("UR_QA05_RETURN_SCOPE") == "1"
assert not scope or mode == "return-p2-pad", mode
ticks = 72 if scope else 40
env = dict(os.environ, SNESRECOMP_USER_DATA_DIR=str(user),
    SDL_VIDEODRIVER="windows", SDL_AUDIODRIVER="dummy",
    SNESRECOMP_UR_BACKGROUND_PAD_INPUT="1",
    UR_EXECUTION_MODE="modern", UR_BALDOSA_MODERN_INPUT="1",
    UR_BALDOSA_MODERN_ROOT="0", UR_BALDOSA_PAUSE_SMOKE="0",
    UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE=mode)
log = out / "native-game.log"
with log.open("w", encoding="utf-8") as stream:
    p = subprocess.run([str(exe), "--no-launcher", "--config", str(config),
        "--script", str(script), str(rom)], env=env, cwd=out,
        stdout=stream, stderr=subprocess.STDOUT, timeout=200)
data = log.read_text(encoding="utf-8", errors="replace")
print("\n".join(s for s in data.splitlines() if "UR_QA05_RETURN" in s or
    "UR_BALDOSA_LIFECYCLE" in s or "UR_CONTROLLER_SEAT" in s or "UR_BALDOSA_NATIVE_PAUSE_MENU" in s))
assert p.returncode == 0, p.returncode
departed = re.findall(r"UR_QA05_RETURN_DEPART p1=(\d+) p2=(\d+)", data)
seated = re.findall(r"UR_QA05_RETURN_SEATED p1=(\d+) p2=(\d+)", data)
assert len(departed) == len(seated) == 1, (departed, seated)
assert departed[0][0] == seated[0][0] and departed[0][1] != seated[0][1]
assert seated[0][0] != seated[0][1]
assert re.search(r"UR_BALDOSA_LIFECYCLE_PAUSE reason=\S+ seat=2 applied=1", data)
assert re.search(rf"UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE mode={mode} result=pass detail=return_seated_frozen_resumed_go_fresh_start race_frames=\d+ paused_ticks={ticks} frames_after_resume=\d+", data)
phase = None
observed = {k: [] for k in ("held", "release", "repress", "cleanup")}
samples = []
for line in data.splitlines():
    m = re.match(r"UR_QA05_RETURN_PHASE (\w+)", line)
    if m:
        phase = m[1]
        continue
    m = re.fullmatch(r"UR_QA05_RETURN_FILTER sample=(\d+) frame=(\d+) incoming=([0-9a-f]{8}) filtered=([0-9a-f]{8}) guest=([0-9a-f]{8})", line)
    if not m:
        continue
    n = int(m[1])
    words = [int(x, 16) for x in m.group(3, 4, 5)]
    assert all(w & 0xff000000 == 0xc0000000 for w in words), words
    assert all(not w & 8 for w in words), words
    if mode in ("return-pad", "return-p2-pad"):
        assert all(not w & 0x1001 for w in words[1:]), words
    samples.append(n)
    assert phase in observed, phase
    observed[phase].append(tuple(bool(w & 0x8000) for w in words))
assert samples == list(range(1, len(samples)+1)), samples
assert (True, False, False) in observed["held"], observed
assert all(not f and not g for _, f, g in observed["held"]), observed
assert (False, False, False) in observed["release"], observed
assert (True, True, True) in observed["repress"], observed
assert (False, False, False) in observed["cleanup"], observed
assert not re.search(r"APU sync timeout", data, re.IGNORECASE)
if mode in ("return-pad", "return-p2-pad"):
    if mode == "return-p2-pad":
        p1, p2 = seated[0]
        request = f"UR_QA05_RETURN_CONFIRM_REQUEST selected=0 p2={p2} p1={p1}"
        assert f"UR_QA05_RETURN_CONFIRM_DISPATCH seat=2 pressed=1 p1={p1} p2={p2} paused=1" in data
        assert not re.search(r"UR_QA05_RETURN_CONFIRM_DISPATCH seat=1 ", data)
    else:
        request = f"UR_QA05_RETURN_CONFIRM_REQUEST selected=0 p1={seated[0][0]}"
    markers = (request,
        "UR_BALDOSA_NATIVE_PAUSE_MENU action=3 selected=0 result=0 paused=0",
        "UR_QA05_RETURN_CONFIRM_OWNED frame=1",
        "UR_QA05_RETURN_CONFIRM_RELEASED frame=8")
    positions = [data.index(marker) for marker in markers]
    assert positions == sorted(positions), positions
    assert all(data.count(marker) == 1 for marker in markers), markers
    if mode == "return-p2-pad":
        assert f"UR_QA05_RETURN_CONFIRM_DISPATCH seat=2 pressed=0 p1={p1} p2={p2} paused=0" in data
        if scope:
            # Require actual dispatched edges, in order, on every non-Resume
            # row, with a separate native assertion after each release.
            pattern = r"UR_QA05_RETURN_SCOPE_(?:DISPATCH|BLOCKED) [^\n]+"
            actual = re.findall(pattern, data)
            expected = []
            for row in (1, 6, 5):
                for pressed in (1, 0):
                    expected.append(f"UR_QA05_RETURN_SCOPE_DISPATCH selected={row} pressed={pressed} p2={p2} paused=1")
                expected.append(f"UR_QA05_RETURN_SCOPE_BLOCKED selected={row} press_release=1 frozen=1")
            assert actual == expected, (actual, expected)
            assert data.index(actual[-1]) < positions[0]
            print("QA05_REPLACEMENT_P2_SCOPE_PASS restart=blocked options=blocked quit=blocked virtual=1 physical=0")
        print("QA05_REPLACEMENT_P2_RESUME_PASS virtual=1 physical=0")
    else:
        print("QA05_P2_CONTROLLER_ONLY_RESUME_PASS virtual=1 physical=0")
else:
    print("QA05_P2_CONTROLLER_RETURN_PASS virtual=1 physical=0")
