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
/* Sparse boot-to-transfer witness; DAC ordinal is zero until completed6040. It is NOT
 * an assertion that reference voice phases equal the native whole-sample
 * execution order. Record order is actual execution order on each side. */
static int32_t ur_ch_rows[400000][9];
static unsigned ur_ch_n, ur_ch_tick_count;
static int ur_ch_frame, ur_ch_state;
static int ur_ch_last_ff_frame=-1, ur_ch_last_op_frame=-1;
static int ur_ch_keep_ff, ur_ch_seen_boundary;
static void ur_ch_flush(void);
static void ur_ch_start(void) {
    if (ur_ch_state!=0) return;
    const char *path=getenv(UR_CH_PATH);
    if (!path || !*path) { ur_ch_state=-1; return; }
    ur_ch_state=1;
#ifdef UR_CH_NATIVE
    if (atexit(ur_ch_flush)!=0) { ur_ch_state=3; return; }
#endif
}
static void ur_ch_event(int kind,int voice,int kon,int koff,int decision,int phase,int extra) {
    if (ur_ch_state!=1) return;
    if (kind!=0 && kind!=12 && kind!=13 && kind!=14 && kind!=15 && kind!=16) return;
    if (ur_ch_n>=400000) { ur_ch_state=3; return; }
    int32_t *r=ur_ch_rows[ur_ch_n++];
    r[0]=kind; r[1]=ur_ch_frame; r[2]=ur_ch_tick_count;
    r[3]=voice; r[4]=kon; r[5]=koff; r[6]=decision; r[7]=phase; r[8]=extra;
}
static void ur_ch_detail(int kind,int voice,int a,int b,int c,int phase,int d) {
    if (kind<12) return;
    ur_ch_start();
    if (ur_ch_state!=1) return;
    int keep=0;
    if (kind==12 && voice==0xff) {
        ur_ch_keep_ff=(ur_ch_last_ff_frame!=ur_ch_frame);
        if (ur_ch_keep_ff) ur_ch_last_ff_frame=ur_ch_frame;
        keep=ur_ch_keep_ff;
    } else if (kind==13) {
        keep=(voice==0xf1 || (voice>=0xfa && voice<=0xfc));
    } else if (kind==15) {
        keep=(d==13 && (b==0xf1 || (b>=0xfa && b<=0xfc))) ||
             (d==12 && b==0xff && ur_ch_keep_ff);
    } else if (kind==14) {
        keep=(ur_ch_last_op_frame!=ur_ch_frame);
        if (keep) ur_ch_last_op_frame=ur_ch_frame;
    } else if (kind==16) {
        keep=(voice==0 && a==0xff);
    }
    if (keep) ur_ch_event(kind,voice,a,b,c,phase,d);
}

/* CPU issue/read witness: exact dispatch PC in the reference, most recent
 * actual AOT block entry in native. No new guest reads or clock sync. */
static unsigned ur_ch_last_cpu_pc=0xffffffffu;
void ur_ch_cpu_pc(int pc) {
    if (ur_ch_state==1) ur_ch_last_cpu_pc=(unsigned)pc;
}
void ur_ch_cpu_access(int kind,int port,int value,int clock,int beam,int width) {
    ur_ch_detail(kind,port,value,(int)ur_ch_last_cpu_pc,clock,beam,width);
}

