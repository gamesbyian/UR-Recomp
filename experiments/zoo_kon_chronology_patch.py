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
/* Observation clock is DAC pairs completed since boundary 805. It is NOT
 * an assertion that reference voice phases equal the native whole-sample
 * execution order. Record order is actual execution order on each side. */
static int32_t ur_ch_rows[800000][9];
static unsigned ur_ch_n, ur_ch_tick_count;
static int ur_ch_frame, ur_ch_state;
static void ur_ch_event(int kind,int voice,int kon,int koff,int decision,int phase,int extra) {
    if (ur_ch_state!=1) return;
    if (ur_ch_frame<990 && (kind==2 || kind==3)) return;
    if (ur_ch_n>=800000) { ur_ch_state=3; return; }
    int32_t *r=ur_ch_rows[ur_ch_n++];
    r[0]=kind; r[1]=ur_ch_frame; r[2]=ur_ch_tick_count;
    r[3]=voice; r[4]=kon; r[5]=koff; r[6]=decision; r[7]=phase; r[8]=extra;
}
/* Record the start of the loading transition (button at frame 806).
 * Before frame 1010 retain all issued/applied writes and SPC replies,
 * and the first CPU byte read of a new value (or after a CPU write).
 * Omit early repeated SPC reads/timer reads; full previous window unchanged.
 * Native atomic word reads, if present, are never coalesced.
 * The DAC count is a stage-specific observation, not a CPU timestamp. */
static int ur_ch_early_seen[4], ur_ch_early_value[4];
void ur_ch_port(int kind,int port,int val,int aux,int aux2,int clock) {
    if (ur_ch_frame<805 || ur_ch_frame>1022) return;
    if (ur_ch_frame<1010) {
        if (kind==6 || kind==8) return;
        if (kind==4) for (int i=0;i<4;++i) ur_ch_early_seen[i]=0;
        if (kind==9 && aux==0 && port>=0 && port<4) {
            if (ur_ch_early_seen[port] && ur_ch_early_value[port]==val) return;
            ur_ch_early_seen[port]=1;
            ur_ch_early_value[port]=val;
        }
    }
    ur_ch_event(kind,port,val,aux,aux2,-1,clock);
}
/* Actual interpreter instruction entry and existing native AOT block entry.
 * The two streams have different granularities; do not compare row counts.
 * Record both the observation frame and producer frame/beam coordinates.
 * No generated-source insertion and no clock synchronization. */
