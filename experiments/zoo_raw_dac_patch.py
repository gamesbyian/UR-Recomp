#!/usr/bin/env python3
"""Opt-in original raw DAC and voice-register capture at the active echo_27 hook."""
import argparse
import hashlib
from pathlib import Path
import sys
DSP=Path("apu/bapu/dsp/SPC_DSP.cpp")
LIB=Path("libretro/libretro.cpp")
DSP_BLOB="495f4a6dce5c30fbbfd44e22d597df9b6704e702"
LIB_BLOB="6060767b19b5877790ff855f640a3daa29d73f7b"
ANCHOR="\t// Output sample to DAC\n\t#ifdef SPC_DSP_OUT_HOOK"
BOUNDARY="    S9xMainLoop();\n}\n\nvoid retro_deinit()"
DECL=r'''
#include <cstdio>
#include <cstdlib>
#include <cstdint>
static int16_t ur_dac_orig_pcm[100000][2], ur_dac_orig_state[100000][29];
static unsigned ur_dac_orig_count, ur_dac_orig_frame;
static unsigned ur_dac_orig_map[161];
static bool ur_dac_orig_active, ur_dac_orig_failed;
static void ur_dac_orig_write(const char* key, const void* bytes, size_t unit, size_t count) {
    const char* path=std::getenv(key);
    FILE* f=path && *path ? std::fopen(path,"wbx") : nullptr;
    if (!f) { ur_dac_orig_failed=true; return; }
    if (std::fwrite(bytes,unit,count,f)!=count) ur_dac_orig_failed=true;
    if (std::fclose(f)!=0) ur_dac_orig_failed=true;
}
void ur_dac_original_boundary() {
    ++ur_dac_orig_frame;
    if (ur_dac_orig_frame==3237) {
        const char* p=std::getenv("UR_QA_DAC_ORIGINAL_PCM");
        ur_dac_orig_active=p && *p;
    }
    if (!ur_dac_orig_active) return;
    if (ur_dac_orig_frame<3237 || ur_dac_orig_frame>3397) {
        ur_dac_orig_failed=true; return;
    }
    ur_dac_orig_map[ur_dac_orig_frame-3237]=ur_dac_orig_count;
    if (ur_dac_orig_frame==3397) {
        ur_dac_orig_active=false;
        ur_dac_orig_write("UR_QA_DAC_ORIGINAL_PCM",ur_dac_orig_pcm,sizeof(ur_dac_orig_pcm[0]),ur_dac_orig_count);
        ur_dac_orig_write("UR_QA_DAC_ORIGINAL_STATE",ur_dac_orig_state,sizeof(ur_dac_orig_state[0]),ur_dac_orig_count);
        const char* path=std::getenv("UR_QA_DAC_ORIGINAL_MAP");
        FILE* f=path && *path ? std::fopen(path,"wx") : nullptr;
        if (!f) ur_dac_orig_failed=true;
        else {
            if (std::fprintf(f,"frame,samples\n")<0) ur_dac_orig_failed=true;
            for (unsigned i=0;i<161;++i)
                if (std::fprintf(f,"%u,%u\n",3237+i,ur_dac_orig_map[i])<0) ur_dac_orig_failed=true;
            if (std::fclose(f)!=0) ur_dac_orig_failed=true;
        }
        std::fprintf(stderr,"UR_DAC_ORIGINAL_CAPTURE samples=%u failed=%d\n",ur_dac_orig_count,ur_dac_orig_failed?1:0);
    }
}
'''
CAPTURE=r'''
    // Observe the actual post-echo post-mute pair, before either output branch.
    if (ur_dac_orig_active) {
        if (ur_dac_orig_count>=100000) ur_dac_orig_failed=true;
        else {
            unsigned k=ur_dac_orig_count++;
            ur_dac_orig_pcm[k][0]=(int16_t)l;
            ur_dac_orig_pcm[k][1]=(int16_t)r;
            int16_t* s=ur_dac_orig_state[k];
            s[0]=(REG(flg)&0x40)?1:0;
            const unsigned reg[8]={0x6c,0x4c,0x5c,0x7c,0x0c,0x1c,0x2c,0x3c};
            for (unsigned i=0;i<8;++i) s[1+i]=m.regs[reg[i]];
            for (unsigned i=0;i<8;++i) {
                s[9+i]=m.voices[i].env;
                s[17+i]=(int8_t)m.regs[(i<<4)+v_outx];
            }
            for (unsigned i=6;i<8;++i) {
                unsigned b=i<<4;
                s[25+2*(i-6)]=m.regs[b+4];
                s[26+2*(i-6)]=m.regs[b+2]|((m.regs[b+3]&0x3f)<<8);
            }
        }
    }
'''
def patch(dsp, lib):
    if dsp.count(ANCHOR)!=1 or lib.count(BOUNDARY)!=1 or "ur_dac_orig_" in dsp or "ur_dac_original_boundary" in lib:
        raise ValueError("original source observation anchor drift or duplicate")
    if dsp.count('#include "SPC_DSP.h"')!=1: raise ValueError("DSP declaration anchor")
    a=dsp.replace('#include "SPC_DSP.h"','#include "SPC_DSP.h"\n'+DECL,1)
    a=a.replace(ANCHOR,CAPTURE+"\n"+ANCHOR,1)
    b=lib.replace("void retro_run()\n{","namespace SNES { void ur_dac_original_boundary(); }\nvoid retro_run()\n{",1)
    if b==lib: raise ValueError("retro_run declaration missing")
    b=b.replace(BOUNDARY,"    S9xMainLoop();\n    SNES::ur_dac_original_boundary();\n}\n\nvoid retro_deinit()",1)
    if a.count("SPC_DSP_OUT_HOOK( l, r );")!=dsp.count("SPC_DSP_OUT_HOOK( l, r );"):
        raise AssertionError("changed actual output path")
    return a,b
