#!/usr/bin/env python3
"""Observe actual reference DSP DAC samples before the resampler; never alter synthesis.
Frame boundaries count completed retro_run calls, not estimated sample rates.
"""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zoo_pcm_compare import compare, START, END, parse_map

DSP = "apu/bapu/dsp/SPC_DSP.cpp"
CORE = "libretro/libretro.cpp"
# Bootstrap applies the pinned snesref debug-export patch before observation.
PINS = ("495f4a6dce5c30fbbfd44e22d597df9b6704e702", "9eb35f083af902a45b33245512dc4add04dd09d3")
DECL = r'''
#include <cstdio>
#include <cstdlib>
#include <cstdint>
/* Observe the original post-mute DAC output immediately before its resampler. */
static int16_t ur_dac_samples[3500000][2];
static unsigned ur_dac_rows[5441], ur_dac_count, ur_dac_frame;
static bool ur_dac_active, ur_dac_enabled;
static void ur_dac_sample(int l, int r) {
    if (!ur_dac_active) return;
    if (ur_dac_count >= 3500000u) std::abort();
    ur_dac_samples[ur_dac_count][0] = (int16_t)l;
    ur_dac_samples[ur_dac_count][1] = (int16_t)r;
    ++ur_dac_count;
}
void ur_dac_completed_frame() {
    ++ur_dac_frame;
    if (ur_dac_frame == 1)
        ur_dac_enabled = std::getenv("SNESREF_PCM_FRAME_MAP") != nullptr;
    if (!ur_dac_enabled || ur_dac_frame < 1017 || ur_dac_frame > 6457) return;
    if (ur_dac_frame == 1017) ur_dac_active = true;
    ur_dac_rows[ur_dac_frame - 1017] = ur_dac_count;
    if (ur_dac_frame != 6457) return;
    ur_dac_active = false;
    FILE *p = std::fopen("original-dsp.pcm", "wbx");
    FILE *m = std::fopen("original-dsp-map.csv", "wx");
    if (!p || !m || !ur_dac_count) std::abort();
    if (std::fwrite(ur_dac_samples, sizeof ur_dac_samples[0], ur_dac_count, p) != ur_dac_count)
        std::abort();
    if (std::fprintf(m, "frame,samples\n") < 0) std::abort();
    for (unsigned i = 0; i < 5441; ++i)
        if (std::fprintf(m, "%u,%u\n", 1017 + i, ur_dac_rows[i]) < 0) std::abort();
    if (std::fclose(p) || std::fclose(m)) std::abort();
}
'''
def blob(b):
    return hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest()

def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("exact observation anchor drift: " + old)
    return text.replace(old, new, 1)

def transform(dsp, core):
    if (blob(dsp.encode()), blob(core.encode())) != PINS:
        raise ValueError(f"original staged source blob pin mismatch: actual={(blob(dsp.encode()), blob(core.encode()))}, expected={PINS}")
    dsp = once(dsp, '#include <string.h>\n', '#include <string.h>\n' + DECL)
    dsp = once(dsp, '\t// Output sample to DAC\n', '\tur_dac_sample(l, r);\n\t// Output sample to DAC\n')
    core = once(core, 'void retro_run()\n{', 'extern void ur_dac_completed_frame();\nvoid retro_run()\n{')
    core = once(core, '    S9xMainLoop();\n}', '    S9xMainLoop();\n    ur_dac_completed_frame();\n}')
    return dsp, core

def patch(root):
    p, q = root / DSP, root / CORE
    old = [x.read_bytes().replace(b"\r\n", b"\n").decode() for x in (p, q)]
    new = transform(*old)
    for bad in ((new[0], old[1]), (old[0], new[1]), (old[0]+"\n", old[1])):
        try:
            transform(*bad)
        except ValueError:
            pass
        else:
            raise AssertionError("wrong source accepted")
    for path, value in zip((p, q), new):
        path.write_bytes(value.encode())
    print("Pinned original DAC and completed retro_run source anchors verified; mutations rejected")

def read(root, name, pcm):
    m = parse_map((root/name).read_bytes(), START, END)
    if list(m) != list(range(START, END+1)) or m[START] != 0:
        raise ValueError("noncanonical complete frame map")
    b = (root/pcm).read_bytes()
    if len(b) != m[END]*4:
        raise ValueError("raw PCM not bound to completed map")
    return m, b

def review(root):
    ref, a = read(root, "original-dsp-map.csv", "original-dsp.pcm")
    nat, b = read(root, "rf095-native-map.csv", "rf095-native.pcm")
    rows = compare(ref,nat,a,b)
    print(json.dumps({
        "scope":"Original DAC before resampler vs native DSP output, completed-frame counts; clock epochs not assumed equal",
        "frames":len(rows), "original_samples":len(a)//4, "native_samples":len(b)//4,
        "original_sha256":hashlib.sha256(a).hexdigest(), "native_sha256":hashlib.sha256(b).hexdigest(),
        "same_count_frames":sum(x["original"][0]==x["native"][0] for x in rows),
        "raw_equal_frames":sum(x["equal"] for x in rows),
        "first_original_activity":next((x["frame"] for x in rows if x["original"][1]), None),
        "first_native_activity":next((x["frame"] for x in rows if x["native"][1]), None),
        "clock_equivalence_proven":False,"usa_course_credit":0,"rows":rows
    }))

def selftest():
    import os
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        cpp=DECL+r'''
int main() {
    for (int i=1;i<=6458;++i) {
        ur_dac_sample(123,-321);
        ur_dac_completed_frame();
    }
}
'''
        (p/"test.cpp").write_text(cpp)
        subprocess.run(["c++","-std=c++11","-Wall","-Wextra","-Werror",str(p/"test.cpp"),"-o",str(p/"test")],check=True)
        env=dict(os.environ)
        env.pop("SNESREF_PCM_FRAME_MAP",None)
        subprocess.run([str(p/"test")],cwd=p,env=env,check=True)
        assert not (p/"original-dsp.pcm").exists()
        env["SNESREF_PCM_FRAME_MAP"]="capture.csv"
        subprocess.run([str(p/"test")],cwd=p,env=env,check=True)
        m,b=read(p,"original-dsp-map.csv","original-dsp.pcm")
        assert m[1017]==0 and m[6457]==5440 and len(b)==5440*4
        assert all(row["equal"] for row in compare(m,m,b,b))
        altered=bytearray(b); altered[0]^=1
        assert sum(not row["equal"] for row in compare(m,m,b,altered))==1
        (p/"original-dsp.pcm").write_bytes(b[:-4])
        try:
            read(p,"original-dsp-map.csv","original-dsp.pcm")
        except ValueError:
            pass
        else:
            raise AssertionError("truncated PCM accepted")
    print("Compiled actual capture helper: disabled, boundary count, single sample mutation and truncated payload controls passed")

if __name__=="__main__":
    if sys.argv[1]=="selftest":
        selftest()
    elif sys.argv[1]=="patch":
        patch(Path(sys.argv[2]))
    elif sys.argv[1]=="compare":
        review(Path(sys.argv[2]))
    else:
        raise ValueError("invalid command")
