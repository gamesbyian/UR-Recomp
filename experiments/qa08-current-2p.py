#!/usr/bin/env python3
"""Current-epoch two-player raster diagnostic; no gameplay edits or gate credit."""
import hashlib, json, re, struct, sys
from pathlib import Path

def sha(b): return hashlib.sha256(b).hexdigest()
def replace_once(path, old, new):
    s=path.read_text()
    if s.count(old)!=1: raise ValueError("observer anchor drift: "+str(path))
    path.write_text(s.replace(old,new,1))

def patch_ref(root):
    # Observe after retro_run and increment, not by splitting a held input.
    front=root/"tools/snesref/frontend.cpp"
    replace_once(front,"        g_frame++;\n        trace_tick();",
        """        g_frame++;
        if (g_frame >= 3969 && g_frame <= 4052) {
            char tag[32];
            snprintf(tag, sizeof(tag), "phase_%06u", g_frame);
            do_dump(tag);
        }
        trace_tick();""")

def patch(root):
    host=root/"runner/src/desktop/host_main.c"
    compose="""  ComposeOsd(pixel_buffer, pitch, g_snes_width * render_scale,
             g_snes_height * render_scale, 2);
"""
    anchor="  FrameDump_Ppu(dump_frame, g_ppu);\n"
    replace_once(host,compose,"")
    replace_once(host,anchor,anchor+compose)
    fd=root/"runner/src/framedump.c"
    anchor="""    snprintf(path, sizeof(path), "%s/frame_%06u_vram.bin", g_framedump_dir, frame);
"""
    extra="""    snprintf(path, sizeof(path), "%s/frame_%06u_oam.bin", g_framedump_dir, frame);
    f = fopen(path, "wb");
    if (f) { fwrite(ppu->oam, 1, sizeof(ppu->oam), f); fwrite(ppu->highOam, 1, sizeof(ppu->highOam), f); fclose(f); }
"""
    replace_once(fd,anchor,extra+anchor)

def bmp(path):
    b=path.read_bytes()
    if b[:2]!=b"BM" or struct.unpack_from("<I",b,10)[0]!=54 or struct.unpack_from("<ii",b,18)!=(256,-224) or struct.unpack_from("<H",b,28)[0]!=32 or len(b)!=54+256*224*4:
        raise ValueError("not exact top-down 256x224 BGRA: "+str(path))
    return b[54:]

