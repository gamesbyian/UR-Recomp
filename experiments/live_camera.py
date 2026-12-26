"""Experiment-only live source-OBJ camera/visibility census, no gate credit."""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from baldosa_native_first_racer_probe import run_game, verify_creation, verify_boot_sram
from baldosa_native_second_racer_probe import require_p2_creation
from baldosa_windows_native_pause_route import USA_SHA256
from run_baldosa_keyboard_pad_join_acceptance import QUIET, verify_five_destination_pad_post_result
from run_baldosa_packaged_j20 import snapshot, immutable, read_checkpoint, records_freeze
from check_qa11_native_obj_palette_projection import projection

def sha(data):
    return hashlib.sha256(data).hexdigest()

def bound_samples(record, trace):
    def checksum(data, offset):
        body, tail = data.rsplit(b"checksum ", 1)
        for byte in body:
            offset = ((offset ^ byte) * 1099511628211) & 0xffffffffffffffff
        assert tail.strip() == ("%016x" % offset).encode()
        return tail.strip()
    binding = checksum(record, 14695981039346656037)
    checksum(trace, 1469598103934665603)
    assert trace.splitlines()[1] == b"run_checksum " + binding
    rows = [tuple(map(int, x.split()[1:])) for x in trace.splitlines() if x.startswith(b"sample ")]
    assert rows and all(len(x) == 15 for x in rows)
    assert [x[0] for x in rows] == list(range(len(rows)))
    return rows, binding.decode()

def contexts(log, tag):
    result = {}
    for frame, vals in re.findall(r"(?m)^UR_FIDELITY_CAMERA "+tag+r" frame=(\d+) context=([\d,]+)$",log):
        key = int(frame)
        value = tuple(map(int, vals.split(",")))
        assert len(value) == 7
        if tag == "observe":
            assert key not in result or result[key] == value
        result.setdefault(key, []).append(value) if tag == "draw" else result.update({key:value})
    return result

def projected(sample, context):
    # Independent existing Python projection oracle, not the renderer's result.
    w = bytearray(0x10000)
    for address, word in zip((0x411,0x415,0x419,0x41d,0x3ed,0x421,0x423,0xd49),
                             (*sample[1:3],*context[:6])):
        w[address:address+2] = word.to_bytes(2,"little")
    w[0xddb] = context[6]
    return projection(w)

