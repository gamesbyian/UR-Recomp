#!/usr/bin/env python3
"""Counters on already evaluated inputs; no added guest reads or writes."""
import re,sys
from pathlib import Path
before,after,bout,aout=map(Path,sys.argv[1:])
a,b=before.read_text(),after.read_text()
# Verify the shipping transform changes exactly these four opcode bodies.
pattern=r"(?ms)^    case 0x(?:1a|3a|7a|9e): \{.*?^    \}\n"
assert len(re.findall(pattern,a))==len(re.findall(pattern,b))==4
assert re.sub(pattern,"",a)==re.sub(pattern,"",b)
def once(s,old,new):
    assert s.count(old)==1,old
    return s.replace(old,new,1)
def instrument(s):
    anchor="static void spc_doOpcode(Spc* spc, uint8_t opcode);"
    s=once(s,anchor,r'''static unsigned long long op_total[4],op_hit[4];
static int op_registered;
static void fidelity_report(void) {
  for (unsigned i=0;i<4;i++)
    fprintf(stderr,"SPCIMPACT %u %llu %llu\n",i,op_total[i],op_hit[i]);
}
static void fidelity_count(unsigned i, int hit, unsigned pc, unsigned a, unsigned b) {
  if (!op_registered) {
    if (atexit(fidelity_report)) abort();
    op_registered=1;
  }
  ++op_total[i];
  if (hit && ++op_hit[i]<=8)
    fprintf(stderr,"SPCEXAMPLE %u %04x %u %u\n",i,pc,a,b);
}
'''+anchor)
    for op,idx in (("1a",1),("3a",2)):
        anchor=f"    case 0x{op}: {{ // {'decw' if op=='1a' else 'incw'} dp\n      uint16_t low = 0;\n      uint16_t high = spc_adrDpWord(spc, &low);\n"
        s=once(s,anchor,anchor+f"      fidelity_count({idx}, (low>=0xf0 && low<=0xff)||(high>=0xf0 && high<=0xff), (uint16_t)(spc->pc-2),low,high);\n")
    anchor="      int result = ya + value;\n"
    s=once(s,anchor,"      fidelity_count(3, (ya&0xfff)+(value&0xfff)==0xfff, (uint16_t)(spc->pc-2),ya,value);\n"+anchor)
    anchor="    case 0x9e: { // div imp\n"
    s=once(s,anchor,anchor+"      fidelity_count(0, spc->x ? spc->y>=2*spc->x : spc->y!=0, (uint16_t)(spc->pc-1),spc->a|(spc->y<<8),spc->x);\n")
    return s
bout.write_text(instrument(a));aout.write_text(instrument(b))