def score(a,b):
    if len(a)!=len(b) or len(a)!=256*224*4: raise ValueError("invalid raster")
    gray=[]; chrom=[]; wrong=0
    for i in range(256*224):
        k=i*4
        x=tuple(c>>3 for c in a[k:k+3])
        y=tuple(c>>3 for c in b[k:k+3])
        if x!=y: wrong+=1
        if max(abs(p-q) for p,q in zip(x,y))<=1: continue
        (gray if len(set(x))==len(set(y))==1 else chrom).append(i)
    mask=b"".join(struct.pack("<I",i) for i in chrom)
    return dict(wrong_rgb5=wrong,gray_large=len(gray),chromatic_large=len(chrom),
                chromatic_mask_sha256=sha(mask),historical_mask=(sha(mask)=="9331534bc26928e66949644303bf1f4ae9b1185436f0090923a1f6dd6219da15"),
                historical_box_count=sum(202<=i%256<=227 and 91<=i//256<=153 for i in chrom))

def compare(root,out):
    logs={s:(out/(s+".log")).read_text(errors="replace") for s in ("reference","native")}
    if "new_renderer=0" not in logs["native"]: raise ValueError("native legacy renderer not established")
    # Independent native/original producer indices both denote the completed zero-based simulation.
    # No shift or historic CRC equality is imposed; this is a same-index census only.
    rows=[]
    p=root/"native/frames"
    q=root/"ref/state"
    native={}
    for f in range(4027,4180):
        w=(p/f"frame_{f:06d}_wram.bin").read_bytes()
        o=(p/f"frame_{f:06d}_oam.bin").read_bytes()
        c=(p/f"frame_{f:06d}_cgram.bin").read_bytes()
        if (len(w),len(o),len(c))!=(131072,544,512): raise ValueError("incomplete native provenance")
        native[f]=(w,o,c)
    for g in list(range(4028,4037))+list(range(4044,4053))+list(range(4172,4181)):
        f=g-1
        stem=q/f"phase_{g:06d}"
        def load(s): return stem.with_name(stem.name+"."+s).read_bytes()
        info=json.loads(load("info.json"))
        if (info["frame"],info["fb_frame"],info["fb_width"],info["fb_height"])!=(g,g,256,224):
            raise ValueError("original postrun/callback label mismatch")
        w,o,c=map(load,("wram.bin","oam.bin","cgram.bin"))
        if (len(w),len(o),len(c))!=(131072,544,512): raise ValueError("incomplete original provenance")
        a=(root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes()
        if score(a,load("fb.bgrx"))["wrong_rgb5"]: raise ValueError("postrun raster does not match callback")
        b=bmp(p/f"frame_{f:06d}.bmp")
        nw,no,nc=native[f]
        nearby=[]
        for n in range(max(4027,f-4),min(4179,f+4)+1):
            x,y,z=native[n]
            nearby.append(dict(offset=n-f,oam_differing_bytes=sum(i!=j for i,j in zip(o,y)),
                cgram_differing_bytes=sum(i!=j for i,j in zip(c,z)),
                wram_differing_bytes=sum(i!=j for i,j in zip(w,x)),
                native_medal_slots=[y[4*i+2] for i in (112,113,114)]))
        # No raw assets, saves or WRAM are published.
        rows.append(dict(frame=f,original_host_frame=g,original_sha256=sha(a),native_sha256=sha(b),
            original_menu=w[0x9f],native_menu=nw[0x9f],original_track=w[0xce],native_track=nw[0xce],
            original_in_race=w[0x313],native_in_race=nw[0x313],
            original_oam_sha256=sha(o),native_oam_sha256=sha(no),
            original_cgram_sha256=sha(c),native_cgram_sha256=sha(nc),
            original_medal_slots=[o[4*i+2] for i in (112,113,114)],
            native_medal_slots=[no[4*i+2] for i in (112,113,114)],
            nearby=nearby,**score(a,b)))
    (out/"comparison.json").write_text(json.dumps(dict(rows=rows,registration="original callback f and postrun f+1 cross-checked by RGB5; native completed index f; no beam equivalence claimed",scope="postrun snapshot and pre-OSD native raster; not effective scanline ownership",course_credit=0),indent=2))
def compare_onset(root,out,candidate=False):
    # Compare actual completed field labels, with the immediately previous
    # native field as a diagnostic only. No raw RAM or raster is retained.
    p=root/"native/frames"
    q=root/"ref/state"
    prev=None
    rows=[]
    def read_native(f):
        return tuple((p/f"frame_{f:06d}_{suffix}.bin").read_bytes()
                     for suffix in ("wram","oam","cgram"))
    def diff(a,b): return sum(i!=j for i,j in zip(a,b))
    def flags(w): return [w[0x9f],w[0xce],w[0x313]]
    def rgbhash(b):
        # Only normalized RGB5, excluding uninitialized fourth byte.
        return sha(bytes(c>>3 for i,c in enumerate(b) if i%4!=3))
    for f in range(3968,4052):
        stem=q/f"phase_{f+1:06d}"
        def load(s): return stem.with_name(stem.name+"."+s).read_bytes()
        info=json.loads(load("info.json"))
        if (info["frame"],info["fb_frame"],info["fb_width"],info["fb_height"])!=(f+1,f+1,256,224):
            raise ValueError("original label mismatch")
        orig=tuple(load(s+".bin") for s in ("wram","oam","cgram"))
        nat=read_native(f)
        if tuple(map(len,orig))!=(131072,544,512) or tuple(map(len,nat))!=(131072,544,512):
            raise ValueError("snapshot length mismatch")
        a=(root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes()
        b=bmp(p/f"frame_{f:06d}.bmp")
        if len(a)!=256*224*4 or rgbhash(a)!=rgbhash(load("fb.bgrx")):
            raise ValueError("callback raster mismatch")
        ah,bh=rgbhash(a),rgbhash(b)
        row=dict(frame=f,original_flags=flags(orig[0]),native_flags=flags(nat[0]),
                 same=[diff(x,y) for x,y in zip(orig,nat)],
                 same_rgb5=ah==bh)
        if prev is not None:
            row.update(previous=[diff(x,y) for x,y in zip(orig,prev[0])],
                       previous_flags=flags(prev[0][0]),previous_rgb5=ah==prev[1])
        if 3970 <= f <= 3975:
            row["nonstack_differences"] = [
                [i,x,y] for i,(x,y) in enumerate(zip(orig[0],nat[0]))
                if x!=y and not 0x100<=i<0x200]
        if f in (4031,4047):
            row["control"]=score(a,b)
        rows.append(row)
        prev=(nat,bh)
    by_f={r["frame"]:r for r in rows}
    if not candidate and (not by_f[4031]["control"]["historical_mask"] or by_f[4047]["control"]["wrong_rgb5"]):
        raise ValueError("historical positive/negative control lost")
    (out/"result-onset.json").write_text(json.dumps(dict(rows=rows,
        scope=("completed frame labels; integrated production upload transform" if candidate else "completed frame labels; previous native field diagnostic only; same route and observer-only patches"),
        course_credit=0),indent=2))


def patch_reference_cpu(core):
    p=core/"cpuexec.cpp"
    raw=p.read_bytes()
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!="ae00a5f3ad1e3c0edc97f5a65356b86459e8c4e0":
        raise ValueError("reference CPU source drift")
    replace_once(p,"void S9xMainLoop (void)\n{",r"""#include <stdio.h>
static int qa08_call_frame=-1;
static unsigned qa08_last_pc=0;
extern "C" void qa08_ref_spc(unsigned pc,unsigned long long cycle) {
    if (qa08_call_frame<3888 || qa08_call_frame>3891) return;
    fprintf(stderr,"QA08SPC %d %u %llu\n",qa08_call_frame,pc,cycle);
}
extern "C" void qa08_ref_timer(unsigned kind,unsigned adr,unsigned enable,unsigned target,unsigned phase,unsigned divider,unsigned counter,unsigned long long cycle) {
    if (qa08_call_frame<3800 || qa08_call_frame>3891) return;
    fprintf(stderr,"QA08TIMER %d %u %u %u %u %u %u %u %llu\n",qa08_call_frame,kind,adr,enable,target,phase,divider,counter,cycle);
}
extern "C" void qa08_ref_loop(int kind,unsigned pc,unsigned adr,unsigned value,unsigned aux,unsigned long long cycle) {
    if (qa08_call_frame<3890 || qa08_call_frame>3891 || pc<0x0487 || pc>0x04a7) return;
    fprintf(stderr,"QA08LOOP %d %d %u %u %u %u %llu\n",qa08_call_frame,kind,pc,adr,value,aux,cycle);
}
extern "C" void qa08_ref_handshake(int kind,int port,int value,unsigned pc,unsigned long long cycle) {
    if (qa08_call_frame<3888 || qa08_call_frame>3891) return;
    fprintf(stderr,"QA08HS %d %d %d %d %u %llu\n",qa08_call_frame,kind,port,value,pc,cycle);
}
void qa08_ref_port(int kind,int port,int value) {
    unsigned pc=qa08_last_pc&0x7fffff;
    if (qa08_call_frame<3800 || qa08_call_frame>3907 || pc<0x28080 || pc>0x28160) return;
    fprintf(stderr,"QA08PORT %d %d %06x %d %d %d %d 1\n",qa08_call_frame,kind,
        qa08_last_pc,(int)CPU.V_Counter,(int)CPU.Cycles,port,value);
}
static void qa08_path(int kind) {
    if (qa08_call_frame>=3888 && qa08_call_frame<=3892)
        fprintf(stderr,"QA08EARLY %d %d %06x %d %d\n",qa08_call_frame,kind,
            (unsigned)Registers.PBPC,(int)CPU.V_Counter,(int)CPU.Cycles);
    if (qa08_call_frame<3971 || qa08_call_frame>3976) return;
    fprintf(stderr,"QA08PATH %d %d %06x %d %d %u %u\n",
        qa08_call_frame,kind,(unsigned)Registers.PBPC,
        (int)CPU.V_Counter,(int)CPU.Cycles,
        (unsigned)Memory.RAM[0x9f],(unsigned)Memory.RAM[0x313]);
}
void S9xMainLoop (void)
{
    ++qa08_call_frame;
    qa08_path(1);""")
    replace_once(p,"\t\t\tif (CPU.PCBase)","            qa08_last_pc=Registers.PBPC;\n            qa08_path(0);\n\t\t\tif (CPU.PCBase)")
    replace_once(p,"\t\t\t\tS9xOpcode_NMI();","                qa08_path(2);\n\t\t\t\tS9xOpcode_NMI();")
    replace_once(p,"\tS9xPackStatus();","\tqa08_path(3);\n\tS9xPackStatus();")

def patch_native_cpu(root):
    p=root/"runner/src/cpu_trace.c"
    raw=p.read_bytes()
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!="b4decb805ceb2c6ec58339f156d0090f6bb3c27c":
        raise ValueError("native CPU trace source drift")
    replace_once(p,"void cpu_trace_block(CpuState *cpu, uint32_t pc24) {",r"""#include "snes/snes.h"
static unsigned qa08_last_pc=0;
void qa08_native_port(int kind,int port,int value,unsigned long long clock,int beam,int width) {
    extern int snes_frame_counter;
    unsigned pc=qa08_last_pc&0x7fffff;
    if (snes_frame_counter<3800 || snes_frame_counter>3907 || pc<0x28080 || pc>0x28160) return;
    fprintf(stderr,"QA08PORT %d %d %06x %d %llu %d %d %d\n",snes_frame_counter,kind,
        qa08_last_pc,beam,clock,port,value,width);
}
void cpu_trace_block(CpuState *cpu, uint32_t pc24) {
    { extern int snes_frame_counter;
      qa08_last_pc=pc24;
      if (snes_frame_counter>=3888 && snes_frame_counter<=3892 && g_snes)
          fprintf(stderr,"QA08EARLY %d 0 %06x %u %u %llu %llu\n",
              snes_frame_counter,(unsigned)pc24,(unsigned)g_snes->vPos,
              (unsigned)g_snes->hPos,(unsigned long long)cpu->master_cycles,
              (unsigned long long)g_snes->beamMasterLast);
      if (snes_frame_counter>=3971 && snes_frame_counter<=3976)
          fprintf(stderr,"QA08PATH %d 0 %06x %llu %u %u\n",
              snes_frame_counter,(unsigned)pc24,(unsigned long long)cpu->master_cycles,
              (unsigned)cpu->ram[0x9f],(unsigned)cpu->ram[0x313]);
    }""")

def verify_path(out):
    result={}
    for side in ("reference","native"):
        rows=[]
        for l in (out/(side+".log")).read_text(errors="replace").splitlines():
            if not l.startswith("QA08PATH "): continue
            t=l.split()
            if len(t)!=(8 if side=="reference" else 7): raise ValueError("path row width")
            rows.append([int(t[1]),int(t[2]),int(t[3],16),*map(int,t[4:])])
        if not rows or len(rows)>500000 or set(r[0] for r in rows)!=set(range(3971,3977)):
            raise ValueError("missing or oversized CPU path")
        changes=[]
        last=None
        for i,row in enumerate(rows):
            if row[-2:]!=last:
                changes.append(dict(row=row,prior=rows[max(0,i-12):i]))
                last=row[-2:]
        if not any(c["row"][-2]==132 for c in changes):
            raise ValueError("no menu transition in "+side+" path")
        result[side]=dict(count=len(rows),changes=changes,frames={
            str(f):sum(r[0]==f for r in rows) for f in range(3971,3977)})
    (out/"cpu-path-summary.json").write_text(json.dumps(result,indent=2))


def patch_reference_ports(core):
    p=core/"apu/apu.cpp"
    raw=p.read_bytes()
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!="3d0efb5aa92b4fce4c9f8e288cbd841a04d60ade":
        raise ValueError("reference APU source drift")
    replace_once(p,"uint8 S9xAPUReadPort(int port)","extern void qa08_ref_port(int,int,int);\nuint8 S9xAPUReadPort(int port)")
    replace_once(p,"    return ((uint8)SNES::smp.port_read(port & 3));",r"""    uint8 v=(uint8)SNES::smp.port_read(port & 3);
    qa08_ref_port(0,port&3,v);
    return v;""")
    replace_once(p,"void S9xAPUWritePort(int port, uint8 byte)",r"""extern void qa08_ref_port(int,int,int);
extern "C" void qa08_ref_handshake(int,int,int,unsigned,unsigned long long);
namespace SNES { extern unsigned long long qa08_smp_local_cycle(); }
void S9xAPUWritePort(int port, uint8 byte)""")
    replace_once(p,"    SNES::cpu.port_write(port & 3, byte);",r"""    SNES::cpu.port_write(port & 3, byte);
    qa08_ref_port(1,port&3,byte);
    qa08_ref_handshake(0,port&3,byte,0,SNES::qa08_smp_local_cycle());""")
    p=core/"apu/bapu/smp/core.cpp"
    raw=p.read_bytes()
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!="f5c2e6e6fe5cc086977adb9f1452f3b85148db15":
        raise ValueError("reference SMP source drift")
    replace_once(p,"void SMP::tick() {",r"""static unsigned long long qa08_smp_local;
static unsigned qa08_loop_pc;
extern "C" void qa08_ref_loop(int,unsigned,unsigned,unsigned,unsigned,unsigned long long);
extern "C" void qa08_ref_timer(unsigned,unsigned,unsigned,unsigned,unsigned,unsigned,unsigned,unsigned long long);
unsigned long long qa08_smp_local_cycle() { return qa08_smp_local; }
extern "C" void qa08_ref_handshake(int,int,int,unsigned,unsigned long long);
void SMP::tick() {
  ++qa08_smp_local;""")
    replace_once(p,"void SMP::tick(unsigned clocks) {","void SMP::tick(unsigned clocks) {\n  qa08_smp_local += clocks;")
    replace_once(p,"    opcode_number = op_readpc();",r"""    qa08_loop_pc=regs.pc;
    if (qa08_loop_pc>=0x0487 && qa08_loop_pc<=0x04a7)
      qa08_ref_loop(0,qa08_loop_pc,(unsigned)regs.p,
        (regs.B.a==0)|((regs.x==0)<<1)|((regs.B.y==0)<<2),status.dsp_addr,qa08_smp_local);
    qa08_ref_spc(regs.pc,qa08_smp_local);
    opcode_number = op_readpc();""")
    replace_once(p,'extern "C" void qa08_ref_handshake(int,int,int,unsigned,unsigned long long);', 'extern "C" void qa08_ref_handshake(int,int,int,unsigned,unsigned long long);\nextern "C" void qa08_ref_spc(unsigned,unsigned long long);')
    replace_once(p,"  if((addr & 0xfff0) == 0x00f0) return mmio_read(addr);",r"""  if((addr & 0xfff0) == 0x00f0) {
    if (addr==0xff) qa08_ref_timer(0,addr,timer2.enable,timer2.target,timer2.stage1_ticks,timer2.stage2_ticks,timer2.stage3_ticks,qa08_smp_local);
    uint8 v=mmio_read(addr);
    if (qa08_loop_pc>=0x0487 && qa08_loop_pc<=0x04a7)
      qa08_ref_loop(1,qa08_loop_pc,addr,v==0,addr==0xf3?status.dsp_addr:0,qa08_smp_local);
    if (addr>=0xf4 && addr<=0xf7) qa08_ref_handshake(1,addr-0xf4,v,regs.pc,qa08_smp_local);
    return v;
  }""")
    replace_once(p,"  return apuram[addr];",r"""  uint8 v=apuram[addr];
  if (qa08_loop_pc>=0x0487 && qa08_loop_pc<=0x04a7)
    qa08_ref_loop(1,qa08_loop_pc,addr,v==0,0,qa08_smp_local);
  return v;""")
    replace_once(p,"  if((addr & 0xfff0) == 0x00f0) mmio_write(addr, data);",r"""  if((addr & 0xfff0) == 0x00f0) mmio_write(addr, data);
  if (addr==0xf1 || addr==0xfc) qa08_ref_timer(1,addr,timer2.enable,timer2.target,timer2.stage1_ticks,timer2.stage2_ticks,timer2.stage3_ticks,qa08_smp_local);
  if (addr>=0xf4 && addr<=0xf7) qa08_ref_handshake(2,addr-0xf4,data,regs.pc,qa08_smp_local);
  if (qa08_loop_pc>=0x0487 && qa08_loop_pc<=0x04a7)
    qa08_ref_loop(2,qa08_loop_pc,addr,data==0,addr==0xf3?status.dsp_addr:0,qa08_smp_local);""")

def patch_native_ports(root):
    apu=root/"runner/src/snes/apu.c"
    replace_once(apu,"void apu_writePortNow(Apu* apu, uint8_t port, uint8_t val) {",r"""static void qa08_native_handshake(Apu* apu,int kind,int port,int value) {
  extern int snes_frame_counter;
  if (snes_frame_counter<3888 || snes_frame_counter>3891) return;
  fprintf(stderr,"QA08HS %d %d %d %d %u %llu\n",snes_frame_counter,kind,port,value,
      (unsigned)apu->spc->pc,(unsigned long long)apu->portClock);
}
void apu_writePortNow(Apu* apu, uint8_t port, uint8_t val) {""")
    replace_once(apu,"  apu->inPorts[port] = val;","  apu->inPorts[port] = val;\n  qa08_native_handshake(apu,0,port,val);")
    replace_once(apu,"      uint8_t v = apu->inPorts[adr - 0xf4];","      uint8_t v = apu->inPorts[adr - 0xf4];\n      qa08_native_handshake(apu,1,adr-0xf4,v);")
    replace_once(apu,"      apu->outPorts[adr - 0xf4] = val;","      apu->outPorts[adr - 0xf4] = val;\n      qa08_native_handshake(apu,2,adr-0xf4,val);")
    replace_once(apu,"    apu->cpuCyclesLeft = spc_runOpcode(apu->spc);",r"""    { extern int snes_frame_counter;
      if (snes_frame_counter>=3888 && snes_frame_counter<=3891)
        fprintf(stderr,"QA08SPC %d %u %llu\n",snes_frame_counter,
          (unsigned)apu->spc->pc,(unsigned long long)apu->portClock); }
    apu->cpuCyclesLeft = spc_runOpcode(apu->spc);""")
    # Timer register snapshots only; before destructive read and after actual write.
    replace_once(apu,"uint8_t apu_cpuRead(Apu* apu, uint16_t adr) {",r"""static void qa08_native_timer(Apu* apu,unsigned kind,unsigned adr) {
  extern int snes_frame_counter;
  if (snes_frame_counter<3800 || snes_frame_counter>3891) return;
  Timer *t=&apu->timer[2];
  fprintf(stderr,"QA08TIMER %d %u %u %u %u %u %u %u %llu\n",snes_frame_counter,kind,adr,(unsigned)t->enabled,(unsigned)t->target,(unsigned)t->cycles,(unsigned)t->divider,(unsigned)t->counter,(unsigned long long)apu->portClock);
}
uint8_t apu_cpuRead(Apu* apu, uint16_t adr) {
  if (adr==0xff) qa08_native_timer(apu,0,adr);""")
    replace_once(apu,"  apu->ram[adr] = val;", "  if (adr==0xf1 || adr==0xfc) qa08_native_timer(apu,1,adr);\n  apu->ram[adr] = val;")
    spc=root/"runner/src/snes/spc.c"
    replace_once(spc,"static uint8_t spc_read(Spc* spc, uint16_t adr) {\n  return apu_cpuRead(spc->apu, adr);\n}",r"""static unsigned qa08_loop_pc;
static void qa08_native_loop(Spc* spc,int kind,unsigned adr,unsigned value,unsigned aux) {
  extern int snes_frame_counter;
  if (snes_frame_counter<3890 || snes_frame_counter>3891 || qa08_loop_pc<0x0487 || qa08_loop_pc>0x04a7) return;
  fprintf(stderr,"QA08LOOP %d %d %u %u %u %u %llu\n",snes_frame_counter,kind,qa08_loop_pc,adr,value,aux,(unsigned long long)spc->apu->portClock);
}
static uint8_t spc_read(Spc* spc, uint16_t adr) {
  uint8_t v=apu_cpuRead(spc->apu, adr);
  qa08_native_loop(spc,1,adr,v==0,adr==0xf3?spc->apu->dspAdr:0);
  return v;
}""")
    replace_once(spc,"  apu_cpuWrite(spc->apu, adr, val);",r"""  apu_cpuWrite(spc->apu, adr, val);
  qa08_native_loop(spc,2,adr,val==0,adr==0xf3?spc->apu->dspAdr:0);""")
    replace_once(spc,"  uint8_t opcode = spc_readOpcode(spc);",r"""  qa08_loop_pc=spc->pc;
  qa08_native_loop(spc,0,spc_getFlags(spc),
    (spc->a==0)|((spc->x==0)<<1)|((spc->y==0)<<2),spc->apu->dspAdr);
  uint8_t opcode = spc_readOpcode(spc);""")
    rtl=root/"runner/src/common_rtl.c"
    replace_once(rtl,"    uint64_t guest_cycle = rtl_apu_guest_cycle();",r"""    uint64_t guest_cycle = rtl_apu_guest_cycle();
    { extern void qa08_native_port(int,int,int,unsigned long long,int,int);
      qa08_native_port(1,port,val,(unsigned long long)g_cpu.master_cycles,
          ((int)g_snes->vPos<<16)|(unsigned)g_snes->hPos,1); }""")
    a="    hi = rtl_apu_port_observers_read(reg + 1, hi);"
    replace_once(rtl,a,a+r"""
    { extern void qa08_native_port(int,int,int,unsigned long long,int,int);
      int beam=((int)g_snes->vPos<<16)|(unsigned)g_snes->hPos;
      qa08_native_port(0,reg&3,lo,(unsigned long long)g_cpu.master_cycles,beam,2);
      qa08_native_port(0,(reg+1)&3,hi,(unsigned long long)g_cpu.master_cycles,beam,2); }""")
    p=root/"runner/src/snes/snes.c"
    a="    audio_trace_on_cpu_port_read((uint8_t)(adr & 0x3), v);"
    replace_once(p,a,a+r"""
    { extern void qa08_native_port(int,int,int,unsigned long long,int,int);
      extern CpuState g_cpu;
      qa08_native_port(0,adr&3,v,(unsigned long long)g_cpu.master_cycles,
          ((int)snes->vPos<<16)|(unsigned)snes->hPos,1); }""")

def verify_ports(logdir,out):
    result={}
    pair_bytes={}
    for side in ("reference","native"):
        rows=[]
        for l in (logdir/(side+".log")).read_text(errors="replace").splitlines():
            if not l.startswith("QA08PORT "): continue
            t=l.split()
            if len(t)!=9: raise ValueError("port row width")
            row=[int(t[1]),int(t[2]),int(t[3],16),*map(int,t[4:])]
            if not (3900<=row[0]<=3975 and row[1] in (0,1) and 0<=row[5]<4 and 0<=row[6]<256 and row[7] in (1,2)):
                raise ValueError("invalid port row")
            rows.append(row)
        (out/(side+"-upload-timing.json")).write_text(json.dumps([r[:6]+r[7:] for r in rows],separators=(",",":")))
        upload=[r for r in rows if 0x282a5<=(r[2]&0x7fffff)<=0x28336]
        writes=[r for r in upload if r[1]==1]
        reads=[r for r in upload if r[1]==0]
        if not (100<=len(writes)<=500000 and len(reads)>=100 and len(rows)<=500000):
            raise ValueError("insufficient or oversized upload port chronology")
        # A first event at the capture boundary is not evidence of entry.
        if upload[0][0] <= 3900:
            raise ValueError("upload start clipped by capture boundary")
        bulk=[r for r in writes if (r[2]&0xffff) in (0x82ef,0x82f2,0x82f6)]
        if not bulk or len(bulk)%2 or any((a[5],b[5])!=(3,2) for a,b in zip(bulk[::2],bulk[1::2])):
            raise ValueError("bulk upload write pairing invalid")
        pair_bytes[side]=[(a[6],b[6]) for a,b in zip(bulk[::2],bulk[1::2])]
        from collections import Counter
        def gap(a,b):
            return b[4]-a[4] if side=="native" else (b[3]-a[3])*1364+b[4]-a[4]
        gaps=Counter(gap(a,b) for a,b in zip(bulk[::2],bulk[1::2]) if a[0]==b[0] and (side=="native" or a[3]==b[3]))
        alias_gaps={}
        for a,b in zip(bulk[::2],bulk[1::2]):
            if a[0]==b[0] and (side=="native" or a[3]==b[3]):
                alias_gaps.setdefault(f"{a[2]>>16:02X}",Counter())[gap(a,b)]+=1
        clean=lambda r:r[:6]+r[7:]
        result[side]=dict(total=len(rows),upload_reads=len(reads),upload_writes=len(writes),
                          first_upload=clean(upload[0]),last_upload=clean(upload[-1]),
                          first_bulk=clean(bulk[0]),last_bulk=clean(bulk[-1]),bulk_pairs=len(bulk)//2,
                          within_pair_gap_counts=dict(gaps),
                          within_pair_gap_counts_by_bank={bank:dict(c) for bank,c in alias_gaps.items()},
                          write_counts={str(f):sum(r[0]==f for r in writes) for f in range(3900,3976)},
                          lane_hashes={str(p):sha(bytes(r[6] for r in writes if r[5]==p)) for p in range(4)})
    a,b=pair_bytes["reference"],pair_bytes["native"]
    prefix=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)))
    suffix=next((i for i,(x,y) in enumerate(zip(reversed(a),reversed(b))) if x!=y),min(len(a),len(b)))
    result["pair_comparison"]=dict(exact=a==b,common_prefix=prefix,common_suffix=suffix,
        equal_at_same_index=sum(x==y for x,y in zip(a,b)),
        hashes={side:sha(bytes(v for pair in pairs for v in pair)) for side,pairs in pair_bytes.items()})
    (out/"upload-port-summary.json").write_text(json.dumps(result,indent=2))

def patch_upload_candidate(game):
    # The same ROM address has separately emitted slow/fast bank aliases.
    # The first candidate repaired 82 but the trace proved 02 is the hot alias.
    for filename, bank, expected in (("bank82_part00_v2.c", "82", 1),
                                     ("bank02_v2.c", "02", 11)):
        p=game/"src/gen"/filename
        src=p.read_text()
        # The slow bank has eleven cloned blocks in distinct functions.
        # Require every known clone, and its adjacent fallthrough label.
        pattern=r"^  L_82EF_M1X0:\n(?:(?!^  L_)[\s\S])*?(?=^  L_82FC_M1X0:\n)"
        matches=list(re.finditer(pattern,src,re.M))
        if len(matches)!=expected or src.count("  L_82EF_M1X0:\n")!=expected:
            raise ValueError(f"{bank}: upload block clone census drift")
        for m in reversed(matches):
            block=patch_upload_block(m[0],bank)
            src=src[:m.start()]+block+src[m.end():]
        p.write_text(src)
        print(f"{bank}:82EF: {expected} clone(s), 24 base CPU cycles each; 13 fetch bytes, 6 data bytes, 5 internal cycles; pointer read once; dynamic DP/branch unchanged")

def patch_upload_block(block, bank):
    if block.count(f"cpu_trace_block(cpu, 0x{bank}82EF);")!=1:
        raise ValueError("upload bank alias identity drift")
    # Normalize only the three local SSA names for shared exact guards.
    names=list(dict.fromkeys(re.findall(r"\b_v\d+\b",block)))
    if len(names)!=3:
        raise ValueError("upload SSA identity drift")
    canonical=dict(zip(names,("_v21","_v22","_v23")))
    reverse={v:k for k,v in canonical.items()}
    block=re.sub(r"\b_v\d+\b",lambda m:canonical[m[0]],block)
    speed="((g_memsel && (cpu->PB & 0x80)) ? 6 : 8)"
    lump=f"    cpu->master_cycles += 13 * {speed} + 12;\n"
    def one(old,new):
        nonlocal block
        if block.count(old)!=1:
            raise ValueError("upload block anchor drift: "+old[:100])
        block=block.replace(old,new,1)
    if block.count("    cpu->cycles += 24;\n")!=1:
        raise ValueError("unexpected upload block base cycles")
    one(lump,"    cpu->master_cycles += 1 * "+speed+" + 12;\n")
    # XBA (3), LDA [dp],Y (6), STA abs (4), XBA (3),
    # STA abs (4), INY (2), BNE (2); total 24 before dynamic penalties.
    one("    if (cpu->D & 0xFF)", "    cpu->master_cycles += 2 * "+speed+";\n    if (cpu->D & 0xFF)")
    lines=block.splitlines(keepends=True)
    matches=[line for line in lines if line.startswith("    uint8 _v21 = cpu_read8_paced(")]
    if len(matches)!=1 or matches[0].count("cpu_read16_paced(")!=2 or matches[0].count("cpu_read8_paced(")!=3 or matches[0].count("0x0063")!=4:
        raise ValueError("expected duplicated pointer expression absent")
    one(matches[0], """    uint16 qa08_dp = (uint16)(cpu->D + 0x0063);
    uint16 qa08_lo = cpu_read16_paced(cpu, 0x00, qa08_dp);
    uint8 qa08_hi = cpu_read8_paced(cpu, 0x00, (uint16)(qa08_dp + 2));
    uint32 qa08_ea = (((uint32)qa08_hi << 16) | qa08_lo) + (uint32)cpu->Y;
    uint8 _v21 = cpu_read8_paced(cpu, (uint8)(qa08_ea >> 16), (uint16)qa08_ea);
""")
    one("    uint16 _v22 = cpu_read_a16(cpu);", "    cpu->master_cycles += 3 * "+speed+";\n    uint16 _v22 = cpu_read_a16(cpu);")
    one("    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2143), _v22);\n", "    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2143), _v22);\n    cpu->master_cycles += 1 * "+speed+" + 12;\n")
    one("    uint16 _v23 = cpu_read_a16(cpu);", "    cpu->master_cycles += 3 * "+speed+";\n    uint16 _v23 = cpu_read_a16(cpu);")
    one("    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2142), _v23);\n", "    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2142), _v23);\n    cpu->master_cycles += 1 * "+speed+" + 6;\n")
    one("    if (cpu->_flag_Z == 0)", "    cpu->master_cycles += 2 * "+speed+";\n    if (cpu->_flag_Z == 0)")
    if block.count("cpu_read16_paced(")!=1 or block.count("cpu_read8_paced(")!=2 or block.count("cpu_write8_paced(")!=2:
        raise ValueError("unexpected corrected upload data accesses")
    if block.count("cpu->master_cycles +=")!=9:
        raise ValueError("unexpected corrected static/dynamic clocks")
    return re.sub(r"\b_v\d+\b",lambda m:reverse[m[0]],block)

def verify_early(out):
    # Reference records every opcode; native records generated block entries.
    # Restrict reference to observed native PC addresses, normalize only bank
    # mirror bit, and require unique ordered context in both traces. Absence
    # of an anchor is inconclusive, not evidence of a missing guest opcode.
    from collections import Counter, defaultdict
    records={}
    result={}
    for side in ("reference","native"):
        rows=[]
        for line in (out/(side+".log")).read_text(errors="replace").splitlines():
            if not line.startswith("QA08EARLY "): continue
            t=line.split()
            if len(t)!=(6 if side=="reference" else 8):
                raise ValueError("invalid early chronology width")
            row=[int(t[1]),int(t[2]),int(t[3],16),*map(int,t[4:])]
            if not (3888<=row[0]<=3892 and row[1] in (0,1,2,3) and 0<=row[3]<=262 and 0<=row[4]<=1500):
                raise ValueError("invalid early beam position")
            rows.append(row)
        if not rows or len(rows)>300000 or set(r[0] for r in rows)!=set(range(3888,3893)):
            raise ValueError("missing or oversized early trace")
        result[side]={"total":len(rows),"event_counts":dict(Counter(r[1] for r in rows)),
                      "fields":{str(f):sum(r[0]==f for r in rows) for f in range(3888,3893)}}
        records[side]=[r for r in rows if r[1]==0]
    native_pcs={r[2]&0x7fffff for r in records["native"]}
    records["reference"]=[r for r in records["reference"] if (r[2]&0x7fffff) in native_pcs]
    def contexts(rows):
        pcs=[r[2]&0x7fffff for r in rows]
        occurrences=defaultdict(list)
        for i in range(len(pcs)-7):
            occurrences[tuple(pcs[i:i+8])].append(i)
        return {k:v[0] for k,v in occurrences.items() if len(v)==1}
    a,b=records["reference"],records["native"]
    ac,bc=contexts(a),contexts(b)
    anchors=[]
    for key,i in sorted(ac.items(),key=lambda kv:kv[1]):
        if key not in bc: continue
        j=bc[key]
        x,y=a[i],b[j]
        anchors.append(dict(original_index=i,native_index=j,context=[f"{pc:06x}" for pc in key],
                            original=x,native=y,
                            same_field=x[0]==y[0],
                            nominal_beam_delta=(y[3]-x[3])*1364+y[4]-x[4],
                            native_unconsumed_master_clocks=y[5]-y[6]))
    # Preserve all unique anchors; report frame pair counts and order breaks
    # explicitly, rather than assuming any repeated-loop alignment.
    result["comparison"]={"reference_filtered":len(a),"native_entries":len(b),
        "unique_context_matches":len(anchors),
        "frame_pairs":dict(Counter(f"{v['original'][0]}:{v['native'][0]}" for v in anchors)),
        "order_breaks":sum(x["native_index"]>=y["native_index"] for x,y in zip(anchors,anchors[1:])),
        "scope":"8 consecutive canonical PC entries unique in each filtered stream; actual native beam and unconsumed master clocks recorded separately; nominal within-field beam delta is diagnostic only"}
    (out/"preupload-path-summary.json").write_text(json.dumps(result,indent=2))
    (out/"preupload-unique-anchors.json").write_text(json.dumps(anchors,separators=(",",":")))


def verify_preamble(logdir,out):
    from collections import Counter
    result={}
    payloads={}
    for side in ("reference","native"):
        rows=[]
        for l in (logdir/(side+".log")).read_text(errors="replace").splitlines():
            if not l.startswith("QA08PORT "): continue
            t=l.split()
            if len(t)!=9: raise ValueError("port row width")
            row=[int(t[1]),int(t[2]),int(t[3],16),*map(int,t[4:])]
            if not (3800<=row[0]<=3907 and row[1] in (0,1) and 0x28080<=(row[2]&0x7fffff)<=0x28160 and 0<=row[5]<4 and 0<=row[6]<256 and row[7] in (1,2)):
                raise ValueError("invalid preamble port row")
            rows.append(row)
        if not rows or len(rows)>500000 or rows[0][0]==3800:
            raise ValueError("preamble capture empty, oversized or clipped")
        writes=[(i,r) for i,r in enumerate(rows) if r[1]==1 and 0x80d1<=(r[2]&0xffff)<=0x80da]
        if not writes or len(writes)%2 or any((a[1][5],b[1][5])!=(1,0) for a,b in zip(writes[::2],writes[1::2])):
            raise ValueError("preamble write pairing invalid")
        payloads[side]=[(a[1][6],b[1][6]) for a,b in zip(writes[::2],writes[1::2])]
        def pos(r):
            return r[4] if side=="native" else r[3]*1364+r[4]
        def clean(r):
            return r[:6]+r[7:]
        pairs=[]
        for k,((i,a),(j,b)) in enumerate(zip(writes[::2],writes[1::2])):
            end=writes[2*k+2][0] if 2*k+2<len(writes) else len(rows)
            polls=[r for r in rows[j+1:end] if r[1]==0 and r[5]==0 and (r[2]&0xffff)==0x80db]
            pairs.append(dict(index=k,first=clean(a),second=clean(b),
                gap=pos(b)-pos(a) if a[0]==b[0] and (side=="native" or a[3]==b[3]) else None,
                polls=len(polls),ack=(polls[-1][6]==b[6]) if polls else None,
                first_poll=clean(polls[0]) if polls else None,last_poll=clean(polls[-1]) if polls else None))
        result[side]=dict(total=len(rows),first=clean(rows[0]),last=clean(rows[-1]),
            pair_count=len(pairs),write_hash=sha(bytes(v for pair in payloads[side] for v in pair)),
            gaps=dict(Counter(str(p["gap"]) for p in pairs)),
            poll_counts=dict(Counter(str(p["polls"]) for p in pairs)),
            pair_fields=dict(Counter(str(p["first"][0]) for p in pairs)),
            ack_count=sum(p["ack"] is True for p in pairs))
        (out/(side+"-preamble-pairs.json")).write_text(json.dumps(pairs,separators=(",",":")))
    a,b=payloads["reference"],payloads["native"]
    result["comparison"]=dict(exact=a==b,common_prefix=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b))),equal_at_same_index=sum(x==y for x,y in zip(a,b)),scope="Raw values ephemeral; ordered write digest and timing retained. Last poll before next pair may include final unrelated polls, so ack is diagnostic.")
    (out/"preamble-port-summary.json").write_text(json.dumps(result,indent=2))


