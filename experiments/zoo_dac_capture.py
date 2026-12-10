#!/usr/bin/env python3
"""Bounded original DAC tap before resampling; capture completed retro_run frames."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

START, END = 1017, 1033
DECL = r'''
#include <stdint.h>
#include <stdlib.h>
static unsigned ur_dac_frame, ur_dac_count;
static unsigned ur_dac_map[17];
static int16_t ur_dac_pcm[12000][2];
static bool ur_dac_enabled, ur_dac_failed;
namespace SNES {
void ur_dac_tap(int l, int r) {
    if (!ur_dac_enabled || ur_dac_frame < 1017 || ur_dac_frame >= 1033 || ur_dac_failed)
        return;
    if (ur_dac_count >= 12000) { ur_dac_failed=true; return; }
    ur_dac_pcm[ur_dac_count][0]=(int16_t)l;
    ur_dac_pcm[ur_dac_count][1]=(int16_t)r;
    ++ur_dac_count;
}
}
static void ur_dac_boundary() {
    ++ur_dac_frame;
    if (ur_dac_frame==1017) {
        const char *p=getenv("UR_QA01_DAC_PCM");
        ur_dac_enabled=p && *p;
    }
    if (!ur_dac_enabled || ur_dac_frame<1017 || ur_dac_frame>1033) return;
    ur_dac_map[ur_dac_frame-1017]=ur_dac_count;
    if (ur_dac_frame!=1033 || ur_dac_failed) return;
    const char *map=getenv("UR_QA01_DAC_MAP");
    if (!map || !*map) return;
    FILE *pcm=fopen(getenv("UR_QA01_DAC_PCM"),"wbx");
    FILE *m=fopen(map,"wx");
    if (!pcm || !m) { if(pcm) fclose(pcm); if(m) fclose(m); return; }
    bool ok=fwrite(ur_dac_pcm,sizeof ur_dac_pcm[0],ur_dac_count,pcm)==ur_dac_count;
    if(fprintf(m,"frame,samples\n")<0) ok=false;
    for(unsigned i=0;i<17;++i)
        if(fprintf(m,"%u,%u\n",1017+i,ur_dac_map[i])<0) ok=false;
    if(fclose(pcm)!=0) ok=false;
    if(fclose(m)!=0) ok=false;
    if(!ok) fprintf(stderr,"QA01DAC_WRITE_FAILED\n");
}
'''
def once(s,a,b):
    if s.count(a)!=1: raise ValueError("pinned anchor drift: "+a)
    return s.replace(a,b,1)

def patch(root):
    dsp=root/"apu/bapu/dsp/SPC_DSP.cpp"
    lib=root/"libretro/libretro.cpp"
    a,b=dsp.read_text(),lib.read_text()
    if "ur_dac_tap" in a or "ur_dac_tap" in b: raise ValueError("already patched")
    a=once(a,"ECHO_CLOCK( 27 )","extern void ur_dac_tap(int, int);\nECHO_CLOCK( 27 )")
    a=once(a,"\t// Output sample to DAC\n","\tur_dac_tap(l, r);\n\t// Output sample to DAC\n")
    b=once(b,"void retro_run()\n{",DECL+"\nvoid retro_run()\n{")
    b=once(b,"    S9xMainLoop();\n}","    S9xMainLoop();\n    ur_dac_boundary();\n}")
    dsp.write_text(a)
    lib.write_text(b)

def mapping(path, start, end, exact=False):
    with path.open(newline="") as f:
        reader=csv.reader(f)
        if next(reader)!=["frame","samples"]: raise ValueError("map header")
        rows=[tuple(map(int,r)) for r in reader]
    if not rows or any(b[0]!=a[0]+1 or b[1]<=a[1] for a,b in zip(rows,rows[1:])):
        raise ValueError("noncontiguous or empty map")
    if exact and (rows[0]!=(start,0) or rows[-1][0]!=end): raise ValueError("unexpected bounds")
    d=dict(rows)
    if start not in d or end not in d: raise ValueError("missing bounds")
    return d

def describe(data, m, base):
    import struct
    start=m[START]-base
    end=m[END]-base
    if start<0 or end*4>len(data) or len(data)%4: raise ValueError("map outside PCM")
    pcm=data[start*4:end*4]
    first=next(((i,l,r) for i,(l,r) in enumerate(struct.iter_unpack("<hh",pcm)) if l or r),None)
    return {"samples":len(pcm)//4,"sha256":hashlib.sha256(pcm).hexdigest(),
            "first_nonzero_index_lr":first,
            "counts":[m[f+1]-m[f] for f in range(START,END)]}

def compare(root):
    raw=mapping(root/"rf095-original-dac-map.csv",START,END,True)
    cb=mapping(root/"rf095-original-map.csv",START,END)
    native=mapping(root/"rf095-native-map.csv",START,END)
    a=(root/"rf095-original-dac.pcm").read_bytes()
    n=(root/"rf095-native.pcm").read_bytes()
    if len(a)!=raw[END]*4 or len(n)!=native[max(native)]*4:
        raise ValueError("raw population mismatch")
    with wave.open(str(root/"snesref_audio.wav"),"rb") as w:
        if (w.getnchannels(),w.getsampwidth(),w.getnframes())!=(2,2,cb[max(cb)]):
            raise ValueError("callback format or map mismatch")
        w.setpos(cb[START]); b=w.readframes(cb[END]-cb[START])
    logs=(root/"native.log").read_text(errors="replace").splitlines()
    onset=[l for l in logs if l.startswith("QA01DAC_NATIVE_ONSET ")]
    if len(onset)!=1: raise ValueError("native onset metadata missing or duplicated")
    print(json.dumps({"original_dac":describe(a,raw,0),
                      "original_callback":describe(b,cb,cb[START]),
                      "native_dac":describe(n,native,0),"native_onset":onset[0],
                      "clock_equivalence_proven":False,"usa_course_credit":0}))

def selftest():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        fixture="#include <stdio.h>\n"+DECL+r'''
int main() {
    for(unsigned f=0;f<1035;f++) {
        for(unsigned i=0;i<534;i++) SNES::ur_dac_tap(f==1018 && i==1 ? -7 : 0,0);
        ur_dac_boundary();
    }
}
'''
        (root/"fixture.cpp").write_text(fixture)
        subprocess.run(["c++","-std=c++17","-Wall","-Wextra","-Werror","-fsanitize=undefined",str(root/"fixture.cpp"),"-o",str(root/"fixture")],check=True)
        env=dict(os.environ,UR_QA01_DAC_PCM=str(root/"p"),UR_QA01_DAC_MAP=str(root/"m"))
        subprocess.run([str(root/"fixture")],env=env,check=True)
        m=mapping(root/"m",START,END,True)
        a=(root/"p").read_bytes()
        assert len(a)==16*534*4
        assert describe(a,m,0)["first_nonzero_index_lr"]==(535,-7,0)
        (root/"m").write_text("frame,samples\n1017,0\n1018,0\n")
        try: mapping(root/"m",START,END,True)
        except ValueError: pass
        else: raise AssertionError("empty interval accepted")
        try: describe(a[:-4],m,0)
        except ValueError: pass
        else: raise AssertionError("truncated samples accepted")
    print("DAC compiled boundary/negative fixtures passed")

if __name__=="__main__":
    if sys.argv[1]=="selftest": selftest()
    elif sys.argv[1]=="patch": patch(Path(sys.argv[2]))
    elif sys.argv[1]=="compare": compare(Path(sys.argv[2]))
    else: raise ValueError("unknown operation")
