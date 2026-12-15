#!/usr/bin/env python3
"""Bounded DSP write/poll/voice chronology; observation only, not a runtime fix."""
import argparse
import hashlib
from pathlib import Path

def once(s,a,b):
    if s.count(a)!=1: raise ValueError("chronology anchor drift: "+a)
    return s.replace(a,b,1)

def blob(raw):
    return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()

COMMON=r'''
/* Observation clock is DAC pairs completed since boundary 990. It is NOT
 * an assertion that reference voice phases equal the native whole-sample
 * execution order. Record order is actual execution order on each side. */
static int32_t ur_ch_rows[400000][9];
static unsigned ur_ch_n, ur_ch_tick_count;
static int ur_ch_frame, ur_ch_state;
static void ur_ch_event(int kind,int voice,int kon,int koff,int decision,int phase,int extra) {
    if (ur_ch_state!=1) return;
    if (ur_ch_n>=400000) { ur_ch_state=3; return; }
    int32_t *r=ur_ch_rows[ur_ch_n++];
    r[0]=kind; r[1]=ur_ch_frame; r[2]=ur_ch_tick_count;
    r[3]=voice; r[4]=kon; r[5]=koff; r[6]=decision; r[7]=phase; r[8]=extra;
}
static void ur_ch_tick(void) { if (ur_ch_state==1) ++ur_ch_tick_count; }
static void ur_ch_flush(void) {
    const char *path=getenv(UR_CH_PATH);
    if (!path || !*path) return;
    if (ur_ch_state!=2) { fprintf(stderr,"UR_KON_CHRONOLOGY_INCOMPLETE state=%d\n",ur_ch_state); return; }
    FILE *f=fopen(path,"wbx");
    if (!f) { fprintf(stderr,"UR_KON_CHRONOLOGY_OPEN_FAILED\n"); return; }
    int fail=fwrite(ur_ch_rows,sizeof(ur_ch_rows[0]),ur_ch_n,f)!=ur_ch_n;
    if (fclose(f)!=0) fail=1;
    fprintf(stderr,"UR_KON_CHRONOLOGY rows=%u samples=%u failed=%d\n",ur_ch_n,ur_ch_tick_count,fail);
}
static void ur_ch_boundary(int frame) {
    if (frame==990 && ur_ch_state==0) {
        const char *path=getenv(UR_CH_PATH);
        if (!path || !*path) return;
        ur_ch_state=1;
#ifdef UR_CH_NATIVE
        if (atexit(ur_ch_flush)!=0) { ur_ch_state=3; return; }
#endif
    }
    if (ur_ch_state!=1) return;
    if (frame!=990 && frame!=ur_ch_frame+1) { ur_ch_state=3; return; }
    ur_ch_frame=frame;
    ur_ch_event(0,-1,0,0,0,-1,0);
    if (frame==UR_CH_END) {
        ur_ch_state=2;
#ifndef UR_CH_NATIVE
        ur_ch_flush();
#endif
    }
}
'''
def native(s):
    anchor="static void ur_rf095_native_stereo_sample(Dsp* dsp, int16_t left, int16_t right) {"
    s=once(s,anchor,'#define UR_CH_NATIVE 1\n#define UR_CH_PATH "UR_KON_NATIVE"\n#define UR_CH_END 1082\n'+COMMON+"\n"+anchor+"\n  ur_ch_tick();")
    s=once(s,"void ur_rf095_native_frame_boundary(int frame) {","void ur_rf095_native_frame_boundary(int frame) {\n  ur_ch_boundary(frame);")
    s=once(s,"void dsp_write(Dsp* dsp, uint8_t adr, uint8_t val) {","void dsp_write(Dsp* dsp, uint8_t adr, uint8_t val) {\n  if (adr==0x4c || adr==0x5c) ur_ch_event(1,adr,val,0,0,-1,dsp->evenCycle);")
    anchor="    // handle keyon/off (every other cycle)"
    s=once(s,anchor,anchor+r'''
    if (dsp->channel[ch].keyOn || dsp->channel[ch].keyOff)
      ur_ch_event(3,ch,dsp->channel[ch].keyOn,dsp->channel[ch].keyOff,
                  dsp->channel[ch].keyOff?2:1,-1,dsp->channel[ch].gain);''')
    return s

def reference(s):
    anchor="void ur_dac_original_boundary() {"
    s=once(s,anchor,'#define UR_CH_PATH "UR_KON_ORIGINAL"\n#define UR_CH_END 1081\n'+COMMON+r'''
void ur_ch_ref_write(unsigned addr,unsigned data) {
    if (addr==0x4c || addr==0x5c) ur_ch_event(1,addr,data,0,0,-1,0);
}
'''+anchor)
    s=once(s,"    ++ur_dac_orig_frame;","    ++ur_dac_orig_frame;\n    ur_ch_boundary(ur_dac_orig_frame);")
    s=once(s,"\t// Output sample to DAC","\tur_ch_tick();\n\t// Output sample to DAC")
    anchor="\t\tm.t_koff = REG(koff) | m.mute_mask;"
    s=once(s,anchor,anchor+"\n\t\tif (m.kon || m.t_koff) ur_ch_event(2,-1,m.kon,m.t_koff,0,30,m.new_kon);")
    anchor="\t\t// KOFF\n\t\tif ( m.t_koff & v->vbit )"
    s=once(s,anchor,r'''        if ((m.kon | m.t_koff) & v->vbit)
            ur_ch_event(3,v->voice_number,!!(m.kon & v->vbit),!!(m.t_koff & v->vbit),
                        (!!(m.kon & v->vbit)) | ((!!(m.t_koff & v->vbit)) << 1),
                        v->voice_number ? 3*v->voice_number-2 : 30,v->kon_delay);
'''+anchor)
    return s

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--native",type=Path)
    p.add_argument("--core",type=Path)
    a=p.parse_args()
    if bool(a.native)==bool(a.core): p.error("select one side")
    if a.native:
        f=a.native/"snesrecomp/runner/src/snes/dsp.c"
        s=f.read_text(); f.write_text(native(s))
    else:
        f=a.core/"apu/bapu/dsp/SPC_DSP.cpp"
        m=a.core/"apu/bapu/smp/memory.cpp"
        smp=a.core/"apu/bapu/smp/smp.cpp"
        if blob(m.read_bytes())!="3df43b15bd81cdee0ce4c8b9ab2523e9103f8794" or blob(smp.read_bytes())!="2cf58afdcced34ff63a7e1907f198852ed81ca50":
            raise ValueError("reference SMP source identity differs")
        s=f.read_text(); t=m.read_text()
        s=reference(s)
        t=once(t,"    dsp.write(status.dsp_addr, data);",r'''    dsp.write(status.dsp_addr, data);
    // DSP::write synchronizes before committing the register.
    extern void ur_ch_ref_write(unsigned, unsigned);
    ur_ch_ref_write(status.dsp_addr,data);''')
        f.write_text(s); m.write_text(t)
    print("bounded write/poll/voice trace installed; no guest state mutation")

if __name__=="__main__": main()