def verify_handshake(logdir,out):
    from collections import Counter
    result={}
    for side in ("reference","native"):
        rows=[]
        polls=[]
        for l in (logdir/(side+".log")).read_text(errors="replace").splitlines():
            if l.startswith("QA08HS "):
                t=l.split()
                if len(t)!=7: raise ValueError("handshake row width")
                row=list(map(int,t[1:]))
                if not (3888<=row[0]<=3891 and 0<=row[1]<=2 and 0<=row[2]<=3 and 0<=row[3]<=255 and 0<=row[4]<=65535 and row[5]>=0):
                    raise ValueError("handshake row range")
                rows.append(row)
            elif l.startswith("QA08PORT "):
                t=l.split()
                if (int(t[3],16)&0x7fffff)==0x28097 and int(t[2])==0:
                    polls.append([int(t[1]),int(t[2]),int(t[3],16),*map(int,t[4:])])
        if not rows or len(rows)>500000 or not polls:
            raise ValueError("missing or oversized handshake data")
        if any(a[5]>b[5] for a,b in zip(rows,rows[1:])):
            raise ValueError("handshake clocks not monotonic")
        reset=next(i for i,r in enumerate(rows) if r[0]==3890 and r[1:4]==[0,0,255])
        ready0=next(i for i in range(reset+1,len(rows)) if rows[i][1:4]==[2,0,170])
        ready1=next(i for i in range(reset+1,len(rows)) if rows[i][1:4]==[2,1,187])
        ready=max(ready0,ready1)
        observed=next((i for i in range(reset+1,ready+1) if rows[i][1:4]==[1,0,255]),None)
        def clean(r): return r[:3]+r[4:]
        window=rows[reset:ready+1]
        result[side]=dict(count=len(rows),reset=clean(rows[reset]),ready0=clean(rows[ready0]),
          ready1=clean(rows[ready1]),reset_read=clean(rows[observed]) if observed is not None else None,
          elapsed_to_ready=rows[ready][5]-rows[reset][5],
          elapsed_reset_to_read=rows[observed][5]-rows[reset][5] if observed is not None else None,
          elapsed_read_to_ready=rows[ready][5]-rows[observed][5] if observed is not None else None,
          events=dict(Counter(str(r[1]) for r in window)),
          ordered_event_digest=sha(bytes(v for r in window for v in r[1:4])),
          cpu_poll_count=len(polls),cpu_poll_port_counts=dict(Counter(str(r[5]) for r in polls)),
          cpu_poll_ready_counts=dict(Counter(str(r[5]) for r in polls if (r[5],r[6]) in ((0,170),(1,187)))),
          cpu_first_poll=polls[0][:6]+polls[0][7:],cpu_last_poll=polls[-1][:6]+polls[-1][7:])
        (out/(side+"-handshake-events.json")).write_text(json.dumps([clean(r) for r in window],separators=(",",":")))
    result["scope"]="Local executed SMP ticks versus native portClock; only relative intervals, not absolute cross-engine phase. Raw values ephemeral; command/read/ready predicates computed on runner; redacted events retained."
    (out/"handshake-summary.json").write_text(json.dumps(result,indent=2))