def blob(raw): return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
def expected_debug_lib(pristine):
    # Exact three libretro.cpp hunks from the manifest-pinned
    # snes9x-snesref-debug-exports.patch. Do not accept arbitrary staged drift.
    hunks = (
        ('#include "crosshairs.h"\n', '#include "crosshairs.h"\n#include "snesref_debug.h"\n'),
        ('bool retro_load_game(const struct retro_game_info *game)\n{\n',
         'bool retro_load_game(const struct retro_game_info *game)\n{\n    snesref_reset_journal();\n'),
        ('void retro_run()\n{\n', 'void retro_run()\n{\n    snesref_on_retro_run();\n'),
    )
    for old,new in hunks:
        if pristine.count(old)!=1:
            raise ValueError("pinned debug-export patch anchor drift")
        pristine=pristine.replace(old,new,1)
    return pristine

def verify_staged(vendor, staged):
    if [blob(x) for x in vendor]!=[DSP_BLOB,LIB_BLOB]:
        raise ValueError("pristine original vendor blob identity differs")
    expected=[vendor[0],expected_debug_lib(vendor[1].decode("utf-8")).encode("utf-8")]
    if staged!=expected:
        raise ValueError("staged reference differs from exact vendor plus debug-export hunks")
    return expected

def selftest():
    a='#include "SPC_DSP.h"\n'+ANCHOR+"\nSPC_DSP_OUT_HOOK( l, r );\n"
    b="void retro_run()\n{\n"+BOUNDARY
    x,y=patch(a,b)
    assert x.count("ur_dac_orig_count++")==1 and y.count("ur_dac_original_boundary();")==2
    assert "namespace SNES { void ur_dac_original_boundary(); }" in y
    assert "SNES::ur_dac_original_boundary();" in y
    assert "extern void ur_dac_original_boundary();" not in y
    for aa,bb in ((a+a,b),(a,b+b),(a.replace(ANCHOR,""),b),(x,y)):
        try: patch(aa,bb)
        except ValueError: pass
        else: raise AssertionError("accepted invalid anchor")
    pristine='#include "crosshairs.h"\n'+'bool retro_load_game(const struct retro_game_info *game)\n{\n'+b
    staged=expected_debug_lib(pristine)
    assert 'snesref_reset_journal();' in staged and 'snesref_on_retro_run();' in staged
    for bad in (pristine.replace('#include "crosshairs.h"',''), pristine+pristine):
        try: expected_debug_lib(bad)
        except ValueError: pass
        else: raise AssertionError("accepted debug-export anchor drift")
    # The observation patch must retain the existing debug hook.
    _, observed=patch(a,staged)
    assert observed.count('snesref_on_retro_run();')==1
    print("raw-DAC pre-resampler and completed retro_run anchor controls passed")
def main():
    selftest()
    if sys.argv[1:]==["selftest"]: return
    p=argparse.ArgumentParser();p.add_argument("--core",type=Path,required=True);a=p.parse_args()
    paths=[a.core/DSP,a.core/LIB]
    raw=[x.read_bytes() for x in paths]
    vendor_root=Path(__file__).resolve().parents[1]/"third_party/src/snes9x-libretro"
    vendor=[(vendor_root/x).read_bytes() for x in (DSP,LIB)]
    verify_staged(vendor,raw)
    # The included DSP source is compiled within namespace SNES.
    # Bind that translation-unit context as well as the observation sites.
    if blob((a.core/"apu/bapu/dsp/sdsp.cpp").read_bytes())!="64efcba625a18d636a7c752d95d692895f35df62":
        raise ValueError("DSP translation-unit context differs")
    for path, data in zip(paths,raw): print(f"verified staged {path.name}: {blob(data)}")
    result=patch(*(x.decode("utf-8") for x in raw))
    for p,data in zip(paths,result):
        p.write_bytes(data.encode("utf-8"))
    print("original raw-DAC probe: post-mute echo_27 BEFORE SPC_DSP_OUT_HOOK push_sample and completed retro_run boundary")
if __name__=="__main__": main()
