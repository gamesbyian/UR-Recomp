#!/usr/bin/env python3
"""Observe actual SPC MMIO reads and CPU port application; no behavioral change."""
from pathlib import Path
import sys

def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("source marker drift: "+old)
    return s.replace(old,new,1)

def patch(ref, native):
    p = ref/"ppu.cpp"
    s = p.read_text()
    s = once(s, '#include "snes9x.h"', '#include "snes9x.h"\n#include <cstdio>')
    s = once(s, 'S9xAPUWritePort(Address & 3, Byte);', r'''{
        S9xAPUWritePort(Address & 3, Byte);
        if (ICPU.Frame >= 6064 && ICPU.Frame <= 6068)
            fprintf(stderr,"URSPC_REF W f=%u v=%u h=%d port=%u value=%02X\n",
                    (unsigned)ICPU.Frame,(unsigned)CPU.V_Counter,(int)CPU.Cycles,
                    (unsigned)(Address&3),(unsigned)Byte);
    }''')
    s += '\nint ur_spc_frame(void) { return (int)ICPU.Frame; }\n'
    q = ref/"apu/bapu/smp/smp.cpp"
    t = once(q.read_text(), '#include "../snes/snes.hpp"',
             '#include "../snes/snes.hpp"\n#include <cstdio>\nextern int ur_spc_frame(void);')
    m = ref/"apu/bapu/smp/memory.cpp"
    u = once(m.read_text(), '    return cpu.port_read(addr);', r'''    {
      unsigned value = cpu.port_read(addr);
      int frame = ::ur_spc_frame();
      static unsigned rows = 0;
      if (frame >= 6064 && frame <= 6068) {
        if (++rows <= 100000)
          fprintf(stderr,"URSPC_REF R f=%d pc=%04X opcode=%02X step=%u clock=%d port=%u value=%02X\n",
            frame,(unsigned)regs.pc,opcode_number,opcode_cycle,(int)clock,addr&3,value);
        else if (rows == 100001) fprintf(stderr,"URSPC_TRUNCATED\n");
      }
      return value;
    }''')
    a = native/"snes/apu.c"
    v = once(a.read_text(), '  apu->inPorts[port] = val;', r'''  apu->inPorts[port] = val;
  { extern int snes_frame_counter;
    if (snes_frame_counter >= 6064 && snes_frame_counter <= 6069)
      fprintf(stderr,"URSPC_NATIVE W f=%d clock=%llu port=%u value=%02X\n",
        snes_frame_counter,(unsigned long long)apu->portClock,(unsigned)port,(unsigned)val);
  }''')
    v = once(v, '      uint8_t v = apu->inPorts[adr - 0xf4];', r'''      uint8_t v = apu->inPorts[adr - 0xf4];
      { extern int snes_frame_counter;
        static unsigned rows = 0;
        if (snes_frame_counter >= 6064 && snes_frame_counter <= 6069) {
          if (++rows <= 100000)
            fprintf(stderr,"URSPC_NATIVE R f=%d pc=%04X clock=%llu port=%u value=%02X\n",
              snes_frame_counter,(unsigned)apu->spc->pc,(unsigned long long)apu->portClock,
              (unsigned)(adr-0xf4),(unsigned)v);
          else if (rows == 100001) fprintf(stderr,"URSPC_TRUNCATED\n");
        }
      }''')
    for path, result in ((p,s),(q,t),(m,u),(a,v)):
        path.write_text(result)

if __name__ == "__main__":
    patch(*map(Path,sys.argv[1:]))