def verify_spc_path(logdir,out):
    from collections import Counter
    paths={}
    summary={}
    for side in ("reference","native"):
        events=json.loads((out/(side+"-handshake-events.json")).read_text())
        assert len(events)==11 and events[0][1:3]==[0,0]
        rows=[]
        for line in (logdir/(side+".log")).open():
            if not line.startswith("QA08SPC "): continue
            t=line.split()
            if len(t)!=4: raise ValueError("SPC trace width")
            frame,pc,clock=map(int,t[1:])
            if not 3888<=frame<=3891 or not 0<=pc<=65535 or clock<0: raise ValueError("SPC trace range")
            if rows and clock<=rows[-1][1]: raise ValueError("SPC trace not strictly increasing")
            rows.append((pc,clock))
        if not 0<len(rows)<500000: raise ValueError("SPC trace missing or oversized")
        # Boundary instruction may straddle the observed port access. Exclude it.
        cuts=[events[i][-1] for i in (1,4,6,8,10)]
        if rows[0][1]>cuts[0] or rows[-1][1]<cuts[-1]: raise ValueError("SPC trace boundary missing")
        segments=[]
        for lo,hi in zip(cuts,cuts[1:]):
            inside=[(pc,c) for pc,c in rows if lo<c<hi]
            if not inside and hi-lo>20: raise ValueError("empty long SPC segment")
            counts=Counter(pc for pc,c in inside)
            times=Counter()
            for (pc,c),(_,nxt) in zip(inside,inside[1:]):
                times[pc,nxt-c]+=1
            segments.append((inside,counts,times))
        paths[side]=segments
        summary[side]={"rows":len(rows),"segment_clocks":[b-a for a,b in zip(cuts,cuts[1:])]}
    comparisons=[]
    for (r,rc,rt),(n,nc,nt) in zip(paths["reference"],paths["native"]):
        rp=[pc for pc,c in r]; np=[pc for pc,c in n]
        prefix=next((i for i,(a,b) in enumerate(zip(rp,np)) if a!=b),min(len(rp),len(np)))
        diff=sorted(((pc,rc[pc],nc[pc]) for pc in rc.keys()|nc.keys() if rc[pc]!=nc[pc]),key=lambda x:-abs(x[1]-x[2]))
        timing=sorted(((pc,gap,rt[pc,gap],nt[pc,gap]) for pc,gap in rt.keys()|nt.keys() if rt[pc,gap]!=nt[pc,gap]),key=lambda x:-abs(x[2]-x[3]))
        comparisons.append({"entries":[len(rp),len(np)],"equal_prefix":prefix,"equal_sequence":rp==np,
            "first_divergence":[rp[prefix:prefix+8],np[prefix:prefix+8]],"count_differences":diff[:40],
            "instruction_gap_count_differences":timing[:40]})
    summary["comparison"]=comparisons
    summary["scope"]="PC entry counts and local cycle gaps inside four port-event intervals; boundary instructions excluded, raw trace not published."
    (out/"spc-path-summary.json").write_text(json.dumps(summary,indent=2))

