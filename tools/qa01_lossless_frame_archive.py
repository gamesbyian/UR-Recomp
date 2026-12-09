#!/usr/bin/env python3
"""Losslessly pack *all* actual QA01 raw frames; independently reopen each stream.
No memory masking, phase adjustment, or release-credit assertion.
"""
import gzip
import hashlib
import json
import sys
from pathlib import Path

SIZES = {"wram": 131072, "sram": 8192}
GUESTS = ("original", "native")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def delta(data, previous):
    require(len(data) == len(previous), "wrong delta size")
    return (int.from_bytes(data, "little") ^ int.from_bytes(previous, "little")).to_bytes(len(data), "little")

def stream_path(root, guest, kind):
    return root / (guest + "-" + kind + ".xor.gz")

def pack_stream(root, output, members, size):
    previous = bytes(size)
    with gzip.open(output, "wb", compresslevel=6) as out:
        for member in members:
            source = root / member["member"]
            require(source.is_file() and not source.is_symlink(), "missing genuine frame")
            data = source.read_bytes()
            require(len(data) == size and sha(data) == member["sha256"], "bad raw frame")
            out.write(delta(data, previous))
            previous = data

def unpack_stream(path, members, size):
    previous = bytes(size)
    with gzip.open(path, "rb") as inp:
        for member in members:
            change = inp.read(size)
            require(len(change) == size, "truncated delta stream")
            data = delta(change, previous)
            require(sha(data) == member["sha256"], "reconstructed raw hash mismatch")
            previous = data
            yield data
        require(not inp.read(1), "extra delta bytes")

def groups(report):
    cov = report["coverage"]
    start, end = cov["start"], cov["end"]
    require(type(start) is int and type(end) is int and 0 <= start <= end < 20000, "bad interval")
    require(len(report["rows"]) == end-start+1, "incomplete frame rows")
    identity = report["source_identity"]
    require(identity["masked_wram_bytes"] == identity["masked_sram_bytes"] == 0,
            "masked evidence is not admissible")
    require(all(type(identity[g+"_frame_origin"]) is int for g in GUESTS), "invalid frame origins")
    result = {}
    members = report["raw_retained_members"]
    require(len(members) == 4*(end-start+1), "not full raw retention")
    for guest in GUESTS:
        for kind in SIZES:
            rows = sorted((x for x in members if x["guest"] == guest and x["kind"] == kind),
                          key=lambda x: x["relative_frame"])
            require([x["relative_frame"] for x in rows] == list(range(start,end+1)), "missing or duplicate raw frame")
            for x, row in zip(rows, report["rows"]):
                rel = x["relative_frame"]
                require(x["member"] == f"{guest}-relative-{rel:06d}-{kind}.bin"
                        and type(x["actual_host_frame"]) is int
                        and x["actual_host_frame"] == identity[guest+"_frame_origin"] + rel
                        and row["relative_frame"] == rel
                        and x["sha256"] == row["types"][kind][guest+"_sha256"],
                        "raw member not bound to audited row")
            result[guest,kind] = rows
    return result

def verify(report, output):
    g = groups(report)
    first = {"wram_outside_stack_page": None, "sram": None}
    equal = {k:0 for k in SIZES}
    for kind,size in SIZES.items():
        a,b = (unpack_stream(stream_path(output, guest, kind), g[guest,kind],size) for guest in GUESTS)
        for row,left,right in zip(report["rows"],a,b,strict=True):
            relative = row["relative_frame"]
            offsets = [i for i,(x,y) in enumerate(zip(left,right)) if x!=y] if left!=right else []
            require(len(offsets) == row["types"][kind]["unmasked_differing_byte_count"],"raw difference count mismatch")
            equal[kind] += not offsets
            relevant = offsets if kind=="sram" else [i for i in offsets if not 0x100<=i<=0x1ff]
            key = "sram" if kind=="sram" else "wram_outside_stack_page"
            if relevant and first[key] is None:
                first[key] = {"relative_frame":relative,"offset_count":len(relevant),
                              "first_offsets":relevant[:64]}
        # zip(strict=True) exhausts generators, including their EOF validation.
    return {"raw_members_reconstructed":len(report["raw_retained_members"]),
            "equal_pairs":equal,"first_nonstack_or_sram_difference":first,
            "same_instruction_phase_proven":False,"accepted_USA_events":0}

def pack(source, output):
    report = json.loads((source/"fingerprints.json").read_text())
    g = groups(report)
    output.mkdir()
    for (guest,kind), rows in g.items():
        pack_stream(source/"retained",stream_path(output,guest,kind),rows,SIZES[kind])
    result = verify(report,output)
    (output/"fingerprints.json").write_bytes((source/"fingerprints.json").read_bytes())
    (output/"independent-review.json").write_bytes((source/"independent-review.json").read_bytes())
    (output/"metrics.json").write_bytes((source/"metrics.json").read_bytes())
    (output/"lossless-review.json").write_text(json.dumps(result,indent=2)+"\n")

if __name__=="__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--verify":
        root = Path(sys.argv[2])
        print(json.dumps(verify(json.loads((root/"fingerprints.json").read_text()), root), indent=2))
    elif len(sys.argv) == 3:
        pack(Path(sys.argv[1]),Path(sys.argv[2]))
    else:
        raise SystemExit("usage: qa01_lossless_frame_archive.py SOURCE OUTPUT | --verify OUTPUT")
