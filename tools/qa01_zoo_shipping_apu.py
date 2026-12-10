#!/usr/bin/env python3
"""Bounded shipping-clock Zoo sound witness. Observations only, no timing changes."""
import json
import re
import sys
from pathlib import Path
import qa01_switcher_terminal_trace as trace

FIRST, LAST = 6054, 6075
TARGETS = (0x62, 0x63, 0x64, 0x65, 0x68, 0x69)
CAP = 100000
MARKER = "                static unsigned ur_rf058_rows = 0u;"
ORIGINAL = r"""                if ((ur_rf058_bank & 0x7fu) == 2u && ur_rf058_pc == 0x809au) {
                    static unsigned ur_poll_seq = 0u;
                    if (++ur_poll_seq <= 100000u)
                        fprintf(stderr,"URSHIP_ORIG seq=%u f=%u pre_v=%u pre_h=%d v=%u h=%d a=%04X next=%04X\n",
                            ur_poll_seq,ur_rf058_frame,ur_rf058_v,ur_rf058_h,(unsigned)CPU.V_Counter,
                            (int)CPU.Cycles,ur_rf058_a,(unsigned)Registers.PCw);
                    else if (ur_poll_seq == 100001u) fprintf(stderr,"URSHIP_TRUNCATED\n");
                }
"""

def original(s):
    s = trace.original(s)
    s = trace.once(s, "0x009fu,0x00c6u,0x00c8u,0x00ceu,0x0313u",
                   "0x0062u,0x0063u,0x0064u,0x0065u,0x0068u,0x0069u")
    s = trace.once(s, "ur_rf058_addr[5]", "ur_rf058_addr[6]")
    s = trace.once(s, "ur_rf058_before[5]={0,0,0,0,0}", "ur_rf058_before[6]={0,0,0,0,0,0}")
    if s.count("ur_rf058_i<5") != 2:
        raise ValueError("observer slot count drift")
    s = s.replace("ur_rf058_i<5", "ur_rf058_i<6")
    s = trace.once(s, "ur_rf058_rows <= 8192u", "ur_rf058_rows <= 100000u")
    s = trace.once(s, "ur_rf058_rows==8193u", "ur_rf058_rows==100001u")
    s = trace.once(s, MARKER, ORIGINAL + MARKER)
    return window(s)

def window(s):
    return s.replace("5695", str(FIRST)).replace("5790", str(LAST))

def writer(s):
    previous = trace.TARGETS
    try:
        trace.TARGETS = TARGETS
        return trace.native(s)
    finally:
        trace.TARGETS = previous

READ = re.compile(r"(?m)^    uint16 (_v\d+) = cpu_read16_paced\(cpu, cpu->DB, \(uint16\)\(0x2140\)\);$")
BLOCK = re.compile(r"(?ms)^  L_8097_M0X0:\n.*?(?=^  L_809C_M0X0:)")

def note(route, addr, value, width):
    return r"""
    { extern int snes_frame_counter;
      static unsigned ur_shipping_poll_seq;
      if (snes_frame_counter >= FIRST && snes_frame_counter <= LAST) {
        if (++ur_shipping_poll_seq <= 100000u)
          fprintf(stderr,"URSHIP_NATIVE route=ROUTE f=%d master=%llu addr=%06X width=WIDTH value=%04X a=%04X\n",
             snes_frame_counter,(unsigned long long)cpu->master_cycles,
             (unsigned)(ADDR),(unsigned)(VALUE),(unsigned)cpu->A);
        else if (ur_shipping_poll_seq == 100001u) fprintf(stderr,"URSHIP_TRUNCATED\n");
      }
    }""".replace("FIRST",str(FIRST)).replace("LAST",str(LAST)).replace("ROUTE",route).replace("WIDTH",str(width)).replace("ADDR",addr).replace("VALUE",value)

def aot(s):
    if "URSHIP_NATIVE" in s:
        raise ValueError("already instrumented")
    def patch(m):
        b = m[0]
        matches = list(READ.finditer(b))
        if len(matches) != 1:
            raise ValueError("poll read marker drift")
        r = matches[0]
        return b[:r.end()] + note("aot","((unsigned)cpu->DB << 16) | 0x2140u",r[1],2) + b[r.end():]
    out,n = BLOCK.subn(patch,s)
    if n != 2 or READ.findall(out) != READ.findall(s):
        raise ValueError("expected two regenerated poll clones and unchanged reads")
    return out

BYTE = "    uint8_t value=cpu_read8(cpu,(uint8)((adr>>16)&0xff),(uint16)adr);"
WORD = "    *out = cpu_read16(cpu, (uint8)((adrl >> 16) & 0xFF), (uint16)(adrl & 0xFFFF));"

