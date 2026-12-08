#!/usr/bin/env python3
"""Bounded observation of the stock Switcher upload wait; no guest bus re-reads."""
import argparse
from pathlib import Path
from qa01_switcher_entry_trace_patch import once

ORIG_ANCHOR = "\t\t\t(*Opcodes[Op].S9xOpcode)();"
ORIG_NOTE = r"""
            if (ur_rf058_on && ur_rf058_bank == 0x82 &&
                (ur_rf058_pc == 0x8301 || ur_rf058_pc == 0x8304)) {
                static unsigned last_frame[2] = {0xffffffffu,0xffffffffu};
                static unsigned last_state[2], count[2], rows;
                const unsigned slot = ur_rf058_pc == 0x8304;
                const unsigned state = ((unsigned)Registers.A.W << 8) |
                                       (Memory.RAM[0x83] & 255u);
                if (last_frame[slot] != ur_rf058_frame || last_state[slot] != state) {
                    if (++rows <= 8192u)
                        fprintf(stderr,"URSWORGPOLL seq=%u cpu_f=%u pc=%04X op=%02X v=%u h=%d a=%04X x=%04X dp83=%02X dp6f=%02X previous_count=%u\n",
                            rows,ur_rf058_frame,ur_rf058_pc,ur_rf058_op,
                            ur_rf058_v,ur_rf058_h,(unsigned)Registers.A.W,
                            (unsigned)Registers.X.W,(unsigned)Memory.RAM[0x83],
                            (unsigned)Memory.RAM[0x6f],count[slot]);
                    else if (rows == 8193u) fprintf(stderr,"URSWORGPOLL_TRUNCATED\n");
                    last_frame[slot] = ur_rf058_frame;
                    last_state[slot] = state;
                    count[slot] = 0;
                }
                ++count[slot];
            }
"""
NATIVE_ANCHOR = """  bool synced = apu_runToGuestCycle(g_snes->apu, rtl_apu_guest_cycle(),
                                    1u << 20);"""
NATIVE_NOTE = r"""  const uint64_t ur_sw_target = rtl_apu_guest_cycle();
  bool synced = apu_runToGuestCycle(g_snes->apu, ur_sw_target,
                                    1u << 20);
  if (snes_frame_counter >= 1073 && snes_frame_counter <= 1083) {
    static int last_f = -1;
    static unsigned last_state, count, rows;
    unsigned state = ((unsigned)g_snes->apu->outPorts[2] << 16) |
                     ((unsigned)g_cpu.ram[0x83] << 8) | g_cpu.ram[0x6f];
    if (last_f != snes_frame_counter || last_state != state || !synced) {
      if (++rows <= 8192u)
        fprintf(stderr,"URSWAPUSYNC seq=%u host_f=%d master=%llu target=%llu before=%llu after=%llu synced=%u out2=%02X dp83=%02X dp6f=%02X previous_count=%u\n",
            rows,snes_frame_counter,(unsigned long long)g_cpu.master_cycles,
            (unsigned long long)ur_sw_target,(unsigned long long)before,
            (unsigned long long)g_snes->apu->portClock,(unsigned)synced,
            (unsigned)g_snes->apu->outPorts[2],(unsigned)g_cpu.ram[0x83],
            (unsigned)g_cpu.ram[0x6f],count);
      else if (rows == 8193u) fprintf(stderr,"URSWAPUSYNC_TRUNCATED\n");
      last_f = snes_frame_counter;
      last_state = state;
      count = 0;
    }
    ++count;
  }"""
def original(source):
    if "URSWORGPOLL" in source:
        raise ValueError("observer already installed")
    return once(source, ORIG_ANCHOR, ORIG_ANCHOR + "\n" + ORIG_NOTE)

def native(source):
    if "URSWAPUSYNC" in source:
        raise ValueError("observer already installed")
    return once(source, NATIVE_ANCHOR, NATIVE_NOTE)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--original", type=Path, required=True)
    p.add_argument("--native", type=Path, required=True)
    a = p.parse_args()
    for path, fn in ((a.original/"cpuexec.cpp", original),
                     (a.native/"runner/src/common_rtl.c", native)):
        path.write_text(fn(path.read_text()))

if __name__ == "__main__":
    main()
