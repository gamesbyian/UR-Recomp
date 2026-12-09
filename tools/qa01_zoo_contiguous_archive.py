"""Retain bounded Zoo raw frame and persistence evidence, fail closed."""
import json
import shutil
import sys
from pathlib import Path

def copy_required(src, dst, size=None):
    if not src.is_file() or src.is_symlink() or (size is not None and src.stat().st_size != size):
        raise ValueError("missing or invalid required evidence: " + str(src))
    if dst.exists():
        raise ValueError("duplicate evidence: " + str(dst))
    shutil.copyfile(src, dst)

def retain(replay, out, start=0, end=120):
    for side in ("ref", "native"):
        for i in range(start, end+1):
            name=f"qa01-frame-{i:06d}.regs.json"
            copy_required(replay/side/name, out/side/name)
            row=json.loads((out/side/name).read_text())
            if any(type(row.get(k)) is not int or not 0<=row[k]<=65535 for k in ("guest_s","guest_d")):
                raise ValueError("missing observed register: "+name)
        for label in ("unearned","earned"):
            for ext,size in (("sram.bin",8192),("wram.bin",131072)):
                name=f"cold-{label}.{ext}"
                copy_required(replay/side/name,out/side/name,size)
    for name,size in (("host-exit.sram.bin",8192),("host-reloaded.sram.bin",8192),
                      ("host-reloaded.wram.bin",131072),("host-save-exit.txt",None)):
        copy_required(replay/"native"/name,out/"native"/name,size)
    for side in ("original","native"):
        for label in ("unearned","earned"):
            name=f"cold-{side}-{label}.log"
            copy_required(replay/name,out/name)
    shutil.copytree(replay/"qa01-frame-evidence",out/"qa01-frame-evidence")
    from qa01_verify_frame_capture import verify
    root=out/"qa01-frame-evidence"
    result=verify(json.loads((root/"fingerprints.json").read_text()),root/"retained")
    if result["digest_only_equal_frames_not_independently_reopened"] != 0:
        raise ValueError("continuous window has digest-only frames")
    (root/"archive-review.json").write_text(json.dumps(result,indent=2)+"\n")

if __name__=="__main__":
    retain(Path(sys.argv[1]),Path(sys.argv[2]), *map(int, sys.argv[3:]))