def interp(s):
    if "URSHIP_NATIVE" in s:
        raise ValueError("already instrumented")
    s = trace.once(s,BYTE,BYTE + "\n    if (bridge_is_apu_port(adr) && ((uint16)adr == 0x2140 || (uint16)adr == 0x2141))" + note("interp-byte","adr","value",1))
    return trace.once(s,WORD,WORD + "\n    if (is_apu_port && (uint16)adrl == 0x2140)" + note("interp-word","adrl","*out",2))


# A direct device-route witness, rather than assuming the generated CMP clones
# cover every access that can advance the SPC. No timing or return changes.
def direct_word(s):
    anchor = "    hi = rtl_apu_port_observers_read(reg + 1, hi);"
    note = r"""
    { extern int snes_frame_counter;
      static unsigned ur_word_rows;
      if (snes_frame_counter >= 6054 && snes_frame_counter <= 6075) {
        if (++ur_word_rows <= 100000u)
          fprintf(stderr,"URDIRECTWORD f=%d master=%llu reg=%04X value=%04X\n",
                  snes_frame_counter,(unsigned long long)g_cpu.master_cycles,
                  (unsigned)reg,(unsigned)((uint16)lo | ((uint16)hi << 8)));
        else if (ur_word_rows == 100001u) fprintf(stderr,"URDIRECT_TRUNCATED\n");
      }
    }"""
    s = trace.once(s, anchor, anchor + note)
    anchor = "    uint64_t guest_cycle = rtl_apu_guest_cycle();\n    while (!apu_schedulePortWrite"
    note = r"""    { extern int snes_frame_counter;
      static unsigned ur_write_rows;
      if (snes_frame_counter >= 6054 && snes_frame_counter <= 6075) {
        if (++ur_write_rows <= 100000u)
          fprintf(stderr,"URDIRECTWRITE f=%d master=%llu port=%u value=%02X guest=%llu spc=%llu\n",
                  snes_frame_counter,(unsigned long long)g_cpu.master_cycles,
                  (unsigned)port,(unsigned)val,(unsigned long long)guest_cycle,
                  (unsigned long long)g_snes->apu->portClock);
        else if (ur_write_rows == 100001u) fprintf(stderr,"URDIRECT_TRUNCATED\n");
      }
    }
"""
    return trace.once(s, anchor, "    uint64_t guest_cycle = rtl_apu_guest_cycle();\n" + note + "    while (!apu_schedulePortWrite")

def direct_byte(s):
    s = trace.once(s, '#include "../common_rtl.h"', '#include "../common_rtl.h"\n#include "../cpu_state.h"')
    anchor = "    v = rtl_apu_port_observers_read(0x2100 + adr, v);"
    note = r"""
    { extern int snes_frame_counter;
      static unsigned ur_byte_rows;
      if (snes_frame_counter >= 6054 && snes_frame_counter <= 6075) {
        if (++ur_byte_rows <= 100000u)
          fprintf(stderr,"URDIRECTBYTE f=%d master=%llu reg=%04X value=%02X spc=%llu\n",
                  snes_frame_counter,(unsigned long long)g_cpu.master_cycles,(unsigned)(0x2100u + adr),(unsigned)v,
                  (unsigned long long)snes->apu->portClock);
        else if (ur_byte_rows == 100001u) fprintf(stderr,"URDIRECT_TRUNCATED\n");
      }
    }"""
    return trace.once(s, anchor, anchor + note)

def patch(root, reference, generated):
    files = [(root/"cpu_state.c",writer),(root/"beam_frame_driver.c",lambda s:window(trace.beam(s))),
             (root/"snes/interp_bridge.c",interp),(reference,original),(generated,aot),
             (root/"common_rtl.c",direct_word),(root/"snes/snes.c",direct_byte)]
    staged = [(p,fn(p.read_text())) for p,fn in files]
    for p,s in staged:
        p.write_text(s)

def configure(env, output, *, case, script_name):
    for k in ("SNESRECOMP_WLOG_ADDR","SNESRECOMP_WLOG_ADDR_CAP","SNESRECOMP_WLOG_STATE","SNESRECOMP_WLOG_ADDR_HALT"):
        env.pop(k,None)
    if case != "zoom-zoo" or script_name != "complete.script":
        return None
    path = output/"shipping-dp-writers.log"
    env.update(SNESRECOMP_WLOG_ADDR=f"0061:0069:{path}",SNESRECOMP_WLOG_ADDR_CAP=str(CAP),
               UR_QA_ZOO_NATIVE_WRITE_FIRST=str(FIRST),UR_QA_ZOO_NATIVE_WRITE_LAST=str(LAST))
    env["SNESRECOMP_AOTBLK"] = "6055-6056"
    return path

