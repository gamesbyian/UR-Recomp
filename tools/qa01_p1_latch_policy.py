#!/usr/bin/env python3
"""Counterfactual P1 auto-read latch policy on a disposable pinned runner only."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

MARKER = """        case 0:
            return joypad_auto_read_reg(
                (uint16_t)(snes ? snes->input1_currentState : 0), reg);"""
REPLACEMENT = r"""        case 0: {
            uint8_t live = joypad_auto_read_reg(
                (uint16_t)(snes ? snes->input1_currentState : 0), reg);
            uint8_t latched = g_jp.auto_valid ?
                (uint8_t)((reg & 1u) ? (g_jp.auto_word[0] >> 8) :
                                      (g_jp.auto_word[0] & 0xffu)) : 0;
            static int mode = -1, trace = -1;
            static unsigned count;
            if (mode < 0) mode = getenv("UR_QA_P1_LATCHED") != NULL;
            if (trace < 0) trace = getenv("UR_QA_P1_LATCH_TRACE") != NULL;
            if (trace && count++ < 100000)
                fprintf(stderr, "URLATCH f=%d reg=%04X live=%02X latched=%02X valid=%u selected=%02X\n",
                        snes_frame_counter, (unsigned)reg, (unsigned)live,
                        (unsigned)latched, (unsigned)g_jp.auto_valid,
                        (unsigned)(mode ? latched : live));
            else if (trace && count == 100001) fprintf(stderr, "URLATCHOVERFLOW\n");
            return mode ? latched : live;
        }"""
ROW = re.compile(r"URLATCH f=(\d+) reg=(421[89]) live=([0-9A-F]{2}) latched=([0-9A-F]{2}) valid=([01]) selected=([0-9A-F]{2})")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def patch(source):
    require(source.count(MARKER) == 1 and "URLATCH" not in source
            and source.count("#include <string.h>") == 1, "pinned latch anchor absent, ambiguous or already patched")
    return source.replace("#include <string.h>", "#include <string.h>\n#include <stdio.h>\n#include <stdlib.h>\nextern int snes_frame_counter;", 1).replace(MARKER, REPLACEMENT, 1)

def parse(log, latched):
    rows = []
    require("URLATCHOVERFLOW" not in log, "capped latch evidence")
    for line in log.splitlines():
        if not line.startswith("URLATCH"):
            continue
        m = ROW.fullmatch(line)
        require(m is not None, "malformed latch row")
        frame, reg, live, stored, valid, selected = m.groups()
        require(selected == (stored if latched else live), "wrong returned policy")
        rows.append((int(frame), reg, live, stored, int(valid), selected))
    require(rows and {r[1] for r in rows} == {"4218", "4219"}, "missing P1 read coverage")
    require(all(a[0] <= b[0] for a,b in zip(rows,rows[1:])), "nonmonotonic native frame")
    return rows

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(a):
    import probe_original_event_complete as producer
    from controller_input import load_controller_runs
    baseline = a.baseline / "zoom-zoo" / "replay"
    report = json.loads((a.baseline / "producer-report.json").read_text())
    rf, nf = report["reference_entry"], report["native_entry"]
    events = [(r.start,r.duration,r.p1_mask) for r in load_controller_runs(baseline/"ref.input")]
    opts = SimpleNamespace(sram=baseline.parent/"anchored.srm", case="zoom-zoo", native=a.native, rom=a.rom)
    script = baseline/"complete.script"
    a.out.mkdir(exist_ok=True)
    original_log = (baseline/"native.log").read_text()
    original_script = [s for s in original_log.splitlines() if s.startswith("script ")]
    (a.out/"baseline-native-script.log").write_text("\n".join(original_script)+"\n")
    for n in ("ref.input","pinned-baldosa.input","complete.script"):
        (a.out/("baseline-"+n)).write_bytes((baseline/n).read_bytes())
    def hashes(path):
        return {p.name:digest(p) for p in sorted(path.glob("*")) if p.name.endswith((".wram.bin",".sram.bin"))}
    baseline_hashes = hashes(baseline/"native")
    require(len(baseline_hashes)>4, "baseline missing raw state")
    results = {}
    traces = {}
    for mode in ("live","latched"):
        work = a.baseline.parent/("latch-"+mode)
        work.mkdir()
        os.environ["UR_QA_P1_LATCH_TRACE"] = "1"
        if mode == "latched":
            os.environ["UR_QA_P1_LATCHED"] = "1"
        else:
            os.environ.pop("UR_QA_P1_LATCHED",None)
        log = producer.run_pinned_baldosa(work,opts,script,events,nf-rf)
        script_log = [s for s in log.splitlines() if s.startswith("script ")]
        (a.out/(mode+"-script.log")).write_text("\n".join(script_log)+"\n")
        (a.out/(mode+"-reads.log")).write_text("\n".join(s for s in log.splitlines() if s.startswith("URLATCH"))+"\n")
        require((work/"pinned-baldosa.input").read_bytes()==(baseline/"pinned-baldosa.input").read_bytes(), "input changed")
        rows = parse(log,mode=="latched")
        traces[mode] = rows
        raw = hashes(work/"native")
        differences = sorted(k for k in baseline_hashes.keys() | raw.keys() if baseline_hashes.get(k)!=raw.get(k))
        retained = {"race-entered.wram.bin","race-entered.sram.bin","result-stable.wram.bin","result-stable.sram.bin"}
        if differences:
            retained.add(differences[0])
        for name in sorted(retained):
            for prefix,directory in ((mode,work/"native"),("baseline",baseline/"native")):
                p = directory/name
                if p.is_file():
                    (a.out/(prefix+"-"+name)).write_bytes(p.read_bytes())
        mismatches = [r for r in rows if r[2]!=r[3]]
        results[mode] = {"reads":len(rows),"live_latched_differences":len(mismatches),
                         "first_difference":mismatches[0] if mismatches else None,
                         "invalid_latch_reads":sum(not r[4] for r in rows),
                         "script_matches_baseline":script_log==original_script,
                         "raw_differences":differences,"raw_hashes":raw,
                         "result_onset":next((s for s in script_log if "dump result-onset" in s),None)}
    output = {"source_sha":os.environ.get("UR_EXPERIMENT_SOURCE_SHA"),
              "baseline_hashes":baseline_hashes,"modes":results,
              "same_read_stream":traces["live"]==traces["latched"],"usa_course_credit":0}
    (a.out/"latch-policy-report.json").write_text(json.dumps(output,indent=2)+"\n")
    require(results["live"]["script_matches_baseline"] and not results["live"]["raw_differences"],"trace observer changed baseline")
    require(results["latched"]["result_onset"] is not None,"latched policy failed to reach result")
    print(json.dumps({k:v for k,v in output.items() if k!="baseline_hashes"},indent=2))

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--patch",type=Path)
    for n in ("baseline","out","native","rom"):
        p.add_argument("--"+n,type=Path)
    a=p.parse_args()
    if a.patch:
        a.patch.write_text(patch(a.patch.read_text()))
    else:
        run(a)
