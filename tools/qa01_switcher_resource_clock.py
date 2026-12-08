#!/usr/bin/env python3
"""Bounded read-only clock samples at executed bank-82 resource loop entries.

Retain dense per-site ordinals; align only unique consecutive register sequences. Native samples are taken
after the block deadline guard, so a yielded/retried label is not counted twice.
Original opcode hooks do not read the guest bus. Clock residuals are diagnostic.
"""
import re
import sys
from pathlib import Path
from qa01_switcher_terminal_trace import once

PCS = (0xB1F5, 0xB1FC, 0xB293, 0xB299)
COUNTS = (2, 4, 1, 2)
FIRST, LAST = 5741, 5777
LIMIT = 100000

def original(s):
    marker = "            const int ur_rf058_h = ur_rf058_on ? (int)CPU.Cycles : 0;"
    note = r'''
            if (ur_rf058_on && ur_rf058_bank == 0x82u &&
                ur_rf058_frame >= 5741u && ur_rf058_frame <= 5777u) {
                int site = -1;
                switch (ur_rf058_pc) {
                  case 0xb1f5: site=0; break;
                  case 0xb1fc: site=1; break;
                  case 0xb293: site=2; break;
                  case 0xb299: site=3; break;
                }
                if (site >= 0) {
                    static unsigned count[4];
                    unsigned n = ++count[site];
                    if (n <= 100000u)
                        fprintf(stderr,"URSWRESORIG n=%u f=%u v=%u h=%d pc=%04X a=%04X x=%04X y=%04X\n",
                           n, ur_rf058_frame, ur_rf058_v, ur_rf058_h, ur_rf058_pc,
                           ur_rf058_a, ur_rf058_x, ur_rf058_y);
                }
            }
'''
    if "URSWRESORIG" in s:
        raise ValueError("original already instrumented")
    return once(s, marker, marker+note)

def generated(s):
    if "URSWRESNATIVE" in s:
        raise ValueError("native already instrumented")
    # Exact pinned labels, including every M/X variant. Insert only AFTER
    # the deadline return and BEFORE any block clock charging.
    seen = [0]*len(PCS)
    pattern = re.compile(r"(cpu_trace_block\(cpu, 0x02([0-9A-F]{4})\);\n"
                         r"    WatchdogCheck\(\);\n"
                         r"    if \(interp_bridge_lle_master_deadline_reached\(cpu\)\) \{\n"
                         r"      RecompStackPopYield\(\);\n"
                         r"      return interp_bridge_lle_yield_unwind\(cpu, [^\n]+\);\n"
                         r"    \}\n)(    cpu->coprocessor_master_cycles = cpu->master_cycles;)")
    def inject(m):
        pc = int(m[2],16)
        if pc not in PCS:
            return m[0]
        i = PCS.index(pc)
        seen[i] += 1
        return m[1]+f"    ur_res_clock(cpu, {i}u, 0x{pc:04x}u);\n"+m[3]
    s = pattern.sub(inject,s)
    if tuple(seen) != COUNTS:
        raise ValueError("pinned executed resource block sites drift: "+str(seen))
    helper = r'''
static void ur_res_clock(CpuState *cpu, unsigned site, unsigned pc) {
    extern int snes_frame_counter;
    static unsigned count[4];
    if (cpu->PB != 0x82u || snes_frame_counter < 5741 || snes_frame_counter > 5777) return;
    unsigned n = ++count[site], f = (unsigned)snes_frame_counter;
    if (n <= 100000u)
        fprintf(stderr,"URSWRESNATIVE n=%u f=%u master=%llu pc=%04X a=%04X x=%04X y=%04X\n",
          n, f, (unsigned long long)cpu->master_cycles, pc,
          (unsigned)cpu->A, (unsigned)cpu->X, (unsigned)cpu->Y);
}
'''
    return once(s,'#include "funcs.h"','#include "funcs.h"\n'+helper)

