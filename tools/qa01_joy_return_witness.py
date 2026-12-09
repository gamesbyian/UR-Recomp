"""Opt-in read-only trace of actual controller register return values."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

STAMP = "UR_QA01_JOY_RETURN"
def once(text, marker, replacement):
    if text.count(marker) != 1:
        raise ValueError("pinned joy-read marker drift: " + marker)
    return text.replace(marker, replacement, 1)

ORIG_ANCHOR = "uint8 S9xGetCPU (uint16 Address)\n{"
ORIG_MANUAL = "return (S9xReadJOYSERn(Address));"
ORIG_AUTO = "\t\t\t\treturn (Memory.FillRAM[Address]);"
NATIVE_ANCHOR = "uint8_t snes_readReg(Snes* snes, uint16_t adr) {"
NATIVE_MANUAL = "return joypad_read_port(snes, adr - 0x4016);"
NATIVE_AUTO = "return joypad_auto_read_reg_addr(snes, adr);"

def patch_original(s):
    if STAMP in s:
        raise ValueError("already instrumented")
    helper = r'''
/* UR_QA01_JOY_RETURN: actual returned value, never another guest read. */
static uint8 ur_qa01_joy_return(uint16 address, uint8 value) {
    static unsigned seq = 0;
    unsigned f = (unsigned)ICPU.Frame;
    if (f >= 1017u && f <= 6186u) {
        if (seq < 100000u)
            fprintf(stderr, "QA01JOY seq=%u f=%u reg=%04X value=%02X v=%d h=%d\n",
                    seq+1, f, (unsigned)address, (unsigned)value,
                    CPU.V_Counter, CPU.Cycles);
        else if (seq == 100000u)
            fprintf(stderr, "QA01JOY_TRUNCATED\n");
        ++seq;
    }
    return value;
}
'''
    s = once(s, ORIG_ANCHOR, helper + ORIG_ANCHOR)
    s = once(s, ORIG_MANUAL, "return ur_qa01_joy_return(Address, S9xReadJOYSERn(Address));")
    # Only the JOY4H switch group, not arithmetic results or enhancement chips.
    start = s.index("case 0x4218: // JOY1L", s.index(ORIG_ANCHOR))
    stop = s.index("\n\t\t\tdefault:", start)
    return s[:start] + once(s[start:stop], ORIG_AUTO,
        "\t\t\t\treturn ur_qa01_joy_return(Address, Memory.FillRAM[Address]);") + s[stop:]

def patch_native(s):
    if STAMP in s:
        raise ValueError("already instrumented")
    helper = r'''
/* UR_QA01_JOY_RETURN: shared AOT/interpreter register return. */
static uint8_t ur_qa01_joy_return(Snes *snes, uint16_t address, uint8_t value) {
    static unsigned seq = 0;
    unsigned f = (unsigned)snes_frame_counter;
    if (f >= 1017u && f <= 6186u) {
        if (seq < 100000u)
            fprintf(stderr, "QA01JOY seq=%u f=%u reg=%04X value=%02X v=%d h=%d\n",
                    seq+1, f, (unsigned)address, (unsigned)value,
                    (int)snes->vPos, (int)snes->hPos);
        else if (seq == 100000u)
            fprintf(stderr, "QA01JOY_TRUNCATED\n");
        ++seq;
    }
    return value;
}
'''
    s = once(s, NATIVE_ANCHOR, helper + NATIVE_ANCHOR)
    s = once(s, NATIVE_MANUAL, "return ur_qa01_joy_return(snes, adr, joypad_read_port(snes, adr - 0x4016));")
    return once(s, NATIVE_AUTO, "return ur_qa01_joy_return(snes, adr, joypad_auto_read_reg_addr(snes, adr));")

ROW = re.compile(r"QA01JOY seq=(\d+) f=(\d+) reg=([0-9A-F]{4}) value=([0-9A-F]{2}) v=(-?\d+) h=(-?\d+)")
def parse(log):
    if "QA01JOY_TRUNCATED" in log:
        raise ValueError("truncated real register trace")
    rows = []
    for line in log.splitlines():
        if "QA01JOY seq=" not in line:
            continue
        hit = ROW.fullmatch(line[line.index("QA01JOY seq="):])
        if not hit:
            raise ValueError("invalid real register row")
        seq,f,reg,val,v,h = hit.groups()
        seq,f,reg,val = int(seq),int(f),int(reg,16),int(val,16)
        if seq != len(rows)+1 or not 1017 <= f <= 6186 or reg not in (0x4016,0x4017,*range(0x4218,0x4220)):
            raise ValueError("invalid register sequence or bounds")
        if rows and f < rows[-1][0]:
            raise ValueError("regressing frame clock")
        rows.append((f,reg,val,int(v),int(h)))
    if not rows:
        raise ValueError("no actual register returns")
    return rows

def report(o,n):
    a,b = parse(o),parse(n)
    keys = lambda r: [(f,reg,val) for f,reg,val,_,_ in r]
    aa,bb = keys(a),keys(b)
    first = next((i for i,(x,y) in enumerate(zip(aa,bb)) if x!=y), min(len(aa),len(bb)))
    return {"original_rows":len(a),"native_rows":len(b),
            "original_register_counts":dict(Counter(f"{r:04X}" for _,r,*_ in a)),
            "native_register_counts":dict(Counter(f"{r:04X}" for _,r,*_ in b)),
            "original_first_last_frame":[a[0][0],a[-1][0]],"native_first_last_frame":[b[0][0],b[-1][0]],
            "equal_prefix_same_label":first,
            "first_original_after_prefix":aa[first] if first<len(aa) else None,
            "first_native_after_prefix":bb[first] if first<len(bb) else None,
            "identical_same_label_register_sequence":aa==bb,
            "same_instruction_phase_proven":False,"accepted_USA_events":0}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["patch","report"])
    p.add_argument("paths",nargs=2,type=Path)
    a=p.parse_args()
    x,y=a.paths
    if a.mode=="patch":
        aa,bb=patch_original(x.read_text()),patch_native(y.read_text())
        x.write_text(aa); y.write_text(bb)
    else:
        print(json.dumps(report(x.read_text(),y.read_text()),indent=2))
if __name__=="__main__":
    main()
