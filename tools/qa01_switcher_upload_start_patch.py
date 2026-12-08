#!/usr/bin/env python3
"""Bounded earlier upload origin and final guest-returned APU port-2 observer."""
import argparse
from pathlib import Path
from qa01_switcher_entry_trace_patch import once

ORIG = "\t\t\tRegisters.PCw++;\n\t\t\t(*Opcodes[Op].S9xOpcode)();"
PRE = r"""
            const unsigned ur_upload_frame = (unsigned)ICPU.Frame;
            const unsigned ur_upload_pc = (unsigned)Registers.PCw;
            const int ur_upload_watch =
                ur_upload_frame >= 1058u && ur_upload_frame <= 1083u &&
                Registers.PB == 0x82 &&
                (ur_upload_pc == 0x8301 || ur_upload_pc == 0x8304);
            const unsigned ur_upload_a = (unsigned)Registers.A.W;
            const unsigned ur_upload_x = (unsigned)Registers.X.W;
            const unsigned ur_upload_v = (unsigned)CPU.V_Counter;
            const int ur_upload_h = (int)CPU.Cycles;
"""
POST = r"""
            if (ur_upload_watch) {
                static unsigned last_frame[2] = {0xffffffffu,0xffffffffu};
                static unsigned last_x[2], last_a[2], count[2], rows;
                const unsigned slot = ur_upload_pc == 0x8304;
                if (last_frame[slot] != ur_upload_frame ||
                    last_x[slot] != ur_upload_x || last_a[slot] != ur_upload_a) {
                    if (++rows <= 32768u)
                        fprintf(stderr,"URSWUPLOADORIG seq=%u cpu_f=%u pc=%04X v=%u h=%d a=%04X x=%04X dp83=%02X dp6f=%02X previous_count=%u\n",
                            rows,ur_upload_frame,ur_upload_pc,ur_upload_v,ur_upload_h,
                            ur_upload_a,ur_upload_x,
                            (unsigned)Memory.RAM[0x83],(unsigned)Memory.RAM[0x6f],count[slot]);
                    else if (rows == 32769u) fprintf(stderr,"URSWUPLOADORIG_TRUNCATED\n");
                    last_frame[slot] = ur_upload_frame;
                    last_x[slot] = ur_upload_x;
                    last_a[slot] = ur_upload_a;
                    count[slot] = 0;
                }
                ++count[slot];
            }
"""
# Capture the existing value before/after observers without any guest bus read.
READ = """uint8 rtl_apu_port_observers_read(uint16 reg, uint8 value) {
  for (int i = 0; i < s_apu_read_observer_count; i++)
    if (s_apu_read_observers[i](reg, &value)) break;
  return value;
}"""
READ_NOTE = r"""uint8 rtl_apu_port_observers_read(uint16 reg, uint8 value) {
  const uint8 raw = value;
  for (int i = 0; i < s_apu_read_observer_count; i++)
    if (s_apu_read_observers[i](reg, &value)) break;
  extern int snes_frame_counter;
  if (snes_frame_counter >= 1058 && snes_frame_counter <= 1083 &&
      reg >= 0x2140 && reg <= 0x217f && (reg & 3) == 2) {
    static int last_f = -1;
    static unsigned last_state, last_x, count, rows;
    unsigned state = ((unsigned)raw << 24) | ((unsigned)value << 16) |
                     ((unsigned)g_ram[0x83] << 8) | g_ram[0x6f];
    if (last_f != snes_frame_counter || last_state != state || last_x != g_cpu.X) {
      if (++rows <= 32768u)
        fprintf(stderr,"URSWUPLOADREAD seq=%u host_f=%d master=%llu reg=%04X raw=%02X returned=%02X cpu_x_snapshot=%04X dp83=%02X dp6f=%02X previous_count=%u\n",
            rows,snes_frame_counter,(unsigned long long)g_cpu.master_cycles,
            (unsigned)reg,(unsigned)raw,(unsigned)value,(unsigned)g_cpu.X,
            (unsigned)g_ram[0x83],(unsigned)g_ram[0x6f],count);
      else if (rows == 32769u) fprintf(stderr,"URSWUPLOADREAD_TRUNCATED\n");
      last_f = snes_frame_counter;
      last_state = state;
      last_x = g_cpu.X;
      count = 0;
    }
    ++count;
  }
  return value;
}"""
SYNC = """  bool synced = apu_runToGuestCycle(g_snes->apu, rtl_apu_guest_cycle(),
                                    1u << 20);"""
SYNC_NOTE = r"""  const uint64_t ur_guest = rtl_apu_guest_cycle();
  bool synced = apu_runToGuestCycle(g_snes->apu, ur_guest, 1u << 20);
  if (snes_frame_counter >= 1058 && snes_frame_counter <= 1083) {
    static int last_f = -1;
    static unsigned last_state, rows;
    Apu *a = g_snes->apu;
    unsigned state = ((unsigned)a->outPorts[2] << 16) |
                     ((unsigned)g_cpu.ram[0x83] << 8) | g_cpu.ram[0x6f];
    if (last_f != snes_frame_counter || last_state != state || !synced) {
      if (++rows <= 32768u)
        fprintf(stderr,"URSWUPLOADSYNC seq=%u host_f=%d guest=%llu before=%llu after=%llu valid=%u guest_anchor=%llu target_anchor=%llu last_target=%llu synced=%u out2=%02X dp83=%02X dp6f=%02X\n",
            rows,snes_frame_counter,(unsigned long long)ur_guest,
            (unsigned long long)before,(unsigned long long)a->portClock,
            (unsigned)a->portTimeValid,(unsigned long long)a->portGuestAnchor,
            (unsigned long long)a->portTargetAnchor,(unsigned long long)a->portLastTarget,
            (unsigned)synced,(unsigned)a->outPorts[2],
            (unsigned)g_cpu.ram[0x83],(unsigned)g_cpu.ram[0x6f]);
      else if (rows == 32769u) fprintf(stderr,"URSWUPLOADSYNC_TRUNCATED\n");
      last_f = snes_frame_counter;
      last_state = state;
    }
  }"""
def original(s):
    if "URSWUPLOADORIG" in s:
        raise ValueError("observer already installed")
    return once(s, ORIG, PRE + ORIG + "\n" + POST)

def native(s):
    if "URSWUPLOADREAD" in s or "URSWUPLOADSYNC" in s:
        raise ValueError("observer already installed")
    return once(once(s, READ, READ_NOTE), SYNC, SYNC_NOTE)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original",type=Path,required=True)
    p.add_argument("--native",type=Path,required=True)
    a=p.parse_args()
    for path,fn in ((a.original/"cpuexec.cpp",original),
                    (a.native/"runner/src/common_rtl.c",native)):
        path.write_text(fn(path.read_text()))

if __name__=="__main__":
    main()
