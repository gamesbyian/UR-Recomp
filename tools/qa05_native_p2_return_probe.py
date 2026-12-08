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
repeat = os.environ.get("UR_QA05_RETURN_REPEAT") == "1"
assert not repeat or (mode == "return-p2-pad" and not scope), mode
reset = os.environ.get("UR_QA05_RETURN_RESET") == "1"
assert not reset or (mode == "return-p2-pad" and not scope and not repeat), mode
dual = os.environ.get("UR_QA05_RETURN_DUAL") == "1"
assert not dual or (mode == "return-p2-pad" and not scope and not repeat and not reset), mode
reverse = os.environ.get("UR_QA05_RETURN_REVERSE") == "1"
assert not reverse or (mode == "return-pad" and not scope and not repeat and not reset and not dual), mode
ticks = 72 if scope else 52 if reverse else 40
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
assert len(departed) == len(seated) == (2 if repeat else 1), (departed, seated)
for old, new in zip(departed, seated):
    assert (old[0] != new[0] if dual or reverse else old[0] == new[0]) and old[1] != new[1]
    assert new[0] != new[1]
if dual:
    old, new = departed[0], seated[0]
    assert len(set(old + new)) == 4, (old, new)
    assert len(re.findall(r"UR_BALDOSA_LIFECYCLE_PAUSE reason=\S+ seat=\d+ applied=1", data)) == 1
    expected = [
        f"UR_QA05_RETURN_DUAL tick=6 p1={old[0]} p2=-1 notice=P2 CONTROLLER DISCONNECTED frozen=1",
        "UR_QA05_RETURN_DUAL tick=12 p1=-1 p2=-1 notice=P1 CONTROLLER DISCONNECTED frozen=1",
        f"UR_QA05_RETURN_DUAL tick=18 p1={new[0]} p2=-1 notice=P2 CONTROLLER DISCONNECTED frozen=1",
        f"UR_QA05_RETURN_DUAL tick=30 p1={new[0]} p2={new[1]} notice=P1 CONTROLLER RECONNECTED frozen=1",
    ]
    assert re.findall(r"UR_QA05_RETURN_DUAL [^\n]+", data) == expected
    assert data.index(expected[-1]) < data.index("UR_QA05_RETURN_CONFIRM_REQUEST")
if reverse:
    old, new = departed[0], seated[0]
    assert len(set(old + new)) == 4
    assert re.findall(r"UR_BALDOSA_LIFECYCLE_PAUSE reason=\S+ seat=\d+ applied=1", data) == [
        "UR_BALDOSA_LIFECYCLE_PAUSE reason=controller_disconnect seat=1 applied=1"]
    expected = [
        f"UR_QA05_RETURN_REVERSE tick=6 p1=-1 p2={old[1]} notice=P1 CONTROLLER DISCONNECTED frozen=1 permission=0",
        "UR_QA05_RETURN_REVERSE tick=12 p1=-1 p2=-1 notice=P1 CONTROLLER DISCONNECTED frozen=1 permission=0",
        f"UR_QA05_RETURN_REVERSE tick=18 p1={new[0]} p2=-1 notice=P2 CONTROLLER DISCONNECTED frozen=1 permission=0",
        f"UR_QA05_RETURN_REVERSE tick=30 p1={new[0]} p2={new[1]} notice=P1 CONTROLLER RECONNECTED frozen=1 permission=0",
    ]
    assert re.findall(r"UR_QA05_RETURN_REVERSE [^\n]+", data) == expected
    p1, p2 = new
    edges = [f"UR_QA05_RETURN_CONFIRM_DISPATCH seat={seat} pressed={pressed} p1={p1} p2={p2} paused={paused}"
             for seat, pressed, paused in ((2, 1, 1), (2, 0, 1), (1, 1, 1), (1, 0, 0))]
    assert re.findall(r"UR_QA05_RETURN_CONFIRM_DISPATCH [^\n]+", data) == edges
    markers = [expected[-1], edges[0], edges[1],
        "UR_QA05_RETURN_REVERSE_BLOCKED frozen=1 permission=0",
        f"UR_QA05_RETURN_CONFIRM_REQUEST selected=0 p1={p1}", edges[2],
        "UR_BALDOSA_NATIVE_PAUSE_MENU action=3 selected=0 result=0 paused=0", edges[3]]
    positions = [data.index(marker) for marker in markers]
    assert positions == sorted(positions)
    assert all(data.count(marker) == 1 for marker in markers)