def verify_loop(logdir,out):
    from collections import Counter
    result={}
    for side in ("reference","native"):
        events=json.loads((out/(side+"-handshake-events.json")).read_text())
        lo,hi=events[4][-1],events[6][-1]
        rows=[]
        for line in (logdir/(side+".log")).open():
            if not line.startswith("QA08LOOP "): continue
            t=line.split()
            if len(t)!=8: raise ValueError("loop trace width")
            f,k,pc,adr,value,aux,c=map(int,t[1:])
            if not (3890<=f<=3891 and 0<=k<=2 and 0x487<=pc<=0x4a7 and 0<=adr<=65535 and 0<=aux<=255 and 0<=value<=(7 if k==0 else 1)):
                raise ValueError("loop trace range")
            if lo<c<hi: rows.append((k,pc,adr,value,aux,c-lo))
        if not 0<len(rows)<100000: raise ValueError("loop trace empty or oversized")
        if any(a[-1]>b[-1] for a,b in zip(rows,rows[1:])): raise ValueError("loop clock order")
        # Record entry flags/zero predicates and actual operand accesses, never raw bytes.
        # Fetches excluded by address relative to instruction PC; dummy accesses may differ.
        entries=Counter(pc for k,pc,adr,v,aux,c in rows if k==0)
        stats={}
        for k,pc,adr,v,aux,c in rows:
            if k==1 and pc<=adr<=pc+2: continue
            key=(k,pc,adr,aux)
            stat=stats.setdefault(key,{"count":0,"predicates":Counter(),"first":c,"last":c})
            stat["count"]+=1
            stat["predicates"][v]+=1
            stat["last"]=c
        if not entries[0x48b] or not entries[0x48d]: raise ValueError("target loop absent")
        result[side]={"interval_clocks":hi-lo,"entry_counts":dict(entries),
          "groups":[{"kind":k,"pc":pc,"address_or_flags":adr,"dsp_selector":aux,**stat}
                    for (k,pc,adr,aux),stat in sorted(stats.items())]}
    result["scope"]="Reset-response to port2 interval; entry predicates are A/X/Y zero bit mask, bus predicates are zero/nonzero; actual access addresses, no additional reads. Instruction fetch addresses excluded; native atomic opcode accesses and reference cycle accesses are not absolute-phase equivalent."
    (out/"spc-loop-summary.json").write_text(json.dumps(result,indent=2))