def validate(o,n,w):
    if any(x in o+n for x in ("URSHIP_TRUNCATED","URSWBEAM_TRUNCATED","URSWTERM_TRUNCATED","QA01RF058OPWRAM_TRUNCATED")):
        raise ValueError("observer exhausted")
    hearts = [int(f) for f in re.findall(r"^URSWTERMHEART frame=(\d+) ",o,re.M)]
    if hearts != list(range(FIRST,LAST+1)):
        raise ValueError("original frame coverage")
    mutations = re.findall(r"^URSWTERM seq=(\d+) frame=(\d+) .* addr=7E:([0-9A-F]+) old=([0-9A-F]+) new=([0-9A-F]+)$",o,re.M)
    if not mutations or [int(x[0]) for x in mutations] != list(range(1,len(mutations)+1)):
        raise ValueError("original mutation sequence")
    if any(not FIRST<=int(f)<=LAST or int(a,16) not in TARGETS or old==new for _,f,a,old,new in mutations):
        raise ValueError("unscoped original mutation")
    clocks = re.findall(r"^URSWTERMCLK f=(\d+) master=(\d+) addr=([0-9A-F]+) width=(\d+) value=([0-9A-F]+) func=(\S+)$",n,re.M)
    writes = re.findall(r"^f(\d+)\s+[0-9A-F]+:([0-9A-F]+)=([0-9A-F]+) w(\d+) (\S+)",w,re.M)
    if not 0<len(clocks)<CAP or len(writes)!=len(w.splitlines()):
        raise ValueError("missing or capped native writes")
    if [(int(f),int(a,16),int(k),int(v,16),s) for f,_,a,k,v,s in clocks] != [(int(f),int(a,16),int(k),int(v,16),s) for f,a,v,k,s in writes]:
        raise ValueError("writer clock key mismatch")
    if any(not FIRST<=int(x[0])<=LAST for x in clocks) or any(int(y[1])<int(x[1]) for x,y in zip(clocks,clocks[1:])):
        raise ValueError("writer clock scope/order")
    op = re.findall(r"^URSHIP_ORIG seq=(\d+) f=(\d+) pre_v=(\d+) pre_h=(-?\d+) v=(\d+) h=(-?\d+) a=([0-9A-F]+) next=([0-9A-F]+)$",o,re.M)
    np = re.findall(r"^URSHIP_NATIVE route=(aot|interp-byte|interp-word) f=(\d+) master=(\d+) addr=([0-9A-F]+) width=(\d+) value=([0-9A-F]+) a=([0-9A-F]+)$",n,re.M)
    if not op or not np or [int(x[0]) for x in op]!=list(range(1,len(op)+1)):
        raise ValueError("missing original or native actual polls")
    if any(not FIRST<=int(x[1])<=LAST or int(x[6],16)!=0xbbaa or int(x[7],16) not in (0x8097,0x809c) for x in op):
        raise ValueError("original poll scope")
    if any(not FIRST<=int(f)<=LAST or int(a,16)&0xffff not in (0x2140,0x2141) or int(k)!=(1 if route=="interp-byte" else 2) for route,f,t,a,k,v,acc in np):
        raise ValueError("native poll scope")
    if any(int(y[2])<int(x[2]) for x,y in zip(np,np[1:])):
        raise ValueError("native poll clock reversal")
    return {"original_mutations":len(mutations),"native_clocked_writes":len(clocks),
            "original_poll_branches":len(op),"original_first":op[0],"original_last":op[-1],
            "native_port_reads_by_route":{r:sum(x[0]==r for x in np) for r in ("aot","interp-byte","interp-word")},
            "native_first":np[0],"native_last":np[-1],"credit":0}


def verify_device(n):
    if "URDIRECT_TRUNCATED" in n:
        raise ValueError("direct port observation exhausted")
    blocks = re.findall(r"^\[aotblk\] f=(\d+) pc=\$([0-9A-Fa-f]+) master=(\d+)$",n,re.M)
    direct = re.findall(r"^URDIRECTWORD f=(\d+) master=(\d+) reg=([0-9A-F]+) value=([0-9A-F]+)$",n,re.M)
    if not blocks or not direct or not any(x[0]=="6055" for x in blocks):
        raise ValueError("missing bounded actual block or device trace")
    if any(int(x[0]) not in (6055,6056) for x in blocks+direct):
        raise ValueError("direct device trace out of scope")
    return {"block_rows":len(blocks),"direct_word_rows":len(direct),"first_block":blocks[0],"last_block":blocks[-1],"credit":0}

if __name__=="__main__":
    if sys.argv[1]=="patch":
        patch(*map(Path,sys.argv[2:]))
    elif sys.argv[1]=="replay":
        import probe_original_event_complete as p
        p.configure_rf084_native_bus_wlog=configure
        raise SystemExit(p.main(sys.argv[2:]))
    elif sys.argv[1]=="verify-device":
        print(json.dumps(verify_device(Path(sys.argv[2]).read_text()),indent=2))
    elif sys.argv[1]=="verify":
        root=Path(sys.argv[2])
        print(json.dumps(validate(*[(root/p).read_text() for p in ("reference.log","native.log","shipping-dp-writers.log")]),indent=2))
    else:
        raise ValueError("unknown mode")