def parse(log, native):
    clock = r"master=(\d+)" if native else r"v=(\d+) h=(-?\d+)"
    pat = re.compile(r"^URSWRES"+("NATIVE" if native else "ORIG")+
        r" n=(\d+) f=(\d+) "+clock+r" pc=([0-9A-F]+) a=([0-9A-F]+) x=([0-9A-F]+) y=([0-9A-F]+)$",re.M)
    out = {}
    last = {}
    for m in pat.finditer(log):
        n,f = map(int,m.groups()[:2])
        pc,a,x,y = (int(v,16) for v in m.groups()[-4:])
        if pc not in PCS or not FIRST <= f <= LAST or n <= last.get(pc,0):
            raise ValueError("invalid resource sample ordering")
        if n != last.get(pc,0)+1 or n >= LIMIT:
            raise ValueError("non-dense or capped resource trace")
        last[pc] = n
        clocks = int(m[3]) if native else (f*262+int(m[3]))*1364+int(m[4])
        out[pc,n] = (clocks,a,x,y, f, None if native else int(m[3]))
    if not all(last.get(pc,0)>=32 for pc in PCS):
        raise ValueError("missing resource loop coverage")
    return out

def unique_windows(rows, pc):
    """Require three consecutive executed observations and unique register tuples.

    A missing prefix or a generated block covering multiple original opcodes
    invalidates absolute ordinal equality, not necessarily a local interval.
    """
    windows = {}
    for (site,n), first in rows.items():
        if site != pc:
            continue
        second, third = rows.get((site,n+1)), rows.get((site,n+2))
        if second is None or third is None:
            continue
        key = tuple(r[1:4] for r in (first,second,third))
        if key in windows:
            windows[key] = None
        else:
            windows[key] = n
    return {key:n for key,n in windows.items() if n is not None}

def matched_intervals(o,n,pc):
    ow,nw = unique_windows(o,pc),unique_windows(n,pc)
    # Restrict to original same-scanline intervals, so short-line and
    # field-origin geometry cannot enter the original duration.
    seen = set()
    pairs = []
    for key in ow.keys() & nw.keys():
        oi,ni = ow[key],nw[key]
        for k in (0,1):
            a,b,c,d = o[pc,oi+k],o[pc,oi+k+1],n[pc,ni+k],n[pc,ni+k+1]
            pair = (oi+k,ni+k)
            if pair in seen or a[4:] != b[4:] or c[4] != d[4]:
                continue
            if not 0 < b[0]-a[0] < 1364 or not 0 < d[0]-c[0] < 1364:
                continue
            seen.add(pair)
            pairs.append((pair[0],pair[1],b[0]-a[0],d[0]-c[0]))
    return sorted(pairs)

def report(a,b):
    from collections import Counter
    o,n = parse(a,False),parse(b,True)
    for pc in PCS:
        pairs = matched_intervals(o,n,pc)
        if len(pairs)<8:
            raise ValueError("insufficient unique register-window intervals: %04X"%pc)
        counts=Counter((x[2],x[3],x[3]-x[2]) for x in pairs)
        print("RESOURCE",hex(pc),"matched intervals",len(pairs),
              "original/native/residual counts",counts.most_common(20),
              "ordinal offsets",Counter(x[0]-x[1] for x in pairs).most_common(12),
              "first",pairs[:8],"last",pairs[-8:])
    print("Diagnostic only: native generated-entry samples exclude non-generated execution; no end-to-end parity inferred.")

def main():
    mode,a,b=sys.argv[1:]
    a,b=Path(a),Path(b)
    if mode=="patch":
        orig,gen=original(a.read_text()),generated(b.read_text())
        a.write_text(orig); b.write_text(gen)
    elif mode=="report":
        report(a.read_text(),b.read_text())
    else:
        raise ValueError("unknown mode")
if __name__=="__main__": main()
