#!/usr/bin/env python3
"""Cross-course qualification: identical pinned late NMI patch, Zoo observation window."""
import sys
from pathlib import Path
import qa01_switcher_late_nmi_candidate as late
import qa01_switcher_terminal_trace as trace

FIRST, LAST = 6150, 6189

def zoo_window(source):
    if "5695" not in source or "5790" not in source:
        raise ValueError("missing pinned observer window")
    return source.replace("5695", str(FIRST)).replace("5790", str(LAST))

def apply(root, original):
    paths = [
        (root/"snes/snes.c", lambda s: zoo_window(late.regs(s))),
        (root/"snes/snes.h", late.header),
        (root/"snes/interp_bridge.c", late.bridge),
        (root/"beam_frame_driver.c", lambda s: zoo_window(late.scheduler(trace.beam(s)))),
        (original, lambda s: zoo_window(late.original(trace.original(s)))),
    ]
    staged = [(p, fn(p.read_text())) for p, fn in paths]
    for p, content in staged:
        p.write_text(content)

def first_stable_result(directory):
    states = []
    for frame in range(5156, 5174):
        raw = (directory/f"zoo-phase-{frame:05d}.wram.bin").read_bytes()
        if len(raw) != 0x20000:
            raise ValueError("invalid raw WRAM capture")
        states.append(raw[0x9f] == 0xbc and raw[0x313] != 1)
    for i in range(len(states)-3):
        if all(states[i:i+4]):
            return 5156+i
    raise ValueError("no four-frame stable result")

def verify(root):
    import json
    report = json.loads((root/"report.json").read_text())
    if report["name"] != "zoom-zoo" or report["rom_sha256"] != "859ec99fdc25dd9b239d9085bf656e4f49c93a32faa5bb248da83efd68ebd478":
        raise ValueError("wrong source/course")
    phase = report["zoo_terminal_host_phase"]
    first = {side: first_stable_result(root/"phase"/folder)
             for side, folder in (("reference", "ref"), ("native", "native"))}
    for side, frame in first.items():
        if frame != phase["fixed_window_first_stable_circuit_result"][side]["relative_frame"]:
            raise ValueError("raw/report phase disagreement")
    return {"fixed_relative_frames": first, "strict_until": report["comparison"]["terminal_result_guest_frame"], "credit": 0}

if __name__ == "__main__":
    if sys.argv[1] == "patch":
        apply(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "verify":
        import json
        print(json.dumps(verify(Path(sys.argv[2])), indent=2))
    else:
        raise ValueError("unknown mode")
