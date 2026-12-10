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
    if nat[START] != 0 or len(native) != nat[END] * 4:
        raise ValueError("native map does not bind the complete PCM")
    if len(original) != ref[END] * 4 - ref[START] * 4:
        raise ValueError("original window length mismatch")
    rows = []
    for f in range(START, END):
        a = original[(ref[f]-ref[START])*4:(ref[f+1]-ref[START])*4]
        b = native[nat[f]*4:nat[f+1]*4]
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

def main(root):
    ref = parse_map((root/"rf095-original-map.csv").read_bytes(), START, END)
    nat = parse_map((root/"rf095-native-map.csv").read_bytes(), START, END)
    if list(nat) != list(range(START,END+1)):
        raise ValueError("native map must contain exactly the requested boundaries")
    with wave.open(str(root/"snesref_audio.wav"),"rb") as w:
        if (w.getnchannels(),w.getsampwidth(),w.getcomptype()) != (2,2,"NONE"):
            raise ValueError("original must be uncompressed stereo PCM16")
        if w.getnframes()!=ref[max(ref)]:
            raise ValueError("reference WAV and callback map disagree")
        rate=w.getframerate()
        w.setpos(ref[START]); a=w.readframes(ref[END]-ref[START])
    b=(root/"rf095-native.pcm").read_bytes()
    for path in (root/"reference.log",root/"native.log"):
        if any("QA01RF095" in l and ("FAILED" in l or "INCOMPLETE" in l or "TRUNCATED" in l) for l in path.read_text(errors="replace").splitlines()):
            raise ValueError("capture producer failure in "+str(path))
    rows=compare(ref,nat,a,b)
    result={"source_scope":"original libretro callback versus native post-echo DSP; distinct output stages and clock domains",
            "original_rate":rate,"frame_boundaries":[START,END],"frames":len(rows),
            "original_samples":len(a)//4,"native_samples":len(b)//4,
            "equal_raw_frames":sum(x["equal"] for x in rows),
            "sample_count_equal_frames":sum(x["original"][0]==x["native"][0] for x in rows),
            "first_original_nonzero":next((x["frame"] for x in rows if x["original"][1]),None),
            "first_native_nonzero":next((x["frame"] for x in rows if x["native"][1]),None),
            "original_window_sha256":hashlib.sha256(a).hexdigest(),
            "native_pcm_sha256":hashlib.sha256(b).hexdigest(),
            "waveform_parity_proven":False,"clock_equivalence_proven":False,
            "usa_course_credit":0,"rows":rows}
    print(json.dumps(result))
if __name__=="__main__":
    if sys.argv[1]=="selftest": selftest()
    else: main(Path(sys.argv[1]))
