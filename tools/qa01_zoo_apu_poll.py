#!/usr/bin/env python3
"""Compare the original $82:809A poll branch and native $2140 compare.
No extra guest bus read, no change to timing, no ROM or gate credit.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

PINNED = "15a22e70694acd206443fc7f22b25f0f2e9645db"
CAP = 30000
MARKER = "                static unsigned ur_rf058_rows = 0u;"
ORIGINAL = r"""                if (ur_rf058_frame <= 6056u && ur_rf058_bank == 0x82u && ur_rf058_pc == 0x809au) {
                    static unsigned ur_poll_seq = 0u;
                    if (++ur_poll_seq <= 30000u)
                        fprintf(stderr,"URZOOPOLL_ORIG seq=%u f=%u v=%u h=%d a=%04X next=%04X\n",
                            ur_poll_seq,ur_rf058_frame,(unsigned)CPU.V_Counter,
                            (int)CPU.Cycles,ur_rf058_a,(unsigned)Registers.PCw);
                    else if (ur_poll_seq == 30001u)
                        fprintf(stderr,"URZOOPOLL_TRUNCATED\n");
                }
"""

def original(s):
    if s.count(MARKER) != 1 or "URZOOPOLL" in s:
        raise ValueError("original poll marker drift")
    return s.replace(MARKER, ORIGINAL + MARKER, 1)

READ = re.compile(r"(?m)^    uint16 (_v\d+) = cpu_read16_paced\(cpu, cpu->DB, \(uint16\)\(0x2140\)\);$")
BLOCK = re.compile(r"(?ms)^  L_8097_M0X0:\n.*?(?=^  L_809C_M0X0:)")

def native(s):
    if "URZOOPOLL" in s:
        raise ValueError("already instrumented")
    def patch(m):
        b = m[0]
        matches = list(READ.finditer(b))
        if len(matches) != 1:
            raise ValueError("poll read marker drift")
        r = matches[0]
        var = r[1]
        note = r"""
    { extern int snes_frame_counter;
      static unsigned ur_poll_seq;
      if (snes_frame_counter >= 6055 && snes_frame_counter <= 6056) {
        if (++ur_poll_seq <= 30000u)
          fprintf(stderr,"URZOOPOLL_NATIVE f=%d master=%llu a=%04X value=%04X\n",
             snes_frame_counter,(unsigned long long)cpu->master_cycles,
             (unsigned)cpu->A,(unsigned)VALUE);
        else if (ur_poll_seq == 30001u)
          fprintf(stderr,"URZOOPOLL_TRUNCATED\n");
      }
    }""".replace("VALUE", var)
        return b[:r.end()] + note + b[r.end():]
    out, n = BLOCK.subn(patch, s)
    if n != 2 or len(READ.findall(out)) != len(READ.findall(s)):
        raise ValueError("expected two pinned poll clones and identical bus reads")
    return out

def apply(p):
    raw = p.read_bytes()
    sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if sha != PINNED:
        raise ValueError("unpinned generated source")
    p.write_text(native(raw.decode()))

def verify_logs(o,n):
    if "URZOOPOLL_TRUNCATED" in o+n:
        raise ValueError("poll cap exhausted")
    a = [(int(q),int(f),int(v),int(h),int(x,16),int(pc,16)) for q,f,v,h,x,pc in re.findall(
        r"^URZOOPOLL_ORIG seq=(\d+) f=(\d+) v=(\d+) h=(-?\d+) a=([0-9A-F]+) next=([0-9A-F]+)$",o,re.M)]
    b = [(int(f),int(t),int(x,16),int(val,16)) for f,t,x,val in re.findall(
        r"^URZOOPOLL_NATIVE f=(\d+) master=(\d+) a=([0-9A-F]+) value=([0-9A-F]+)$",n,re.M)]
    if not 1 < len(a) < CAP or not 1 < len(b) < CAP or [x[0] for x in a] != list(range(1,len(a)+1)):
        raise ValueError("missing or nonconsecutive poll witness")
    if any(f not in (6055,6056) or x != 0xbbaa or pc not in (0x8097,0x809c) for _,f,v,h,x,pc in a):
        raise ValueError("unexpected original poll branch")
    if any(f not in (6055,6056) or x != 0xbbaa for f,t,x,val in b):
        raise ValueError("unexpected native compare")
    if [r[-1]==0x809c for r in a] != [False]*(len(a)-1)+[True] or [x==val for _,_,x,val in b] != [False]*(len(b)-1)+[True]:
        raise ValueError("expected one complete poll episode per guest")
    # Nominal original NTSC frame clocks; one short scanline can change
    # this by four clocks. No absolute comparison of different clocks.
    t = [(f-6055)*357368+v*1364+h for _,f,v,h,_,_ in a]
    u = [x[1] for x in b]
    if any(y<=x for x,y in zip(t,t[1:])) or any(y<=x for x,y in zip(u,u[1:])):
        raise ValueError("non-monotonic poll clock")
    return {"original_polls":len(a),"native_polls":len(b),
            "original_nominal_span":t[-1]-t[0],"native_master_span":u[-1]-u[0],
            "original_first":a[0],"original_last":a[-1],
            "native_first":b[0],"native_last":b[-1],
            "native_value_histogram":{f"{v:04X}":sum(r[-1]==v for r in b) for v in sorted({r[-1] for r in b})},
            "credit":0}

if __name__ == "__main__":
    p = Path(sys.argv[2])
    if sys.argv[1] == "patch":
        apply(p)
    elif sys.argv[1] == "verify":
        print(json.dumps(verify_logs((p/"reference.log").read_text(),(p/"native.log").read_text()),indent=2))
    else:
        raise ValueError("unknown mode")
