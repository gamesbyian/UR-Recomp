"""Pace the two bytes of AOT auto-joy words separately.
Do not change the interpreter, APU, total charge, or diagnostic touch count.
"""
import argparse
import hashlib
from pathlib import Path

def patch(s):
    start = "uint16_t cpu_read16_paced(CpuState *cpu, uint8_t bank, uint16_t addr) {"
    end = "\nvoid cpu_write8_paced("
    if s.count(start)!=1:
        raise ValueError("word accessor marker drift")
    i=s.index(start); j=s.index(end,i)
    block=s[i:j]
    old="""    uint32_t _sp = cpu_region_speed(((uint32_t)bank << 16) | addr) +
        cpu_region_speed(((uint32_t)bank << 16) | (uint16_t)(addr + 1));
    cpu->master_cycles += _sp;"""
    new="""    uint32_t hi_speed = cpu_region_speed(((uint32_t)bank << 16) | (uint16_t)(addr + 1));
    uint32_t _sp = cpu_region_speed(((uint32_t)bank << 16) | addr) + hi_speed;
    int split_joy = is_hw_reg(bank, addr) && addr >= 0x4218 && addr <= 0x421e;
    cpu->master_cycles += split_joy ? _sp - hi_speed : _sp;"""
    ret="    return cpu_read16(cpu, bank, addr);"
    split="""    /* UR auto-joy word timing; preserve the existing single
     * touch credit and low-byte open bus before the high-byte read. */
    if (split_joy) {
        if (g_snes && g_snes->cart)
            cart_note_cpu_bus(g_snes->cart, bank, addr);
        cpu_pace_cycles_word(addr);
        cpu_hw_log(addr, 1, 0);
        uint8 lo = ReadRegOpenBus(addr, cpu->open_bus);
        cpu->open_bus = lo;
        cpu->master_cycles += hi_speed;
        uint8 hi = ReadRegOpenBus((uint16)(addr + 1), cpu->open_bus);
        return cpu_latch_read16(cpu, (uint16)lo | ((uint16)hi << 8));
    }
"""
    if block.count(old)!=1 or block.count(ret)!=1:
        raise ValueError("pinned word clock/access drift")
    block=block.replace(old,new).replace(ret,split+ret)
    return s[:i]+block+s[j:],block

PIN = "8432b16e86598ee3ce3ebafe207cf24e3bc43779"

def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()

def apply(path):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if git_blob(data) != PIN:
        raise ValueError("unexpected cpu_state.c blob; requalify auto-joy word timing")
    fixed, _ = patch(data.decode("utf-8"))
    path.write_bytes(fixed.encode("utf-8"))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    apply(parser.parse_args().source)