static void ur_ch_tick(void) { if (ur_ch_state==1 && ur_ch_frame>=6040) ++ur_ch_tick_count; }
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
    ur_ch_start();
    if (ur_ch_state!=1) return;
    if (ur_ch_seen_boundary && frame!=ur_ch_frame+1) { ur_ch_state=3; return; }
    ur_ch_seen_boundary=1;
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
def native_apu_io(s):
    if hashlib.sha256(s.encode()).hexdigest()!="90ce667b13b88b5ae4a151fc9dd893564a055d825b38e7fda4b9661f4111a509":
        raise ValueError("native APU I/O source drift")
    s=once(s,"uint8_t apu_cpuRead(Apu* apu, uint16_t adr) {",
        "static uint8_t ur_ch_native_read(Apu* apu, uint16_t adr) {")
    s=once(s,"  return apu->ram[adr];\n}",r'''  return apu->ram[adr];
}
extern void ur_ch_native_io(int,int,int,int,int,int,int);
extern void ur_ch_driver(int,int,int,int,int,int,int);
static void ur_ch_apu_io(Apu *apu,int kind,uint16_t adr,uint8_t val) {
  if(adr>=0xf0 && adr<=0xff)
    ur_ch_native_io(kind,adr,val,apu->spc->pc,(int)apu->cycles,
                    apu->cycles&31,adr>=0xfd?apu->timer[adr-0xfd].cycles:-1);
  if(adr==0xf1 || (adr>=0xfa && adr<=0xff)) {
    for(int i=0;i<3;i++) {
      Timer *t=&apu->timer[i];
      ur_ch_driver(15,i,t->divider | (t->target<<8) | (t->counter<<16) | (t->enabled<<20),
                   adr,(int)apu->cycles,t->cycles,kind);
    }
  }
}
uint8_t apu_cpuRead(Apu* apu,uint16_t adr) {
  uint8_t val=ur_ch_native_read(apu,adr);
  ur_ch_apu_io(apu,12,adr,val);
  return val;
}''')
    s=once(s,"  apu->ram[adr] = val;\n}","  apu->ram[adr] = val;\n  ur_ch_apu_io(apu,13,adr,val);\n}")
    s=once(s,"void apu_writePortNow(Apu* apu, uint8_t port, uint8_t val) {",
        "extern void ur_ch_driver(int,int,int,int,int,int,int);\nvoid apu_writePortNow(Apu* apu, uint8_t port, uint8_t val) {")
    s=once(s,"  apu->inPorts[port] = val;",r'''  apu->inPorts[port] = val;
  ur_ch_driver(16,port,val,apu->spc->pc,(int)apu->cycles,
               apu->cpuCyclesLeft,(int)apu->portClock);''')
    return once(s,"  apu->portLastTarget = target;\n  return true;",r'''  apu->portLastTarget = target;
  ur_ch_driver(17,port&3,val,(int)guest_cycle,(int)apu->cycles,
               (int)target,(int)apu_portQueueDepth(apu));
  return true;''')

def reference_smp_io(s):
    if blob(s.encode())!="f5c2e6e6fe5cc086977adb9f1452f3b85148db15":
        raise ValueError("reference SMP core source drift")
    s=once(s,"void SMP::tick() {",r'''static unsigned ur_ch_spc_cycles;
unsigned ur_ch_ref_cycle() { return ur_ch_spc_cycles; }
extern void ur_ch_ref_io(int,int,int,int,int,int,int);
extern void ur_ch_driver(int,int,int,int,int,int,int);
template<unsigned F> static void ur_ch_timer(SMP::Timer<F>& t,int i,int addr,int kind) {
  ur_ch_driver(15,i,t.stage2_ticks | (t.target<<8) | (t.stage3_ticks<<16) | (t.enable<<20),
               addr,(int)ur_ch_spc_cycles,t.stage1_ticks,kind);
}
void SMP::tick() {
  ++ur_ch_spc_cycles;''')
    s=once(s,"void SMP::tick(unsigned clocks) {","void SMP::tick(unsigned clocks) {\n  ur_ch_spc_cycles+=clocks;")
    s=once(s,"  if((addr & 0xfff0) == 0x00f0) return mmio_read(addr);",r'''  if((addr & 0xfff0) == 0x00f0) {
    uint8 value=mmio_read(addr);
    int timer_phase=addr==0xfd?timer0.stage1_ticks:addr==0xfe?timer1.stage1_ticks:addr==0xff?timer2.stage1_ticks:-1;
    ur_ch_ref_io(12,addr,value,regs.pc,(int)ur_ch_spc_cycles,(int)dsp.clock,timer_phase);
    if(addr==0xf1 || (addr>=0xfa && addr<=0xff)) {
      ur_ch_timer(timer0,0,addr,12);
      ur_ch_timer(timer1,1,addr,12);
      ur_ch_timer(timer2,2,addr,12);
    }
    return value;
  }''')
    s=once(s,"  if((addr & 0xfff0) == 0x00f0) mmio_write(addr, data);",r'''  if((addr & 0xfff0) == 0x00f0) {
    mmio_write(addr, data);
    ur_ch_ref_io(13,addr,data,regs.pc,(int)ur_ch_spc_cycles,(int)dsp.clock,-1);
    if(addr==0xf1 || (addr>=0xfa && addr<=0xff)) {
      ur_ch_timer(timer0,0,addr,13);
      ur_ch_timer(timer1,1,addr,13);
      ur_ch_timer(timer2,2,addr,13);
    }
  }''')
    return once(s,"    opcode_number = op_readpc();",r'''    unsigned start=ur_ch_spc_cycles;
    unsigned pc=regs.pc;
    opcode_number = op_readpc();
    ur_ch_driver(14,pc,opcode_number,(int32_t)((unsigned)regs.B.a | ((unsigned)regs.x<<8) |
        ((unsigned)regs.B.y<<16) | ((unsigned)regs.sp<<24)),(int)start,(unsigned)regs.p,status.dsp_addr);''')

