"""Verify a second actual process reading the first process's unchanged save path."""
import json
from pathlib import Path
import sys
from zoo_cold_raw import battery, require, sha

def review(root):
    native = root / "native"
    r = native / "same-root-restart"
    before = (r / "before.srm").read_bytes()
    after = (r / "after.srm").read_bytes()
    loaded = (r / "race-entered.sram.bin").read_bytes()
    wram = (r / "race-entered.wram.bin").read_bytes()
    require(before == (native / "host-exit.sram.bin").read_bytes(), "not actual first host disk")
    require(before != (root / "movie-seed.srm").read_bytes(), "unearned seed")
    require((r / "exit.txt").read_text().strip() == "0", "second process exit")
    log = (r / "restart.log").read_text()
    require("dump race-entered" in log and "quit" in log, "missing stock route")
    require(len(wram) == 131072 and wram[0x313] == 1, "not in race")
    rows = {k: battery(v, 2510, 0) for k, v in (("before", before), ("loaded", loaded), ("after", after))}
    return {"ranks": rows, "before_after_differing_bytes": sum(a != b for a,b in zip(before,after)),
            "before_loaded_differing_bytes": sum(a != b for a,b in zip(before,loaded)),
            "loaded_wram_sha256": sha(wram), "scope": "same-root Linux clean process restart, not Windows or kill proof",
            "usa_course_credit": 0, "release_gate_credit": 0}

if __name__ == "__main__":
    print(json.dumps(review(Path(sys.argv[1])), indent=2))
