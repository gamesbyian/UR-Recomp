#!/usr/bin/env python3
"""Experiment: synchronous CPU->SPC bus-write visibility, preserving clock mapping.
Pinned reference apu/apu.cpp S9xAPUWritePort executes SMP before port_write.
Keep legacy/co-sim behavior and ordinary read timing unchanged.
"""
from pathlib import Path
import sys

def once(s,a,b):
    if s.count(a)!=1:
        raise ValueError("pinned marker drift: "+a)
    return s.replace(a,b,1)

HELPER = """bool apu_commitScheduledPortWrites(Apu* apu, uint32_t max_cycles) {
  while (apu->portQHead != apu->portQTail) {
    apu_drainPortQueue(apu);
    if (apu->portQHead == apu->portQTail)
      return true;
    if (max_cycles-- == 0)
      return false;
    apu_cycle(apu);
  }
  return true;
}

"""
DECL = "bool apu_runUntilPortQueueEmpty(Apu* apu, uint32_t max_cycles)"
CALL = """    while (!apu_schedulePortWrite(g_snes->apu, port, val, guest_cycle))
      apu_cycle(g_snes->apu);"""
CANDIDATE = CALL + """
    if (g_extended_frame_timing &&
        !apu_commitScheduledPortWrites(g_snes->apu, 1u << 20))
      fprintf(stderr, "URWRITE_COMMIT_TIMEOUT\\n");"""
TRACE = r'''  { extern int snes_frame_counter;
    static unsigned rows;
    if (snes_frame_counter >= 6054 && snes_frame_counter <= 6075) {
      if (++rows <= 100000u)
        fprintf(stderr,"URWRITE_APPLIED f=%d port=%u value=%02X target=%llu actual=%llu q=%u\n",
                snes_frame_counter,(unsigned)w->port,(unsigned)w->val,
                (unsigned long long)w->target_cycle,(unsigned long long)apu->portClock,
                (unsigned)(apu->portQTail-apu->portQHead));
      else if (rows == 100001u) fprintf(stderr,"URWRITE_TRUNCATED\n");
    }
  }
'''
def instrument(root):
    p=root/"snes/apu.c"
    s=p.read_text()
    p.write_text(once(s,"  apu_writePortNow(apu, w->port, w->val);",
                     TRACE+"  apu_writePortNow(apu, w->port, w->val);"))

def candidate(root,harness):
    a=root/"snes/apu.c"; h=root/"snes/apu.h"; r=root/"common_rtl.c"
    s=a.read_text()
    a.write_text(once(s,DECL,HELPER+DECL))
    h.write_text(once(h.read_text(),DECL+";", "bool apu_commitScheduledPortWrites(Apu* apu, uint32_t max_cycles);\n"+DECL+";"))
    r.write_text(once(r.read_text(),CALL,CANDIDATE))
    # Use the pinned source's actual scheduler and drain code, omitting only
    # the logging wrapper in apu_applyPortWrite. Stub SPC advancement to
    # record the exact cycle at which each write becomes visible.
    code=s[s.index("uint32_t apu_portQueueDepth"):s.index(DECL)]
    harness.write_text(r'''
#include <stdbool.h>
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#define APU_PORT_QUEUE_LEN 1024u
typedef struct { uint64_t target_cycle; uint8_t port,val; } ApuPortWrite;
typedef struct {
  ApuPortWrite portQueue[APU_PORT_QUEUE_LEN];
  uint32_t portQHead,portQTail;
  uint64_t portClock,portGuestAnchor,portTargetAnchor,portLastGuest,portLastTarget;
  bool portTimeValid;
  unsigned applied;
  uint8_t values[4], ports[4];
  uint64_t times[4];
} Apu;
static void apu_applyPortWrite(Apu *a,const ApuPortWrite *w) {
  assert(a->applied<4);
  a->times[a->applied]=a->portClock;
  a->ports[a->applied]=w->port;
  a->values[a->applied++]=w->val;
}
static void apu_cycle(Apu*);
'''+code+HELPER+r'''
static void apu_cycle(Apu *a) { apu_drainPortQueue(a); a->portClock++; }
int main(void) {
  for (unsigned i=0;i<100000;i++) {
    uint64_t start=(uint64_t)i*100, guest=start+10000, delta=i%17;
    Apu a={.portClock=start,.portQHead=UINT32_MAX,.portQTail=UINT32_MAX};
    assert(apu_schedulePortWrite(&a,0,0xff,guest));
    assert(apu_commitScheduledPortWrites(&a,0));
    assert(a.applied==1 && a.portClock==start && a.times[0]==start);
    assert(apu_schedulePortWrite(&a,1,0xcc,guest+delta));
    assert(apu_schedulePortWrite(&a,0,0x20,guest+delta));
    if(delta) {
      assert(!apu_commitScheduledPortWrites(&a,(uint32_t)delta-1));
      assert(a.applied==1 && apu_portQueueDepth(&a)==2);
    }
    assert(apu_commitScheduledPortWrites(&a,1));
    assert(a.applied==3 && a.portClock==start+delta);
    assert(a.times[1]==start+delta && a.times[2]==start+delta);
    assert(a.ports[1]==1 && a.values[1]==0xcc && a.ports[2]==0 && a.values[2]==0x20);
    assert(apu_portQueueDepth(&a)==0);
    assert(apu_commitScheduledPortWrites(&a,0) && a.portClock==start+delta);
  }
  puts("100000 exact-target FIFO/wrap/same-cycle and bounded rejection cases");
}
''')
if __name__=="__main__":
    root=Path(sys.argv[2])
    if sys.argv[1]=="instrument": instrument(root)
    elif sys.argv[1]=="candidate": candidate(root,Path(sys.argv[3]))
    else: raise ValueError("mode")