def run(a, report):
    assert sha(a.rom.read_bytes()) == USA_SHA256
    a.work.mkdir()
    user = a.work / "seed-user"
    user.mkdir()
    os.environ.update(SNESRECOMP_UR_BACKGROUND_PAD_INPUT="1",
                      UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS="1",
                      UR_BALDOSA_QA_GHOST_SWITCHER="1",
                      UR_FIDELITY_LIVE_CAMERA="1")
    route = "turbo on\nwait 14000\nquit\n"
    def play(name, root, mode, script, extra=None):
        extra = extra or {}
        old = {k:os.environ.get(k) for k in extra}
        os.environ.update(extra)
        work = a.work / name
        try:
            log = run_game(a.exe,a.rom,root,work,mode,script,"x11",240)
            report["completed"].append(name)
            return log
        finally:
            for k,v in old.items():
                if v is None: os.environ.pop(k,None)
                else: os.environ[k]=v
            p = work / "log.txt"
            if p.is_file():
                lines = p.read_text(encoding="utf-8").splitlines()
                report["markers"][name] = [x for x in lines if
                    ("UR_BALDOSA_SOURCE_GHOST selected=" in x or
                     "UR_BALDOSA_SOURCE_GHOST binding=" in x or
                     "UR_BALDOSA_NATIVE_RESULT observed=" in x or
                     "UR_BALDOSA_NATIVE_RUN CAPTURED=" in x or
                     "UR_BALDOSA_NATIVE_GHOST saved=" in x or
                     "UR_QA11_GHOST_INPUT" in x or "UR_QA11_SWITCHER" in x or
                     "UR_BALDOSA_NATIVE_TOUR" in x or "UR_BALDOSA_MODERN_PAD_RACE" in x)][:100]
    def choose(name,root,steps,expected):
        log = play(name,root,"12",QUIET,{"UR_BALDOSA_QA_GHOST_OPTIONS_STEPS":str(steps)})
        marker = (r"options_adjusted row=GHOST .*status=SAVED .*ghost=" if steps else
                  r"options_opened .*ghost=")
        assert re.search(marker+str(expected)+r"\b",log), name
    verify_creation(play("create-mike",user,"4",QUIET))
    require_p2_creation(play("create-andrew",user,"5",QUIET))
    choose("select-previous",user,1,1)
    choose("cold-previous",user,0,1)
    # Keep the actual pre-race authority, including the real profile identity.
    # Current main now protects persisted tour continuations; a second Play
    # from a Switcher-first career was refused before guest admission in
    # attempt 1. For this ghost-only diagnostic, isolate the archive from
    # that separate tour state using a disposable, identical pre-race clone.
    # Do not edit the typed profile, SRAM, or the production admission guard.
    choose("baseline-cold",user,0,1)
    old = snapshot(user)
    baseline = a.work / "pre-race-user"
    shutil.copytree(user,baseline)
    assert snapshot(baseline)==old
    seedlog = play("earn-seed",user,"32",route)
    verify_five_destination_pad_post_result(seedlog,course="course:04")
    records_freeze(seedlog,2)
    assert "UR_BALDOSA_SOURCE_GHOST selected=0 course=4" in seedlog
    assert "UR_FIDELITY_DRAW " not in seedlog
    earned = snapshot(user)
    runs = [k for k in set(earned)-set(old) if k.startswith("runs/mike/") and k.endswith(".urrun")]
    assert len(runs)==1 and set(earned)-set(old)=={runs[0],runs[0]+".urghost"}
    path = runs[0]
    record = (user/path).read_bytes()
    trace = (user/(path+".urghost")).read_bytes()
    samples,binding = bound_samples(record,trace)
    historical = contexts(seedlog,"observe")
    assert len(historical) >= len(samples)-2
    report["source"] = {"samples":len(samples),"record_sha256":sha(record),
                        "trace_sha256":sha(trace),"binding":binding,
                        "observed_camera_frames":len(historical)}
    assert snapshot(baseline)==old
    # Import only the two genuinely earned, checksum-bound immutable archive
    # files into the disposable clone. Keep the original earned career intact.
    for rel in (path,path+".urghost"):
        dest=baseline/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        assert not dest.exists()
        shutil.copy2(user/rel,dest)
    normalized=snapshot(baseline)
    assert normalized=={**old,path:earned[path],path+".urghost":earned[path+".urghost"]}
    assert snapshot(user)==earned
    boot=read_checkpoint(baseline,"mike")
    choose("normalize-cold",baseline,0,1)
    assert snapshot(baseline)==normalized and read_checkpoint(baseline,"mike")==boot
    report["fixture"]={"kind":"pre-race-profile-clone-plus-real-earned-archive",
                       "career_untouched":True,"archive_bound":True,
                       "boot_sram_sha256":sha(boot),
                       "scope":"isolated ghost behavior, not earned-career continuation"}
    results={}
    for name in ("off","previous"):
        root=a.work/(name+"-user")
        shutil.copytree(baseline,root)
        if name=="off": choose("off-choose",root,2,0)
        choose(name+"-cold",root,0,0 if name=="off" else 1)
        assert read_checkpoint(root,"mike")==boot
        assert all(snapshot(root).get(k)==v for k,v in immutable(normalized,"mike").items())
        log=play(name,root,"32",route,{"UR_BALDOSA_QA_GHOST_SLOW_START":"1"})
        verify_boot_sram(log,boot,profile="mike")
        verify_five_destination_pad_post_result(log,course="course:04")
        records_freeze(log,2)
        assert "UR_QA11_GHOST_INPUT slow_start elapsed=0 right=0" in log
        assert "UR_QA11_GHOST_INPUT slow_start elapsed=180 right=1" in log
        end=snapshot(root)
        assert end[path]==earned[path] and end[path+".urghost"]==earned[path+".urghost"]
        new=[k for k in set(end)-set(normalized) if k.startswith("runs/mike/") and k.endswith(".urrun")]
        assert len(new)==1
        rec=(root/new[0]).read_bytes()
        traj=(root/(new[0]+".urghost")).read_bytes()
        live_samples,live_binding=bound_samples(rec,traj)
        assert live_binding != binding and rec != record
        ctx=contexts(log,"observe")
        report[name]={"record_sha256":sha(rec),"trace_sha256":sha(traj),
                      "samples":len(live_samples),"observed_camera_frames":len(ctx),
                      "raw_sram_sha256":sha(read_checkpoint(root,"mike"))}
        results[name]=(log,rec,traj,ctx,read_checkpoint(root,"mike"))
    off,on=results["off"],results["previous"]
    assert off[1:]==on[1:], "live record, trace, camera or raw SRAM changed with ghost"
    assert "UR_BALDOSA_SOURCE_GHOST selected=" not in off[0]
    assert "UR_FIDELITY_DRAW " not in off[0]
    assert "UR_BALDOSA_SOURCE_GHOST selected=1 course=4" in on[0]
    assert "UR_BALDOSA_SOURCE_GHOST binding="+binding+" kind=previous" in on[0]
    report["paired_gameplay_exact"]=True
    draw_ctx=contexts(on[0],"draw")
    indices=collections.Counter()
    counts=collections.Counter()
    unique=collections.defaultdict(set)
    changed=0
    distinct_camera=set()
    discriminating=set()
    witnesses=[]
    for frame, reason, x,y, rgb in re.findall(r"(?m)^UR_FIDELITY_DRAW frame=(\d+) reason=(\w+) x=(-?\d+) y=(-?\d+) changed=(\d+)$",on[0]):
        f,x,y,rgb=map(int,(frame,x,y,rgb))
        ctx=draw_ctx[f][indices[f]]
        indices[f]+=1
        counts[reason]+=1
        unique[reason].add(f)
        if reason not in ("drawn","empty"): assert rgb==0
        if f==0:
            assert reason=="first"; continue
        if f>=len(samples):
            assert reason=="missing"; continue
        now,prev=samples[f],samples[f-1]
        expected=projected(now,ctx)
        supported=now[6]&15==6 and (prev[11],prev[13]) in ((0,0),(0,1),(2,1))
        if now[6]&15!=6: assert reason=="attribute"
        elif not supported: assert reason=="pose"
        elif expected is None: assert reason=="culled"
        else:
            assert reason in ("drawn","empty","palette","unresolved")
            assert (x,y)==expected
        if reason=="drawn" and rgb:
            changed+=rgb
            if f in historical and historical[f]!=ctx:
                distinct_camera.add(f)
                prior=projected(now,historical[f])
                if prior!=expected:
                    discriminating.add(f)
                    if len(witnesses)<12:
                        witnesses.append({"frame":f,"actual_xy":[x,y],"source_camera_xy":prior,
                                          "live_context":ctx,"historical_context":historical[f],
                                          "rgb_changed":rgb})
    # Palette refusal is visually relevant only if nontransparent source
    # pixels actually intersect the viewport. Never substitute a guessed palette.
    palette_rows = collections.defaultdict(collections.deque)
    for f, ready, opaque, display in re.findall(
        r"(?m)^UR_FIDELITY_PALETTE frame=(\d+) ready=([01]) opaque_in_view=(\d+) inidisp=(-?\d+)$", on[0]):
        palette_rows[int(f)].append((int(ready),int(opaque),int(display)))
    audit_rows = []
    for f, reason, x, y, rgb in re.findall(
        r"(?m)^UR_FIDELITY_DRAW frame=(\d+) reason=(\w+) x=(-?\d+) y=(-?\d+) changed=(\d+)$",on[0]):
        f,x,y,rgb=map(int,(f,x,y,rgb))
        opaque=None
        display=None
        if reason in ("drawn","empty","palette"):
            ready,opaque,display=palette_rows[f].popleft()
            assert -1 <= display <= 255
            assert bool(ready) == (display >= 0 and not (display & 128) and bool(display & 15))
            assert ready == (reason!="palette")
            assert 0 <= opaque <= 4096
            if reason=="empty": assert opaque==0
            if reason=="drawn": assert opaque>0 and rgb<=opaque
        audit_rows.append({"frame":f,"reason":reason,"xy":[x,y],
                           "opaque_in_view":opaque,"rgb_changed":rgb,"inidisp":display})
    assert all(not q for q in palette_rows.values())
    dim_draws = [row for row in audit_rows if row["inidisp"] is not None
                 and 0 < (row["inidisp"] & 15) < 15 and not row["inidisp"] & 128]
    report["dim_draws"] = dim_draws
    assert any(row["frame"] == 23 and row["inidisp"] == 9
               and row["reason"] == "drawn" and row["rgb_changed"] > 0
               for row in dim_draws), "Previously suppressed dim frame not visibly composited"
    refused=[(i,row) for i,row in enumerate(audit_rows) if row["reason"]=="palette"]
    in_view=[row for _,row in refused if row["opaque_in_view"]]
    report["palette_visibility"]={
        "refusal_display_classes":dict(collections.Counter(
            "missing_ppu" if row["inidisp"] < 0 else
            "forced_blank" if row["inidisp"] & 128 else
            "zero_brightness" if not row["inidisp"] & 15 else
            "nonzero_dim" for row in in_view)),
        "refusal_draw_calls":len(refused),
        "refusal_unique_frames":len({row["frame"] for _,row in refused}),
        "in_view_refusal_draw_calls":len(in_view),
        "in_view_refusal_unique_frames":len({row["frame"] for row in in_view}),
        "witnesses":[{"refusal":row,
                      "previous_sampled_draw":audit_rows[i-1] if i else None,
                      "next_sampled_draw":audit_rows[i+1] if i+1<len(audit_rows) else None}
                     for i,row in refused[:64]],
        "scope":"turbo sampled renderer calls; no claim of continuous presentation or correct missing palette"}
    assert all(indices[f]==len(rows) for f,rows in draw_ctx.items())
    report.update(draw_calls=dict(counts),unique_draw_frames={k:len(v) for k,v in unique.items()},
                  total_changed_rgb_pixels=changed,drawn_with_different_camera=len(distinct_camera),
                  drawn_discriminating_historical_projection=len(discriminating),witnesses=witnesses)
    assert counts["drawn"] and changed and discriminating, "No discriminating actual live-camera draw"
    assert counts["culled"], "No actual live-camera culling witness"
    report["passed"]=True

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    for name in ("exe","rom","work","receipt"):
        ap.add_argument("--"+name,type=Path,required=True)
    a=ap.parse_args()
    report={"scope":"actual-native-aot-linux-switcher-distinct-live-camera",
            "release_gate_credit":0,"passed":False,"completed":[],"markers":{}}
    try:
        run(a,report)
    finally:
        a.receipt.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