if repeat:
    assert departed[1] == seated[0]
    assert len({departed[0][1], seated[0][1], seated[1][1]}) == 3
    assert len(re.findall(r"UR_BALDOSA_LIFECYCLE_PAUSE reason=\S+ seat=2 applied=1", data)) == 2
    assert len(re.findall(r"UR_QA05_RETURN_REPEAT_DETACH p2=\d+ frozen_ticks=40 confirm_held=1", data)) == 1
assert re.search(rf"UR_BALDOSA_LIFECYCLE_PAUSE reason=\S+ seat={1 if reverse else 2} applied=1", data)
assert re.search(rf"UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE mode={mode} result=pass detail=return_seated_frozen_resumed_go_fresh_start race_frames=\d+ paused_ticks={ticks} frames_after_resume=\d+", data)
if reset:
    # Preserve every original recovery assertion on the first phase. The
    # second ordinary pause has its own exact ordered SDL and WRAM witness.
    assert data.count("UR_QA05_RETURN_RESET_BEGIN ") == 1
    data, reset_data = data.split("UR_QA05_RETURN_RESET_BEGIN ", 1)
    p1, p2 = seated[0]
    assert reset_data.startswith(f"p1={p1} p2={p2}\n")
    edges = re.findall(r"UR_QA05_RETURN_RESET_DISPATCH [^\n]+", reset_data)
    expected = [
        f"UR_QA05_RETURN_RESET_DISPATCH seat={seat} button={button} pressed={pressed} p1={p1} p2={p2} paused={paused}"
        for seat, button, pressed, paused in (
            (1, "start", 1, 0), (1, "start", 0, 1),
            (2, "confirm", 1, 1), (2, "confirm", 0, 1),
            (1, "confirm", 1, 1), (1, "confirm", 0, 0))
    ]
    assert edges == expected, (edges, expected)
    ordered = [edges[0], edges[1],
        "UR_QA05_RETURN_RESET_PAUSED selected=0 permission=0",
        edges[2], edges[3], "UR_QA05_RETURN_RESET_BLOCKED ticks=12 frozen=1",
        edges[4], "UR_BALDOSA_NATIVE_PAUSE_MENU action=3 selected=0 result=0 paused=0",
        edges[5], f"UR_QA05_RETURN_RESET_RESUMED frames=8 p1={p1} p2={p2} advancing=1"]
    positions = [reset_data.index(marker) for marker in ordered]
    assert positions == sorted(positions)
    assert all(reset_data.count(marker) == 1 for marker in ordered)
    assert not re.search(r"APU sync timeout", reset_data, re.IGNORECASE)
    print("QA05_P2_RECOVERY_PERMISSION_RESET_PASS p2_blocked=1 p1_resumed=1 virtual=1 physical=0")
phase = None
cycles = []
frames = []
for line in data.splitlines():
    m = re.match(r"UR_QA05_RETURN_PHASE (\w+)", line)
    if m:
        phase = m[1]
        if phase == "held":
            observed = {k: [] for k in ("held", "release", "repress", "cleanup")}
            samples = []
            cycles.append((samples, observed))
        assert cycles and phase in observed, phase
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
    assert cycles and phase in observed, phase
    samples.append(n)
    frames.append(int(m[2]))
    observed[phase].append(tuple(bool(w & 0x8000) for w in words))