def verify_timer(logdir,out):
    result={}
    for side in ("reference","native"):
        events=json.loads((out/(side+"-handshake-events.json")).read_text())
        lo,hi=events[4][-1],events[6][-1]
        rows=[]
        for line in (logdir/(side+".log")).open():
            if not line.startswith("QA08TIMER "): continue
            t=line.split()
            if len(t)!=10: raise ValueError("timer trace width")
            f,k,adr,en,target,phase,divider,counter,c=map(int,t[1:])
            if not (3800<=f<=3891 and ((k==0 and adr==255) or (k==1 and adr in (241,252))) and en in (0,1) and 0<=target<=255 and 0<=phase<=255 and 0<=divider<=255 and 0<=counter<=15):
                raise ValueError("timer trace range")
            rows.append([f,k,adr,en,target,phase,divider,counter,c-lo])
        if not 0<len(rows)<200000 or any(a[-1]>b[-1] for a,b in zip(rows,rows[1:])):
            raise ValueError("timer trace missing, oversized or unordered")
        reads=[r for r in rows if r[1]==0 and 0<r[-1]<hi-lo]
        if len(reads)<2 or reads[-1][7]==0: raise ValueError("missing timer polling exit")
        field_stats={}
        for row in rows:
            if row[1]!=0 or row[-1]>0: continue
            stat=field_stats.setdefault(row[0],{"reads":0,"nonzero_reads":0,"counter_sum":0,"first":row,"last":row})
            stat["reads"]+=1
            stat["nonzero_reads"]+=int(row[7]!=0)
            stat["counter_sum"]+=row[7]
            stat["last"]=row
        result[side]={"total":len(rows),"interval_clocks":hi-lo,
          "preceding_field_read_stats":field_stats,
          "columns":["field","kind","address","enabled","target","phase","divider","counter_before_clear","relative_clock"],
          "preceding_control_writes":[r for r in rows if r[1]==1 and r[-1]<=0][-16:],
          "preceding_reads":[r for r in rows if r[1]==0 and r[-1]<=0][-16:],
          "interval_control_writes":[r for r in rows if r[1]==1 and 0<r[-1]<hi-lo],
          "interval_reads":reads,
          "targets":sorted(set(r[4] for r in reads)),
          "first":reads[0],"last":reads[-1]}
    # Compare actual prior CPU command deliveries, without exporting command bytes.
    # Associate each timer read with the latest instruction entry, not the
    # post-fetch PC. Native atomic accesses and reference bus ticks differ.
    from bisect import bisect_right
    histories={}
    for side in ("reference","native"):
        events=json.loads((out/(side+"-handshake-events.json")).read_text())
        reset=events[0][-1]
        origin=events[4][-1]
        commands=[]
        pcs=[]
        clocks=[]
        for line in (logdir/(side+".log")).open():
            if line.startswith("QA08HS "):
                f,k,port,value,pc,c=map(int,line.split()[1:])
                if k==0 and c<reset:
                    commands.append((port,value,c-origin))
            elif line.startswith("QA08SPC "):
                f,pc,c=map(int,line.split()[1:])
                pcs.append(pc)
                clocks.append(c)
        histories[side]=commands[-64:]
        for row in result[side]["preceding_reads"]:
            i=bisect_right(clocks,origin+row[-1])-1
            row.append(pcs[i] if i>=0 else None)
        result[side]["preceding_read_columns"]=result[side]["columns"]+["latest_instruction_entry_pc"]
        result[side]["preceding_command_count"]=len(commands)
        # Characterize autonomous driver work between actual timer reads.
        # Only retain aggregate PC counts and clock spans, not raw instruction data.
        from collections import Counter
        from bisect import bisect_left
        recent=[]
        for line in (logdir/(side+".log")).open():
            if not line.startswith("QA08TIMER "): continue
            f,k,adr,en,target,phase,divider,counter,c=map(int,line.split()[1:])
            if k==0 and f>=3888 and c<origin:
                recent.append((c,divider,counter))
        gaps=[]
        for a,b in zip(recent,recent[1:]):
            dt=b[0]-a[0]
            if dt<500: continue
            i,j=bisect_left(clocks,a[0]),bisect_left(clocks,b[0])
            if i>=j or i==0 or j>=len(clocks): continue
            counts=Counter(pcs[i:j])
            ticks=Counter()
            for idx in range(i,j):
                ticks[pcs[idx]]+=clocks[idx+1]-clocks[idx]
            gaps.append({"start":a[0]-origin,"end":b[0]-origin,"elapsed":dt,
              "start_divider":a[1],"end_divider":b[1],"end_counter":b[2],
              "entries":j-i,"entry_span":clocks[j]-clocks[i],
              "top_pc_counts":counts.most_common(20),"top_pc_ticks":ticks.most_common(20),
              "distinct_pcs":len(counts)})
        result[side]["long_read_gap_count"]=len(gaps)
        result[side]["long_read_gaps"]=gaps[-32:]
        result[side]["long_read_gap_total_clocks"]=sum(g["elapsed"] for g in gaps)
    r,n=histories["reference"],histories["native"]
    suffix=0
    for a,b in zip(reversed(r),reversed(n)):
        if a[:2]!=b[:2]: break
        suffix+=1
    result["prior_commands"]={"matched_suffix":suffix,
        "available":[len(r),len(n)],
        "paired_relative_clocks":[[a[0],a[2],b[2]] for a,b in zip(r[len(r)-suffix:],n[len(n)-suffix:])],
        "reference_ports_and_relative_clocks":[[p,c] for p,v,c in r],
        "native_ports_and_relative_clocks":[[p,c] for p,v,c in n],
        "scope":"Exact port/value suffix equality computed on ephemeral raw deliveries; values not exported. No claim of unique correspondence in repeating sequences."}
    result["scope"]="Timer2 actual FF reads before clear and F1/FC writes after application. Reference phase is elapsed stage1 ticks, native is countdown; instruction bus phases differ. Clock origin is reset response; no absolute clock comparison. No raw program bytes."
    (out/"spc-timer-summary.json").write_text(json.dumps(result,indent=2))

