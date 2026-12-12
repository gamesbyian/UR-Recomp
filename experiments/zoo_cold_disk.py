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

def main():
    ap=argparse.ArgumentParser()
    for field in ("work","out","rom","core","native","snesref"):
        ap.add_argument("--"+field,type=Path,required=True)
    args=ap.parse_args()
    selftest()
    args.out.mkdir(parents=True)
    receipt=[]
    real_run=subprocess.run
    def capture(cmd,*a,**kw):
        proc=real_run(cmd,*a,**kw)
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
            cross_boot_disk(args, receipt)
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