def reference_cpu_ports(s):
    if blob(s.encode())!="3d0efb5aa92b4fce4c9f8e288cbd841a04d60ade":
        raise ValueError("reference CPU APU port source drift")
    s=once(s,"void S9xAPUWritePort(int port, uint8 byte)",r'''namespace SNES {
extern unsigned ur_ch_ref_cycle();
extern void ur_ch_driver(int,int,int,int,int,int,int);
extern void ur_ch_cpu_access(int,int,int,int,int,int);
}
void S9xAPUWritePort(int port, uint8 byte)''')
    s=once(s,"uint8 S9xAPUReadPort(int port)", "namespace SNES { extern void ur_ch_cpu_access(int,int,int,int,int,int); }\nuint8 S9xAPUReadPort(int port)")
    s=once(s,"    return ((uint8)SNES::smp.port_read(port & 3));",r'''    uint8 v=(uint8)SNES::smp.port_read(port & 3);
    SNES::ur_ch_cpu_access(18,port&3,v,CPU.Cycles,CPU.V_Counter,1);
    return v;''')
    return once(s,"    SNES::cpu.port_write(port & 3, byte);",r'''    SNES::cpu.port_write(port & 3, byte);
    SNES::ur_ch_driver(16,port&3,byte,CPU.Cycles,
                       (int)SNES::ur_ch_ref_cycle(),(int)SNES::smp.clock,0);
    SNES::ur_ch_cpu_access(19,port&3,byte,CPU.Cycles,CPU.V_Counter,1);''')

def native_spc(s):
    if blob(s.encode())!="3013d7b9a31dbfa1886aeb30f523c046a44b7dd7":
        raise ValueError("native SPC source drift")
    return once(s,"  uint8_t opcode = spc_readOpcode(spc);",r'''  uint8_t opcode = spc_readOpcode(spc);
  extern void ur_ch_driver(int,int,int,int,int,int,int);
  ur_ch_driver(14,(uint16_t)(spc->pc-1),opcode,
      (int32_t)((uint32_t)spc->a | ((uint32_t)spc->x<<8) | ((uint32_t)spc->y<<16) | ((uint32_t)spc->sp<<24)),
      (int)spc->apu->cycles,spc_getFlags(spc),spc->apu->dspAdr);''')

def native(s):
    anchor="static void ur_rf095_native_stereo_sample(Dsp* dsp, int16_t left, int16_t right) {"
    s=once(s,anchor,'#define UR_CH_NATIVE 1\n#define UR_CH_PATH "UR_KON_NATIVE"\n#define UR_CH_END 6104\n'+COMMON+r'''
void ur_ch_native_io(int kind,int addr,int val,int pc,int cycle,int subcycle,int timer_phase) {
    ur_ch_detail(kind,addr,val,pc,cycle,subcycle,timer_phase);
}
void ur_ch_driver(int kind,int a,int b,int c,int cycle,int flags,int extra) {
    ur_ch_detail(kind,a,b,c,cycle,flags,extra);
}
'''+"\n"+anchor+"\n  ur_ch_tick();")
    s=once(s,"void ur_rf095_native_frame_boundary(int frame) {","void ur_rf095_native_frame_boundary(int frame) {\n  ur_ch_boundary(frame);")
    s="static void ur_ch_event(int,int,int,int,int,int,int);\nstatic void ur_ch_detail(int,int,int,int,int,int,int);\n"+s
    s=once(s,"void dsp_write(Dsp* dsp, uint8_t adr, uint8_t val) {","void dsp_write(Dsp* dsp, uint8_t adr, uint8_t val) {\n  if (adr==0x4c || adr==0x5c) ur_ch_event(1,adr,val,0,0,-1,dsp->evenCycle);\n  else ur_ch_detail(9,adr,val,0,0,-1,0);")
    s=once(s,"  bool accepted=dsp->evenCycle&&v->keyOn;",r'''  bool accepted=dsp->evenCycle&&v->keyOn;
  if(dsp->evenCycle&&(v->keyOn||v->keyOff))
    ur_ch_event(3,ch,v->keyOn,v->keyOff,(v->keyOn?1:0)|(v->keyOff?2:0),-1,v->konDelay);''')
    s=once(s,"  if(dsp->shadow)\n    dsp_shadow_capture_voice",r'''  ur_ch_detail(4,ch,sample,v->gain,v->pitchCounter,-1,pitch);
  ur_ch_detail(5,ch,v->decodeBuffer[index],v->decodeBuffer[index+1],
      v->decodeBuffer[index+2],-1,v->decodeBuffer[index+3]);
  ur_ch_detail(6,ch,v->decodeOffset,v->brrByte,header,-1,v->brrPos);
  if(dsp->shadow)
    dsp_shadow_capture_voice''')
    s=once(s,"  sample=(sample*v->gain)>>11;","  sample=(sample*v->gain)>>11;\n  ur_ch_detail(7,ch,sample,v->gain,v->konDelay,-1,0);")
    s=once(s,"  int shift=header>>4, filter=(header>>2)&3;",r'''  ur_ch_detail(10,ch,header,dsp->apu_ram[(uint16_t)(v->decodeOffset+v->brrByte)],
      dsp->apu_ram[(uint16_t)(v->decodeOffset+v->brrByte+1)],-1,v->decodeOffset);
  int shift=header>>4, filter=(header>>2)&3;''')
    s=once(s,"ur_dsp_signed_term(sumL, dsp->echoVolumeL)",
        "(ur_ch_detail(11,0,sumL,dsp->echoVolumeL,0,-1,0), ur_dsp_signed_term(sumL, dsp->echoVolumeL))")
    s=once(s,"ur_dsp_signed_term(sumR, dsp->echoVolumeR)",
        "(ur_ch_detail(11,1,sumR,dsp->echoVolumeR,0,-1,0), ur_dsp_signed_term(sumR, dsp->echoVolumeR))")
    s=once(s,"  totalL = ur_dsp_signed_term(totalL, dsp->masterVolumeL);",r'''  ur_ch_detail(8,-1,totalL,totalR,dsp->masterVolumeL,-1,dsp->masterVolumeR);
  totalL = ur_dsp_signed_term(totalL, dsp->masterVolumeL);''')
    return s