static int ur_ch_last_pc=-1, ur_ch_last_frame=-1, ur_ch_last_tag=-1;
void ur_ch_cpu_path(int pc,int tag,int a,int b) {
    if (ur_ch_state!=1 || ur_ch_frame<805 || ur_ch_frame>920) return;
    /* Earlier fields retain only rotation-table entry/row/exit anchors.
     * Near the reset retain the full actual path as before. */
    unsigned low=(unsigned)pc & 0x7fffffU;
    if (ur_ch_frame<919 && !(ur_ch_frame>=912 && ur_ch_frame<=914) && !(low==0x019a5aU || low==0x019a67U || low==0x019e04U || low==0x019e11U || low==0x019e14U || low==0x019e29U)) return;
    ur_ch_last_pc=pc; ur_ch_last_frame=ur_ch_frame; ur_ch_last_tag=tag;
    ur_ch_event(11,pc,tag,a,b,0,0);
}
/* CPU issue coordinates: observe without synchronizing the native beam. */
void ur_ch_cpu_issue(int port,int val,int a,int b,int c,int d) {
    if (ur_ch_frame>=919 && ur_ch_frame<=921) {
        ur_ch_event(10,port,val,a,b,c,d);
        if (val==255 && ur_ch_frame<=920)
            ur_ch_event(12,port,val,ur_ch_last_pc,ur_ch_last_frame,ur_ch_last_tag,0);
    }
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
    if (frame==805 && ur_ch_state==0) {
        const char *path=getenv(UR_CH_PATH);
        if (!path || !*path) return;
        ur_ch_state=1;
#ifdef UR_CH_NATIVE
        if (atexit(ur_ch_flush)!=0) { ur_ch_state=3; return; }
#endif
    }
    if (ur_ch_state!=1) return;
    if (frame!=805 && frame!=ur_ch_frame+1) { ur_ch_state=3; return; }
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

def native_ports(s):
    s=once(s,"void apu_writePortNow(Apu* apu, uint8_t port, uint8_t val) {",
           "extern void ur_ch_port(int,int,int,int,int,int);\nvoid apu_writePortNow(Apu* apu, uint8_t port, uint8_t val) {")
    s=once(s,"  apu->inPorts[port] = val;",
           "  apu->inPorts[port] = val;\n  ur_ch_port(5,port,val,0,0,(int)apu->portClock);")
    s=once(s,"  apu->portLastTarget = target;",
           "  apu->portLastTarget = target;\n  ur_ch_port(4,port & 3,val,(int)guest_cycle,(int)target,(int)apu->portClock);")
    s=once(s,"      audio_trace_on_spc_port_read((uint8_t)(adr - 0xf4), v);",
           "      ur_ch_port(6,adr-0xf4,v,0,0,(int)apu->portClock);\n      audio_trace_on_spc_port_read((uint8_t)(adr - 0xf4), v);")
    s=once(s,"      apu->outPorts[adr - 0xf4] = val;",
           "      apu->outPorts[adr - 0xf4] = val;\n      ur_ch_port(7,adr-0xf4,val,0,0,(int)apu->portClock);")
    s=once(s,"      apu->timer[adr - 0xfd].counter = 0;",
           "      apu->timer[adr - 0xfd].counter = 0;\n      ur_ch_port(8,adr-0xfd,ret,0,0,(int)apu->portClock);")
    return s

def reference_ports(s):
    s=once(s,"    return cpu.port_read(addr);",
           "    { unsigned v=cpu.port_read(addr); extern void ur_ch_port(int,int,int,int,int,int); ur_ch_port(6,addr-0xf4,v,0,0,0); return v; }")
    s=once(s,"    port_write(addr, data);",
           "    port_write(addr, data);\n    { extern void ur_ch_port(int,int,int,int,int,int); ur_ch_port(7,addr-0xf4,data,0,0,0); }")
    for i in range(3):
        a=f"    timer{i}.stage3_ticks = 0;\n    return result;"
        b=f"    timer{i}.stage3_ticks = 0;\n    {{ extern void ur_ch_port(int,int,int,int,int,int); ur_ch_port(8,{i},result,0,0,0); }}\n    return result;"
        s=once(s,a,b)
    return s

def native_cpu_byte_reads(s):
    anchor="    audio_trace_on_cpu_port_read((uint8_t)(adr & 0x3), v);"
    return once(s,anchor,anchor+r'''
    { extern void ur_ch_port(int,int,int,int,int,int);
      extern CpuState g_cpu;
      ur_ch_port(9,adr & 3,v,0,(int)g_cpu.master_cycles,(int)snes->apu->portClock); }''')

def native_cpu_word_reads(s):
    s=once(s,"    uint64_t guest_cycle = rtl_apu_guest_cycle();",r'''    uint64_t guest_cycle = rtl_apu_guest_cycle();
    { extern void ur_ch_cpu_issue(int,int,int,int,int,int);
      uint64_t origin=g_extended_frame_timing ? g_apu_frame_clock.start_master : g_apu_frame_start_master;
      uint64_t within=g_cpu.master_cycles>=origin ? g_cpu.master_cycles-origin : 0;
      uint64_t timeline=g_extended_frame_timing ? g_apu_frame_clock.start_timeline :
          (uint64_t)snes_frame_counter*RTL_MASTER_CYCLES_PER_FRAME;
      ur_ch_cpu_issue(port,val,g_snes->vPos,g_snes->hPos,(int)within,(int)timeline); }''')
    s=once(s,"    uint8_t hi = g_snes->apu->outPorts[((reg + 1) & 0x3)];",
           "    uint8_t hi = g_snes->apu->outPorts[((reg + 1) & 0x3)];\n    int ur_read_clock = (int)g_snes->apu->portClock;")
    anchor="    hi = rtl_apu_port_observers_read(reg + 1, hi);"
    return once(s,anchor,anchor+r'''
    { extern void ur_ch_port(int,int,int,int,int,int);
      ur_ch_port(9,reg & 3,lo,1,(int)g_cpu.master_cycles,ur_read_clock);
      ur_ch_port(9,(reg+1) & 3,hi,2,(int)g_cpu.master_cycles,ur_read_clock); }''')

def reference_cpu_ports(s):
    s=once(s,"uint8 S9xAPUReadPort(int port)",
           "namespace SNES { void ur_ch_port(int,int,int,int,int,int); void ur_ch_cpu_issue(int,int,int,int,int,int); }\nuint8 S9xAPUReadPort(int port)")
    s=once(s,"    return ((uint8)SNES::smp.port_read(port & 3));",r'''    uint8 v=(uint8)SNES::smp.port_read(port & 3);
    SNES::ur_ch_port(9,port & 3,v,0,CPU.Cycles,0);
    return v;''')
    s=once(s,"void S9xAPUWritePort(int port, uint8 byte)\n{\n    S9xAPUExecute();",r'''void S9xAPUWritePort(int port, uint8 byte)
{
    SNES::ur_ch_cpu_issue(port & 3,byte,CPU.V_Counter,CPU.Cycles,spc::reference_time,spc::remainder);
    S9xAPUExecute();''')
    s=once(s,"    SNES::cpu.port_write(port & 3, byte);",
           "    SNES::cpu.port_write(port & 3, byte);\n    SNES::ur_ch_port(4,port & 3,byte,0,CPU.Cycles,0);\n    SNES::ur_ch_port(5,port & 3,byte,0,CPU.Cycles,0);")
    return s

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--native",type=Path)
    p.add_argument("--core",type=Path)
    a=p.parse_args()
    if bool(a.native)==bool(a.core): p.error("select one side")
    if a.native:
        f=a.native/"snesrecomp/runner/src/snes/dsp.c"
        apu=a.native/"snesrecomp/runner/src/snes/apu.c"
        if blob(apu.read_bytes())!="d3b14790708d775bf89103adf332f5b3ff1b6d28":
            raise ValueError("native APU source identity differs")
        s=f.read_text(); t=apu.read_text()
        s=native(s); t=native_ports(t)
        snes=a.native/"snesrecomp/runner/src/snes/snes.c"
        rtl=a.native/"snesrecomp/runner/src/common_rtl.c"
        b=native_cpu_byte_reads(snes.read_text())
        w=native_cpu_word_reads(rtl.read_text())
        trace=a.native/"snesrecomp/runner/src/cpu_trace.c"
        if blob(trace.read_bytes())!="b4decb805ceb2c6ec58339f156d0090f6bb3c27c":
            raise ValueError("native AOT hook source identity differs")
        v=once(trace.read_text(),"void cpu_trace_block(CpuState *cpu, uint32_t pc24) {",r"""extern void ur_ch_cpu_path(int,int,int,int);
void cpu_trace_block(CpuState *cpu, uint32_t pc24) {
    { extern int snes_frame_counter;
      ur_ch_cpu_path((int)pc24,1,snes_frame_counter,(int)cpu->master_cycles); }
""")
        f.write_text(s); apu.write_text(t)
        snes.write_text(b); rtl.write_text(w); trace.write_text(v)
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
        apu=a.core/"apu/apu.cpp"
        if blob(apu.read_bytes())!="3d0efb5aa92b4fce4c9f8e288cbd841a04d60ade":
            raise ValueError("reference CPU APU source identity differs")
        t=reference_ports(t); u=reference_cpu_ports(apu.read_text())
        cpu=a.core/"cpuexec.cpp"
        if blob(cpu.read_bytes())!="ae00a5f3ad1e3c0edc97f5a65356b86459e8c4e0":
            raise ValueError("reference instruction dispatch source identity differs")
        v=once(cpu.read_text(),"void S9xMainLoop (void)",r"""namespace SNES { void ur_ch_cpu_path(int,int,int,int); }
void S9xMainLoop (void)""")
        v=once(v,"\t\t\tif (CPU.PCBase)",r"""            SNES::ur_ch_cpu_path((int)Registers.PBPC,0,CPU.V_Counter,CPU.Cycles);
			if (CPU.PCBase)""")
        f.write_text(s); m.write_text(t); apu.write_text(u); cpu.write_text(v)
    print("bounded write/poll/voice and actual port/timer trace installed; no guest state mutation")

if __name__=="__main__": main()
