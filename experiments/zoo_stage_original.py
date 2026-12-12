#!/usr/bin/env python3
"""Read-only, bounded pre-resampler DSP sample witness on pinned original core."""
from pathlib import Path
import sys

DSP="apu/bapu/dsp/SPC_DSP.cpp"
RETRO="libretro/libretro.cpp"
TU="apu/bapu/dsp/sdsp.cpp"
TU_HOOK="#define DSP_CPP\n"
MARK="UR_STAGE_DSP_PROBE"
HOOK="\t// Output sample to DAC\n"
RUN="void retro_run()\n{\n"
END="    poll_cb();\n    report_buttons();\n    S9xMainLoop();\n}"
DECL=r'''
/* UR_STAGE_DSP_PROBE: actual DAC samples, before the resampler. */
#include <cstdio>
#include <cstdlib>
#include <cstdint>
static bool ur_stage_enabled, ur_stage_failed;
static unsigned ur_stage_frame, ur_stage_rows, ur_stage_count;
static unsigned long long ur_stage_total;
static int16_t ur_stage_pcm[3500000][2];
static unsigned long long ur_stage_map[5441];
extern "C" void ur_stage_begin() {
    if (!ur_stage_frame)
        ur_stage_enabled = std::getenv("UR_STAGE_REF_PCM") &&
                           std::getenv("UR_STAGE_REF_MAP");
}
static void ur_stage_sample(int l, int r) {
    if (!ur_stage_enabled) return;
    ++ur_stage_total;
    if (ur_stage_frame < 1017 || ur_stage_frame >= 6457 || ur_stage_failed) return;
    if (ur_stage_count >= 3500000) {
        ur_stage_failed=true;
        std::fprintf(stderr,"UR_STAGE_REF_TRUNCATED\n");
        return;
    }
    ur_stage_pcm[ur_stage_count][0]=(int16_t)l;
    ur_stage_pcm[ur_stage_count][1]=(int16_t)r;
    ++ur_stage_count;
}
extern "C" void ur_stage_boundary() {
    if (!ur_stage_enabled) return;
    ++ur_stage_frame;
    if (ur_stage_frame < 1017 || ur_stage_frame > 6457 || ur_stage_failed) return;
    if (ur_stage_rows >= 5441) { ur_stage_failed=true; return; }
    ur_stage_map[ur_stage_rows++]=ur_stage_total;
    if (ur_stage_frame != 6457) return;
    if (ur_stage_rows != 5441 || ur_stage_map[5440]-ur_stage_map[0] != ur_stage_count) {
        std::fprintf(stderr,"UR_STAGE_REF_MAP_FAILED\n"); return;
    }
    FILE *pcm=std::fopen(std::getenv("UR_STAGE_REF_PCM"),"wbx");
    FILE *map=std::fopen(std::getenv("UR_STAGE_REF_MAP"),"wx");
    if (!pcm || !map) {
        std::fprintf(stderr,"UR_STAGE_REF_OPEN_FAILED\n");
        if (pcm) std::fclose(pcm);
        if (map) std::fclose(map);
        return;
    }
    bool ok=std::fprintf(map,"frame,samples\n")>0;
    for (unsigned i=0;i<5441;++i)
        if (std::fprintf(map,"%u,%llu\n",1017+i,ur_stage_map[i])<0) ok=false;
    if (std::fwrite(ur_stage_pcm,sizeof ur_stage_pcm[0],ur_stage_count,pcm)!=ur_stage_count) ok=false;
    if (std::fclose(pcm)!=0) ok=false;
    if (std::fclose(map)!=0) ok=false;
    if (!ok) std::fprintf(stderr,"UR_STAGE_REF_WRITE_FAILED\n");
}
'''
def once(s,a,b):
    if s.count(a)!=1:raise ValueError("pinned source anchor drift: "+repr(a))
    return s.replace(a,b,1)
def patch(dsp,retro,tu):
    if any(MARK in s or "ur_stage_" in s for s in (dsp,retro,tu)):
        raise ValueError("duplicate/partial probe")
    t=once(tu,TU_HOOK,DECL+'\n'+TU_HOOK)
    if tu.count('#include "SPC_DSP.cpp"')!=1:raise ValueError("DSP translation unit drift")
    d=once(dsp,HOOK,'\tur_stage_sample(l,r);\n'+HOOK)
    r=once(retro,RUN,'/* '+MARK+' */\nextern "C" void ur_stage_begin();\nextern "C" void ur_stage_boundary();\n'+RUN+'    ur_stage_begin();\n')
    r=once(r,END,END[:-1]+'    ur_stage_boundary();\n}')
    return d,r,t
def main(root,pristine):
    paths=[root/DSP,root/RETRO,root/TU]
    old=[p.read_text() for p in paths]
    expected_dsp=(pristine/DSP).read_text()
    expected_retro=(pristine/RETRO).read_text()
    expected_retro=once(expected_retro,'#include "crosshairs.h"\n','#include "crosshairs.h"\n#include "snesref_debug.h"\n')
    expected_retro=once(expected_retro,'bool retro_load_game(const struct retro_game_info *game)\n{\n','bool retro_load_game(const struct retro_game_info *game)\n{\n    snesref_reset_journal();\n')
    expected_retro=once(expected_retro,RUN,RUN+'    snesref_on_retro_run();\n')
    if old != [expected_dsp,expected_retro,(pristine/TU).read_text()]:
        raise ValueError("source drift beyond pinned debug-export patch")
    new=patch(*old)
    for bad in (new,(old[0].replace(HOOK,''),old[1],old[2]),(old[0],old[1].replace(END,''),old[2]),(new[0],old[1],old[2]),(old[0],old[1],old[2].replace(TU_HOOK,'')),(old[0],old[1],old[2].replace('#include "SPC_DSP.cpp"','')),(old[0],old[1],new[2])):
        try:patch(*bad)
        except ValueError:pass
        else:raise AssertionError("invalid patch accepted")
    for p,s in zip(paths,new):p.write_text(s)
    print("Pinned DAC/retro_run anchors and duplicate, partial, missing negatives passed")
if __name__=="__main__":main(Path(sys.argv[1]),Path(sys.argv[2]))