def reference(s):
    anchor="void ur_dac_original_boundary() {"
    s=once(s,anchor,'#define UR_CH_PATH "UR_KON_ORIGINAL"\n#define UR_CH_END 6104\n'+COMMON+r'''
void ur_ch_ref_io(int kind,int addr,int val,int pc,int cycle,int pending,int timer_phase) {
    ur_ch_detail(kind,addr,val,pc,cycle,pending,timer_phase);
}
void ur_ch_driver(int kind,int a,int b,int c,int cycle,int flags,int extra) {
    ur_ch_detail(kind,a,b,c,cycle,flags,extra);
}
void ur_ch_ref_write(unsigned addr,unsigned data) {
    if (addr==0x4c || addr==0x5c) ur_ch_event(1,addr,data,0,0,-1,0);
    else ur_ch_detail(9,addr,data,0,0,-1,0);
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
    s=once(s,"\t\t// Apply envelope\n\t\tm.t_output = (output * v->env) >> 11 & ~1;",r'''        int phase=v->voice_number?3*v->voice_number-2:30;
        int const* in=&v->buf[(v->interp_pos>>12)+v->buf_pos];
        ur_ch_detail(4,v->voice_number,output/2,v->env,v->interp_pos,phase,m.t_pitch);
        ur_ch_detail(5,v->voice_number,in[0]/2,in[1]/2,in[2]/2,phase,in[3]/2);
        ur_ch_detail(6,v->voice_number,v->brr_addr,v->brr_offset,m.t_brr_header,phase,v->buf_pos);
        // Apply envelope
        m.t_output = (output * v->env) >> 11 & ~1;
        ur_ch_detail(7,v->voice_number,m.t_output/2,v->env,v->kon_delay,phase,0);''')
    s=once(s,"\tint const header = m.t_brr_header;",r'''    int const header = m.t_brr_header;
    ur_ch_detail(10,v->voice_number,header,m.t_brr_byte,
        m.ram[(v->brr_addr+v->brr_offset+1)&0xffff],
        v->voice_number?3*v->voice_number-1:31,v->brr_addr);''')
    s=once(s,"\tm.t_main_out [0] = echo_output( 0 );",r'''    ur_ch_detail(8,-1,m.t_main_out[0],m.t_main_out[1],(int8_t)REG(mvoll),26,(int8_t)REG(mvoll+0x10));
    ur_ch_detail(11,0,m.t_echo_in[0],(int8_t)REG(evoll),0,26,0);
    ur_ch_detail(11,1,m.t_echo_in[1],(int8_t)REG(evoll+0x10),0,26,0);
    m.t_main_out [0] = echo_output( 0 );''')
    return s


def native_cpu_hooks(root):
    trace=root/"cpu_trace.c"
    if blob(trace.read_bytes())!="b4decb805ceb2c6ec58339f156d0090f6bb3c27c":
        raise ValueError("native block dispatch source drift")
    t=once(trace.read_text(),"void cpu_trace_block(CpuState *cpu, uint32_t pc24) {",r'''extern void ur_ch_cpu_pc(int);
void cpu_trace_block(CpuState *cpu, uint32_t pc24) {
    ur_ch_cpu_pc((int)pc24);''')
    rtl=root/"common_rtl.c"
    s=once(rtl.read_text(),"    uint64_t guest_cycle = rtl_apu_guest_cycle();",r'''    uint64_t guest_cycle = rtl_apu_guest_cycle();
    { extern void ur_ch_cpu_access(int,int,int,int,int,int);
      ur_ch_cpu_access(19,port,val,(int)g_cpu.master_cycles,
          ((int)g_snes->vPos<<16)|(unsigned)g_snes->hPos,1); }''')
    a="    hi = rtl_apu_port_observers_read(reg + 1, hi);"
    s=once(s,a,a+r'''
    { extern void ur_ch_cpu_access(int,int,int,int,int,int);
      int beam=((int)g_snes->vPos<<16)|(unsigned)g_snes->hPos;
      ur_ch_cpu_access(18,reg&3,lo,(int)g_cpu.master_cycles,beam,2);
      ur_ch_cpu_access(18,(reg+1)&3,hi,(int)g_cpu.master_cycles,beam,2); }''')
    snes=root/"snes/snes.c"
    a="    audio_trace_on_cpu_port_read((uint8_t)(adr & 0x3), v);"
    b=once(snes.read_text(),a,a+r'''
    { extern void ur_ch_cpu_access(int,int,int,int,int,int);
      extern CpuState g_cpu;
      ur_ch_cpu_access(18,adr&3,v,(int)g_cpu.master_cycles,
          ((int)snes->vPos<<16)|(unsigned)snes->hPos,1); }''')
    trace.write_text(t); rtl.write_text(s); snes.write_text(b)

def reference_cpu_dispatch(root):
    f=root/"cpuexec.cpp"
    if blob(f.read_bytes())!="ae00a5f3ad1e3c0edc97f5a65356b86459e8c4e0":
        raise ValueError("reference dispatch source drift")
    s=once(f.read_text(),"void S9xMainLoop (void)",
           "namespace SNES { void ur_ch_cpu_pc(int); }\nvoid S9xMainLoop (void)")
    s=once(s,"\t\t\tif (CPU.PCBase)",
           "            SNES::ur_ch_cpu_pc((int)Registers.PBPC);\n\t\t\tif (CPU.PCBase)")
    f.write_text(s)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--native",type=Path)
    p.add_argument("--core",type=Path)
    a=p.parse_args()
    if bool(a.native)==bool(a.core): p.error("select one side")
    if a.native:
        f=a.native/"snesrecomp/runner/src/snes/dsp.c"
        apu=f.with_name("apu.c")
        s=f.read_text(); ap=native_apu_io(apu.read_text())
        spc=apu.with_name("spc.c")
        sp=native_spc(spc.read_text())
        f.write_text(native(s)); apu.write_text(ap); spc.write_text(sp)
        native_cpu_hooks(f.parent.parent)
    else:
        f=a.core/"apu/bapu/dsp/SPC_DSP.cpp"
        m=a.core/"apu/bapu/smp/memory.cpp"
        smp=a.core/"apu/bapu/smp/smp.cpp"
        if blob(m.read_bytes())!="3df43b15bd81cdee0ce4c8b9ab2523e9103f8794" or blob(smp.read_bytes())!="2cf58afdcced34ff63a7e1907f198852ed81ca50":
            raise ValueError("reference SMP source identity differs")
        smp_core=m.with_name("core.cpp")
        core=reference_smp_io(smp_core.read_text())
        cpu_ports=a.core/"apu/apu.cpp"
        ports=reference_cpu_ports(cpu_ports.read_text())
        s=f.read_text(); t=m.read_text()
        s=reference(s)
        t=once(t,"    dsp.write(status.dsp_addr, data);",r'''    dsp.write(status.dsp_addr, data);
    // DSP::write synchronizes before committing the register.
    extern void ur_ch_ref_write(unsigned, unsigned);
    ur_ch_ref_write(status.dsp_addr,data);''')
        f.write_text(s); m.write_text(t); smp_core.write_text(core); cpu_ports.write_text(ports)
        reference_cpu_dispatch(a.core)
    print("bounded write/poll/voice trace installed; no guest state mutation")

if __name__=="__main__": main()
