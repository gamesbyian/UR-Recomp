"""Retain real Zoo host-save and cold-boot bytes without granting course credit."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import probe_original_event_complete as event
import qa01_cold_result_record as cold

def sha(b):
    return hashlib.sha256(b).hexdigest()

def ranked(raw):
    result = cold.ranked(raw)
    if result["record_checksum_stored"] != result["record_checksum_calculated"]:
        raise ValueError("ranked checksum mismatch")
    return result

def compare(a, b):
    if len(a) != 8192 or len(b) != 8192:
        raise ValueError("not complete 8KiB SRAM")
    return {"equal": a == b, "differences": [[i,x,y] for i,(x,y) in enumerate(zip(a,b)) if x!=y],
            "sha256": [sha(a),sha(b)]}

def selftest():
    a=bytearray(8192)
    a[0x424:0x426]=(2510).to_bytes(2,"little")
    a[0x54e:0x550]=(2510).to_bytes(2,"little")
    assert ranked(a)["crawler_zoo_rank0_value"]==2510
    b=bytearray(a); b[0]=1
    assert ranked(a)==ranked(b) and compare(a,b)["differences"]==[[0,0,1]]
    b[0x424]^=1
    for fn in (lambda: ranked(b),lambda: compare(a,a[:-1])):
        try: fn()
        except ValueError: pass
        else: raise AssertionError("negative control accepted")

def cross_boot_disk(args, receipt):
    """Use exactly the native host-produced disk in both guest implementations.

    A fresh original boot on this seed discriminates disk-state-dependent
    timing from a native-only startup discrepancy. Do not equate equal
    relative checkpoints with equal absolute frame clocks.
    """
    from types import SimpleNamespace
    seed = args.work / "zoom-zoo/replay/native/host-exit.sram.bin"
    raw = seed.read_bytes()
    initial = sha(raw)
    if len(raw) != 8192 or ranked(raw)["crawler_zoo_rank0_value"] != 2510:
        raise ValueError("cross boot requires source-earned host disk")
    out = args.out / "cross-disk"
    out.mkdir()
    cfg = SimpleNamespace(rom=args.rom, core=args.core, native=args.native,
                          snesref=args.snesref, sram=seed)
    script_text = event.stock_crawler_script(2)
    # No added input, only observation at existing milestones and next frames.
    script_text = script_text.replace("until 009F == D7 3600\n",
                                      "until 009F == D7 3600\ndump title\n")
    script_text = script_text.replace("until 009F == 16 1200\n",
                                      "until 009F == 16 1200\ndump course-menu\n")
    if "dump title\n" not in script_text or "dump course-menu\n" not in script_text:
        raise ValueError("stock route checkpoints changed")
    script_text += "wait 1\ndump entry-plus-one\nwait 1\ndump entry-plus-two\nquit\n"
    (out / "route.script").write_text(script_text)
    tags = ("title", "course-menu", "race-entered", "entry-plus-one", "entry-plus-two")
    frames = {}
    for side, folder in (("original", "ref"), ("native", "native")):
        work = args.work / ("cross-disk-" + side)
        work.mkdir()
        script = work / "cross.script"
        script.write_text(script_text)
        before = len(receipt)
        log = (event.engine.run_reference(work, cfg, script, [])
               if side == "original" else event.run_pinned_baldosa(work, cfg, script, [], 0))
        if len(receipt) != before + 1 or receipt[-1]["returncode"] != 0:
            raise ValueError("cross boot failed clean process control")
        (out / (side + ".log")).write_text(log)
        dst = out / side
        dst.mkdir()
        frames[side] = {}
        for tag in tags:
            frames[side][tag] = event.observed_dump_frame(log, tag)
            for ext, size in (("sram.bin", 8192), ("wram.bin", 131072)):
                source = work / folder / (tag + "." + ext)
                data = source.read_bytes()
                if len(data) != size:
                    raise ValueError("incomplete cross boot raw memory")
                (dst / source.name).write_bytes(data)
        entered = (dst / "race-entered.wram.bin").read_bytes()
        if entered[0x313] != 1 or entered[0xce] != 1:
            raise ValueError("cross boot did not reach active Zoo")
        if ranked((dst / "race-entered.sram.bin").read_bytes()) != ranked(raw):
            raise ValueError("cross boot lost source-earned ranked table")
        if sha(seed.read_bytes()) != initial:
            raise ValueError("cross boot mutated source disk")
    rows = []
    for ref_tag in tags:
        for native_tag in tags:
            if ref_tag != native_tag and frames["original"][ref_tag] != frames["native"][native_tag]:
                continue
            row = dict(original_tag=ref_tag, native_tag=native_tag,
                       original_frame=frames["original"][ref_tag],
                       native_frame=frames["native"][native_tag])
            for ext in ("sram.bin", "wram.bin"):
                a = (out / "original" / (ref_tag + "." + ext)).read_bytes()
                b = (out / "native" / (native_tag + "." + ext)).read_bytes()
                row[ext] = dict(equal=a == b, sha256=[sha(a), sha(b)],
                                differences=[[i,x,y] for i,(x,y) in enumerate(zip(a,b)) if x != y])
            rows.append(row)
    (out / "comparison.json").write_text(json.dumps(dict(
        seed_sha256=initial, frames=frames, rows=rows, usa_course_credit=0), indent=2))
    print("Cross-engine host disk boot: " + json.dumps(frames))

def absolute_entry_window(args, receipt):
    """Hold the route and earned disk fixed; compare every absolute frame after A.

    Previous same-disk run proved semantic SRAM equality, but the original
    entered one frame earlier. Locate the FIRST changed guest transition,
    not merely a shifted entry marker. All byte counts include stack.
    """
    from types import SimpleNamespace
    seed = args.work / "zoom-zoo/replay/native/host-exit.sram.bin"
    raw = seed.read_bytes()
    if len(raw) != 8192 or ranked(raw)["crawler_zoo_rank0_value"] != 2510:
        raise ValueError("missing source-earned disk")
    cfg = SimpleNamespace(rom=args.rom, core=args.core, native=args.native,
                          snesref=args.snesref, sram=seed)
    out = args.out / "absolute-entry"
    out.mkdir()
    stock = event.stock_crawler_script(2)
    suffix = "until 0313 == 01 1800\ndump race-entered\n"
    if not stock.endswith(suffix):
        raise ValueError("stock route changed")
    prefix = stock[:-len(suffix)]
    # Prior clean processes both complete the final A press at f807.
    # Replace only the input-free wait; verify every actual dump label.
    frames = range(807, 1019)
    route = prefix + "".join(("wait 1\n" if i != 807 else "") +
                             f"dump f{i}\n" for i in frames) + "quit\n"
    (out / "route.script").write_text(route)
    roots = {}
    for side, folder in (("original", "ref"), ("native", "native")):
        work = args.work / ("absolute-entry-" + side)
        work.mkdir()
        script = work / "absolute.script"
        script.write_text(route)
        before = len(receipt)
        log = (event.engine.run_reference(work, cfg, script, [])
               if side == "original" else event.run_pinned_baldosa(work, cfg, script, [], 0))
        if len(receipt) != before + 1 or receipt[-1]["returncode"] != 0:
            raise ValueError("absolute entry process failed")
        (out / (side + ".log")).write_text(log)
        roots[side] = work / folder
        for i in frames:
            if event.observed_dump_frame(log, f"f{i}") != i:
                raise ValueError("absolute frame not actually observed")
        if seed.read_bytes() != raw:
            raise ValueError("source disk changed")
    def load(side, frame, ext):
        b = (roots[side] / f"f{frame}.{ext}.bin").read_bytes()
        if len(b) != (8192 if ext == "sram" else 131072):
            raise ValueError("truncated raw state")
        return b
    rows = []
    first = {}
    previous = {}
    keep = {807, 808, 809, *range(980, 1019)}
    for i in frames:
        row = {"frame": i}
        for ext in ("sram", "wram"):
            pair = [load(side, i, ext) for side in ("original", "native")]
            a,b = pair
            diff = [k for k,(x,y) in enumerate(zip(a,b)) if x != y]
            row[ext] = {"sha256": [sha(a),sha(b)], "different_bytes":len(diff)}
            if diff and ext not in first:
                first[ext] = i
                keep.update(range(max(807,i-1),min(1019,i+2)))
            if ext == "wram":
                # Stack differences are retained in the full census. This
                # additional classification only helps locate game-state
                # onset, never masks a byte for qualification.
                nonstack = [k for k in diff if not 0x100 <= k < 0x200]
                row[ext]["outside_stack_differences"] = len(nonstack)
                if nonstack and "wram_outside_stack" not in first:
                    first["wram_outside_stack"] = i
                    keep.update(range(max(807,i-1),min(1019,i+2)))
                offsets = (0x9f,0xce,0x313,0x2000,0x2004)
            else:
                offsets = (0x10b1,)
            values = [[v[k] for k in offsets] for v in pair]
            row[ext]["offsets"] = offsets
            row[ext]["values"] = values
            if ext in previous and values != previous[ext]:
                keep.update(range(max(807,i-1),min(1019,i+2)))
            previous[ext] = values
        rows.append(row)
    # Retain all first-event and final-window bytes, and report full
    # unmasked counts/hashes across the entire absolute interval.
    for side in roots:
        dst = out / side
        dst.mkdir()
        for i in sorted(keep):
            for ext in ("sram","wram"):
                (dst / f"f{i}.{ext}.bin").write_bytes(load(side,i,ext))
    entries = {}
    for n,side in enumerate(("original","native")):
        entries[side] = next((r["frame"] for r in rows if
                              r["wram"]["values"][n][1:3] == [1,1]), None)
    if entries["original"] != 1014 or entries["native"] is None:
        raise ValueError(f"same-disk phase not reproduced: {entries}")
    (out / "comparison.json").write_text(json.dumps(dict(
        seed_sha256=sha(raw), entries=entries, first=first,
        retained_frames=sorted(keep), rows=rows, usa_course_credit=0),indent=2))
    # Require trace activation on both engines and compare raw snapshots with
    # the independently adjudicated uninstrumented run; no host-label inference.
    import re
    original=[l for l in (out/"original.log").read_text().splitlines() if l.startswith("ZOO_ENTRY_WRITE ")]
    native=(args.out/"native-entry-writers.log").read_text().splitlines()
    if not original or not native or len(native)>=200000 or len(original)>=200000:
        raise ValueError("missing or truncated targeted writer trace")
    (out/"original-entry-writers.log").write_text("\n".join(original)+"\n")
    # Require actual timing payload on both sides and clear/set handshake activation.
    for line in original:
        if not re.search(r" nmitimen=[0-9A-F]{2} rdnmi_raw=[0-9A-F]{2}$",line):
            raise ValueError("original timing payload missing")
    for line in native:
        if not re.search(r" v=\d+ h=\d+ cpu=\d+ beam=\d+ enabled=[01] vblank=[01] rdnmi=[01] innmi=[01]$",line):
            raise ValueError("native timing payload missing")
    for value in ("00","FF"):
        if not any("addr=000057 value=00"+value in l for l in original):
            raise ValueError("original handshake write missing: "+value)
        if not any("00:0057="+value+" w1" in l for l in native):
            raise ValueError("native handshake write missing: "+value)

    # These complete WRAM hashes are from exact-source run49043549629.
    known={
        812:["0548e3f411b08e0bbe6affa662f0c413cc02611606d2407bb64b4bed65cb94ae","39f37e9eb93089c9963e7dc1b3ce7bea4d067823cac900387cdd4d11773c1928"],
        841:["ab310e0b712375dd0987a9bdd930072a724e6fb0d6cc9b2930729b7d77ce569f","68d6e56667d750d5f47eb3b4bb19da08a8d5627c6459278eb04740c01fd302e2"],
        1013:["dc58f7f0910b6549d9260480d21132c8e747c8015b873249b7c74e73849e2bef","2218596125931a7fc5f80b03705159daaed109d666df58c53ad4e8ea29769a3c"],
        1014:["f0a039eff1d1061276251fbf7f1d08e9f8c600ffea5f358aa0f49fb55fa0f143","f20b25ce50ee4c4b631612c2ef1b2cd96021c8d5d7a888e443018325d9f79a78"]
    }
    if sha(raw)!="96183a040bd94e8a5540c276ab40a2cf7599fa56a029ee9247e39a611ddcb96b":
        raise ValueError("source-earned seed differs from baseline")
    for f,expected in known.items():
        if rows[f-807]["wram"]["sha256"][0]!=expected[0]:
            raise ValueError(f"original control changed baseline WRAM at {f}")
    (out/"writer-receipt.json").write_text(json.dumps(dict(
        original_rows=len(original),native_rows=len(native),baseline_run=49043549629,
        baseline_wram_frames=sorted(known),qualification="BB10 duplicate pointer treatment, same-disk original control, pending independent adjudication",
        usa_course_credit=0),indent=2))
    print("Absolute entry first differences:",first,"entries:",entries)


def main():
    ap=argparse.ArgumentParser()
    for field in ("work","out","rom","core","native","snesref","candidate"):
        ap.add_argument("--"+field,type=Path,required=True)
    args=ap.parse_args()
    selftest()
    args.out.mkdir(parents=True)
    receipt=[]
    real_run=subprocess.run
    def capture(cmd,*a,**kw):
        # Apply the opt-in only to the actual same-earned-disk observation pair.
        cwd=kw.get("cwd")
        if cwd and Path(cwd).name in ("absolute-entry-original","absolute-entry-native"):
            env=dict(kw.get("env") or {})
            if Path(cwd).name.endswith("original"):
                env["UR_ZOO_ENTRY_WRITERS"]="1"
            else:
                env["SNESRECOMP_WLOG_ADDR"]="0056:4200:"+str(Path(cwd)/"entry-writers.log")
                env["SNESRECOMP_WLOG_ADDR_CAP"]="200000"
                env.pop("SNESRECOMP_WLOG_STATE",None)
                env.pop("SNESRECOMP_WLOG_ADDR_HALT",None)
            kw["env"]=env
        proc=real_run(cmd,*a,**kw)
        if cwd and Path(cwd).name=="absolute-entry-native":
            path=Path(cwd)/"entry-writers.log"
            if not path.is_file():
                raise ValueError("native target write recorder missing")
            shutil.copyfile(path,args.out/"native-entry-writers.log")
        cwd=kw.get("cwd")
        if cwd and isinstance(cmd,list) and (str(cmd[0])==str(args.snesref) or cmd[0]=="xvfb-run"):
            folder=Path(cwd)
            row=dict(cwd=str(folder.relative_to(args.work)),returncode=proc.returncode,
                     engine="original" if str(cmd[0])==str(args.snesref) else "native",
                     executable_sha256=sha((args.snesref if str(cmd[0])==str(args.snesref) else args.native).read_bytes()))
            receipt.append(row)
            tag=str(len(receipt))+"-"+folder.name+"-"+row["engine"]
            (args.out/(tag+".log")).write_text(proc.stdout+proc.stderr)
            (args.out/"process-receipts.json").write_text(json.dumps(receipt,indent=2))
        return proc
    subprocess.run=capture
    try:
        status=event.main(["--case","zoom-zoo","--native-backend","pinned-baldosa",
            "--source-followthrough","--zoo-next-bowl","--rom",str(args.rom),
            "--core",str(args.core),"--native",str(args.native),"--snesref",str(args.snesref),
            "--work-dir",str(args.work),"--json-out",str(args.out/"producer.json")])
        if status == 0:
            control = args.native
            args.native = args.candidate
            try:
                absolute_entry_window(args, receipt)
            finally:
                args.native = control
    finally:
        subprocess.run=real_run
        root=args.work/"zoom-zoo"
        replay=root/"replay"
        # Copy only explicit SRAM/WRAM observations, source input scripts and receipts.
        for folder in ("ref","native"):
            dst=args.out/folder
            dst.mkdir(exist_ok=True)
            src=replay/folder
            for name in ("race-entered","original-follow-32","original-follow-72",
                         "cold-earned","cold-unearned","host-exit","host-reloaded"):
                for ext in ("sram.bin","wram.bin"):
                    f=src/(name+"."+ext)
                    if f.is_file(): shutil.copyfile(f,dst/f.name)
            f=src/"host-save-exit.txt"
            if f.is_file(): shutil.copyfile(f,dst/f.name)
        for name in ("complete.script","reference.log","native.log","ref.input","pinned-baldosa.input"):
            f=replay/name
            if f.is_file(): shutil.copyfile(f,args.out/name)
    report=json.loads((args.out/"producer.json").read_text())
    result={"producer_exit":status,"processes":receipt,
            "identity":{k:report[k] for k in ("rom_sha256","original_movie_sha256",
               "original_movie_window_sha256","source_sram_sha256","native_executable_sha256",
               "reference_core_sha256","input_sha256")},
            "comparisons":{},"release_complete_usa_event_credit":0,
            "windows_shipping_or_hard_kill_proven":False}
    for side in ("ref","native"):
        d=args.out/side
        raw=lambda name:(d/(name+".sram.bin")).read_bytes()
        for label,seed in (("earned","original-follow-32"),("unearned","race-entered")):
            a,b=raw(seed),raw("cold-"+label)
            r=compare(a,b);r["ranked_tables_equal"]=ranked(a)==ranked(b)
            result["comparisons"][side+"-"+label]=r
    d=args.out/"native"
    raw=lambda name:(d/(name+".sram.bin")).read_bytes()
    if (d/"host-exit.sram.bin").is_file() and (d/"host-reloaded.sram.bin").is_file():
        for a,b in (("original-follow-32","host-exit"),("host-exit","host-reloaded")):
            x,y=raw(a),raw(b);r=compare(x,y);r["ranked_tables_equal"]=ranked(x)==ranked(y)
            result["comparisons"][a+"-to-"+b]=r
    (args.out/"raw-disk-cold-comparison.json").write_text(json.dumps(result,indent=2))
    host=report.get("zoo_host_save") or {}
    if not host.get("host_disk_persistence_proven") or not (report.get("zoo_cold_record") or {}).get("guest_reload_passed"):
        raise ValueError("actual host disk or earned/unearned cold reload failed")
    if len(result["comparisons"])!=6 or not all(r["ranked_tables_equal"] for r in result["comparisons"].values()):
        raise ValueError("full ranked table preservation missing")
    if not receipt or any(r["returncode"]!=0 for r in receipt):
        raise ValueError("guest process did not exit cleanly")
    print("Source-earned Zoo Linux host save and fresh guest reload verified; no shipping or course credit")

if __name__=="__main__":
    main()
