#!/usr/bin/env python3
"""Full Zoo RF095 sample-map comparison, no resampling or parity promotion."""
import hashlib
import io
import json
import struct
import sys
import wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from qa01_rf095_pcm_pair_compare import parse_map

START, END = 1017, 6457

def compare(ref, nat, original, native):
    if len(native) != (nat[END]-nat[START]) * 4:
        raise ValueError("native map does not bind the complete PCM")
    if len(original) != ref[END] * 4 - ref[START] * 4:
        raise ValueError("original window length mismatch")
    rows = []
    for f in range(START, END):
        a = original[(ref[f]-ref[START])*4:(ref[f+1]-ref[START])*4]
        b = native[(nat[f]-nat[START])*4:(nat[f+1]-nat[START])*4]
        if not a or not b:
            raise ValueError("empty completed frame: " + str(f))
        def describe(x):
            vals = struct.iter_unpack("<hh", x)
            nonzero = sum(bool(l or r) for l,r in vals)
            return [len(x)//4, nonzero, hashlib.sha256(x).hexdigest()]
        rows.append({"frame": f, "original": describe(a), "native": describe(b), "equal": a == b})
    return rows

def selftest():
    ref = {i: i*2 for i in range(START, END+1)}
    nat = {i: (i-START)*2 for i in range(START, END+1)}
    a = bytes((END-START)*8)
    assert all(x["equal"] for x in compare(ref,nat,a,a))
    b = bytearray(a); b[4] = 1
    rows = compare(ref,nat,a,b)
    assert not rows[0]["equal"] and rows[0]["native"][1] == 1
    assert all(x["equal"] for x in rows[1:])
    for bad in (a[:-4],a+b"x"):
        try: compare(ref,nat,a,bad)
        except ValueError: pass
        else: raise AssertionError("invalid length accepted")
    broken=dict(nat);broken[START+1]=0
    try: compare(ref,broken,a,a)
    except ValueError: pass
    else: raise AssertionError("empty frame accepted")
    print("PCM positive, single-sample negative, truncated/extended and empty-frame controls passed")


def strict_map(path):
    import csv
    with path.open(newline="") as f: rows=list(csv.reader(f))
    if not rows or rows[0]!=["frame","samples"]:raise ValueError("bad map header")
    if any(len(row)!=2 or any(not x.isascii() or not x.isdecimal() for x in row) for row in rows[1:]):
        raise ValueError("non-integer map row")
    pairs=[tuple(map(int,row)) for row in rows[1:]]
    if [f for f,n in pairs]!=list(range(START,END+1)):
        raise ValueError("missing, duplicate or reordered boundaries")
    if any(b<=a for (_,a),(_,b) in zip(pairs,pairs[1:])):
        raise ValueError("non-increasing DSP counter")
    return dict(pairs)
def main(root):
    ref=strict_map(root/"stage-original.csv")
    nat=strict_map(root/"stage-native.csv")
    a=(root/"stage-original.pcm").read_bytes()
    b=(root/"stage-native.pcm").read_bytes()
    for path in (root/"reference.log",root/"native.log"):
        if any(("QA01RF095" in l or "UR_STAGE_REF" in l) and any(x in l for x in ("FAILED","INCOMPLETE","TRUNCATED")) for l in path.read_text(errors="replace").splitlines()):
            raise ValueError("capture producer failure in "+str(path))
    rows=compare(ref,nat,a,b)
    result={"source_scope":"original DSP DAC phase 27 after echo/mute before resampler vs native post-echo/mute before output ring/drop; distinct execution clock origins",
            "frame_boundaries":[START,END],"frames":len(rows),
            "original_process_sample_bounds":[ref[START],ref[END]],
            "native_process_sample_bounds":[nat[START],nat[END]],
            "original_samples":len(a)//4,"native_samples":len(b)//4,
            "equal_raw_frames":sum(x["equal"] for x in rows),
            "sample_count_equal_frames":sum(x["original"][0]==x["native"][0] for x in rows),
            "first_original_nonzero":next((x["frame"] for x in rows if x["original"][1]),None),
            "first_native_nonzero":next((x["frame"] for x in rows if x["native"][1]),None),
            "first_difference":next((x for x in rows if not x["equal"]),None),
            "original_pcm_sha256":hashlib.sha256(a).hexdigest(),"native_pcm_sha256":hashlib.sha256(b).hexdigest(),
            "waveform_parity_proven":False,"clock_equivalence_proven":False,"usa_course_credit":0,"rows":rows}
    print(json.dumps(result))
def map_tests():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"map.csv"
        good=["frame,samples"]+[f"{i},{100+2*(i-START)}" for i in range(START,END+1)]
        p.write_text("\n".join(good)+"\n")
        assert strict_map(p)[START]==100
        for bad in (good[:-1],good[:2]+good[1:],good[:2]+[f"{START+1},99"]+good[3:]):
            p.write_text("\n".join(bad)+"\n")
            try:strict_map(p)
            except ValueError:pass
            else:raise AssertionError("invalid map accepted")
    print("DSP sequence map missing/duplicate/regressing controls passed")
if __name__=="__main__":
    if sys.argv[1]=="selftest":selftest();map_tests()
    else:main(Path(sys.argv[1]))
