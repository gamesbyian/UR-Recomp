#!/usr/bin/env python3
"""Sparse launch-wide upload block and frame entry observer on pinned sources."""
import argparse
from pathlib import Path
from qa01_switcher_entry_trace_patch import once

ORIG = "\t\t\tRegisters.PCw++;\n\t\t\t(*Opcodes[Op].S9xOpcode)();"
PRE = r"""
            const unsigned ur_upload_frame = (unsigned)ICPU.Frame;
            const unsigned ur_upload_pc = (unsigned)Registers.PCw;
            const int ur_upload_watch =
                ur_upload_frame >= 839u && ur_upload_frame <= 1058u &&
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
                static unsigned last_dp[2], count[2], rows;
                const unsigned dp = ((unsigned)Memory.RAM[0x83] << 8) | Memory.RAM[0x6f];
                const unsigned slot = ur_upload_pc == 0x8304;
                if (last_frame[slot] != ur_upload_frame ||
                    last_dp[slot] != dp) {
                    if (++rows <= 32768u)
                        fprintf(stderr,"URSWUPLOADORIG seq=%u cpu_f=%u pc=%04X v=%u h=%d a=%04X x=%04X dp83=%02X dp6f=%02X previous_count=%u\n",
                            rows,ur_upload_frame,ur_upload_pc,ur_upload_v,ur_upload_h,
                            ur_upload_a,ur_upload_x,
                            (unsigned)Memory.RAM[0x83],(unsigned)Memory.RAM[0x6f],count[slot]);
                    else if (rows == 32769u) fprintf(stderr,"URSWUPLOADORIG_TRUNCATED\n");
                    last_frame[slot] = ur_upload_frame;
                    last_dp[slot] = dp;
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
  if (snes_frame_counter >= 839 && snes_frame_counter <= 1058 &&
      reg >= 0x2140 && reg <= 0x217f && (reg & 3) == 2) {
    static int last_f = -1;
    static unsigned last_state, count, rows;
    unsigned state = ((unsigned)g_ram[0x83] << 8) | g_ram[0x6f];
    if (last_f != snes_frame_counter || last_state != state || raw != value) {
      if (++rows <= 32768u)
        fprintf(stderr,"URSWUPLOADREAD seq=%u host_f=%d master=%llu reg=%04X raw=%02X returned=%02X cpu_x_snapshot=%04X dp83=%02X dp6f=%02X previous_count=%u\n",
            rows,snes_frame_counter,(unsigned long long)g_cpu.master_cycles,
            (unsigned)reg,(unsigned)raw,(unsigned)value,(unsigned)g_cpu.X,
            (unsigned)g_ram[0x83],(unsigned)g_ram[0x6f],count);
      else if (rows == 32769u) fprintf(stderr,"URSWUPLOADREAD_TRUNCATED\n");
      last_f = snes_frame_counter;
      last_state = state;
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
  if (snes_frame_counter >= 839 && snes_frame_counter <= 1058) {
    static int last_f = -1;
    static unsigned last_state, rows;
    Apu *a = g_snes->apu;
    unsigned state = ((unsigned)g_cpu.ram[0x83] << 8) | g_cpu.ram[0x6f];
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
EARLY_PRE = r"""
            const unsigned ur_early_f = (unsigned)ICPU.Frame;
            const bool ur_early_watch = ur_early_f >= 871u && ur_early_f <= 1003u;
            const unsigned ur_early_pc = ((unsigned)Registers.PB << 16) | Registers.PCw;
            const unsigned ur_early_a = Registers.A.W, ur_early_x = Registers.X.W;
            const unsigned ur_early_v = CPU.V_Counter;
            const int ur_early_h = CPU.Cycles;
            const unsigned ur_early_before = ur_early_watch ?
                ((unsigned)Memory.RAM[0x9f] << 16) |
                ((unsigned)Memory.RAM[0x83] << 8) | Memory.RAM[0x6f] : 0;
"""
EARLY_POST = r"""
            if (ur_early_watch) {
                static unsigned ur_early_last = 0xffffffffu, ur_early_rows;
                const unsigned after = ((unsigned)Memory.RAM[0x9f] << 16) |
                    ((unsigned)Memory.RAM[0x83] << 8) | Memory.RAM[0x6f];
                if (ur_early_last != ur_early_f || after != ur_early_before) {
                    if (++ur_early_rows <= 32768u)
                        fprintf(stderr,"URSWEARLY seq=%u cpu_f=%u pc=%06X op=%02X v=%u h=%d a=%04X x=%04X before=%06X after=%06X\n",
                            ur_early_rows,ur_early_f,ur_early_pc,(unsigned)Op,
                            ur_early_v,ur_early_h,ur_early_a,ur_early_x,ur_early_before,after);
                    else if (ur_early_rows == 32769u)
                        fprintf(stderr,"URSWEARLY_TRUNCATED\n");
                    ur_early_last = ur_early_f;
                }
            }
"""

def original(s):
    if "URSWUPLOADORIG" in s:
        raise ValueError("observer already installed")
    return once(s, ORIG, EARLY_PRE + PRE + ORIG + "\n" + EARLY_POST + POST)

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