if __name__=="__main__":
    if sys.argv[1]=="patch": patch(Path(sys.argv[2]))
    elif sys.argv[1]=="patch-ref": patch_ref(Path(sys.argv[2]))
    elif sys.argv[1]=="compare": compare(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="compare-onset": compare_onset(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="compare-upload-candidate": compare_onset(Path(sys.argv[2]),Path(sys.argv[3]),candidate=True)
    elif sys.argv[1]=="patch-reference-cpu": patch_reference_cpu(Path(sys.argv[2]))
    elif sys.argv[1]=="patch-native-cpu": patch_native_cpu(Path(sys.argv[2]))
    elif sys.argv[1]=="verify-path": verify_path(Path(sys.argv[2]))
    elif sys.argv[1]=="verify-early": verify_early(Path(sys.argv[2]))
    elif sys.argv[1]=="patch-reference-ports": patch_reference_ports(Path(sys.argv[2]))
    elif sys.argv[1]=="patch-native-ports": patch_native_ports(Path(sys.argv[2]))
    elif sys.argv[1]=="patch-upload-candidate": patch_upload_candidate(Path(sys.argv[2]))
    elif sys.argv[1]=="verify-ports": verify_ports(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="verify-preamble": verify_preamble(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="verify-handshake": verify_handshake(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="verify-spc-path": verify_spc_path(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="verify-loop": verify_loop(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="verify-timer": verify_timer(Path(sys.argv[2]),Path(sys.argv[3]))
    else: raise ValueError("unknown command")