# Native counters restart at each controller recovery; validate both
# cycles independently, never discard the first cycle's held samples.
assert len(cycles) == (2 if repeat else 1), cycles
for samples, observed in cycles:
    assert samples == list(range(1, len(samples)+1)), samples
    assert (True, False, False) in observed["held"], observed
    assert all(not f and not g for _, f, g in observed["held"]), observed
if repeat:
    first_samples, first = cycles[0]
    assert first_samples == [1, 2], first_samples
    assert first["held"] == [(True, False, False), (False, False, False)], first
    assert not any(first[k] for k in ("release", "repress", "cleanup")), first
    assert all(a < b for a, b in zip(frames, frames[1:])), frames
samples, observed = cycles[-1]
assert (False, False, False) in observed["release"], observed
assert (True, True, True) in observed["repress"], observed
assert (False, False, False) in observed["cleanup"], observed
assert not re.search(r"APU sync timeout", data, re.IGNORECASE)
if mode in ("return-pad", "return-p2-pad"):
    if mode == "return-p2-pad":
        p1, p2 = seated[-1]
        request = f"UR_QA05_RETURN_CONFIRM_REQUEST selected=0 p2={p2} p1={p1}"
        assert f"UR_QA05_RETURN_CONFIRM_DISPATCH seat=2 pressed=1 p1={p1} p2={p2} paused=1" in data
        assert not re.search(r"UR_QA05_RETURN_CONFIRM_DISPATCH seat=1 ", data)
    else:
        request = f"UR_QA05_RETURN_CONFIRM_REQUEST selected=0 p1={seated[0][0]}"
    markers = (request,
        "UR_BALDOSA_NATIVE_PAUSE_MENU action=3 selected=0 result=0 paused=0",
        "UR_QA05_RETURN_CONFIRM_OWNED frame=1",
        "UR_QA05_RETURN_CONFIRM_RELEASED frame=8")
    positions = [data.rindex(marker) for marker in markers]
    assert positions == sorted(positions), positions
    if repeat:
        p1a, p2a = seated[0]
        first_markers = (
            f"UR_QA05_RETURN_DEPART p1={departed[0][0]} p2={departed[0][1]}",
            f"UR_QA05_RETURN_SEATED p1={p1a} p2={p2a}",
            f"UR_QA05_RETURN_CONFIRM_REQUEST selected=0 p2={p2a} p1={p1a}",
            f"UR_QA05_RETURN_CONFIRM_DISPATCH seat=2 pressed=1 p1={p1a} p2={p2a} paused=1",
            markers[1], markers[2],
            f"UR_QA05_RETURN_REPEAT_DETACH p2={p2a} frozen_ticks=40 confirm_held=1",
            f"UR_QA05_RETURN_DEPART p1={p1a} p2={p2a}",
            f"UR_QA05_RETURN_SEATED p1={p1} p2={p2}")
        first_positions = [data.index(marker) for marker in first_markers]
        assert first_positions == sorted(first_positions) and first_positions[-1] < positions[0]
        assert data.count(markers[1]) == data.count(markers[2]) == 2
        assert data.count(markers[3]) == 1
        print("QA05_REPEATED_P2_RETURN_PASS cycles=2 distinct_p2=3 virtual=1 physical=0")
    else:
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
        if dual:
            print("QA05_DUAL_SEAT_RETURN_PASS distinct_ids=4 pauses=1 priority=1 virtual=1 physical=0")
        print("QA05_REPLACEMENT_P2_RESUME_PASS virtual=1 physical=0")
    else:
        if reverse:
            print("QA05_REVERSE_SEAT_RETURN_PASS distinct_ids=4 pauses=1 p2_blocked=1 p1_resumed=1 virtual=1 physical=0")
        print("QA05_P2_CONTROLLER_ONLY_RESUME_PASS virtual=1 physical=0")
else:
    print("QA05_P2_CONTROLLER_RETURN_PASS virtual=1 physical=0")
