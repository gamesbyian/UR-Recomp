#!/usr/bin/env python3
"""Locate the missing terminal CPU-side palette operation, not a PPU repair.

Original dispatch PC is sampled before PC advance. Native entries are executed
AOT block markers, not fetched opcodes; a port may be reached by another tier.
Clocks and host frame labels are kept separate.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

LO, HI = 6172, 6179

def once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError("missing or ambiguous source anchor: " + anchor[:100])
    return text.replace(anchor, replacement, 1)

def put(path, transform):
    text = path.read_text()
    result = transform(text)
    assert result != text
    path.write_text(result)

def original(core):
    cp = core / "cpuexec.cpp"
    data = cp.read_bytes()
    assert hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() == "ae00a5f3ad1e3c0edc97f5a65356b86459e8c4e0"
    def patch_dispatch(t):
        t = once(t, '#include "movie.h"\n', '#include "movie.h"\n#include <stdio.h>\nextern unsigned ur_zoo_frame(void);\nunsigned ur_zoo_pc = 0;\nunsigned ur_zoo_seq = 0;\n')
        a = "\t\t\tRegisters.PCw++;\n\t\t\t(*Opcodes[Op].S9xOpcode)();"
        hook = """            ur_zoo_pc = Registers.PBPC & 0xffffffu;
            ++ur_zoo_seq;
            const unsigned zf = ur_zoo_frame();
            if (zf >= 6172 && zf <= 6179)
                fprintf(stderr, "UR_ZOO_ROP %u %u %06X %02X %d %d\\n",
                        zf, ur_zoo_seq, ur_zoo_pc, (unsigned)Op,
                        (int)CPU.V_Counter, (int)CPU.Cycles);
"""
        hook += """            if (zf >= 6172 && zf <= 6179 &&
                (ur_zoo_pc == 0x80F616 || ur_zoo_pc == 0x80FA4C ||
                 ur_zoo_pc == 0x80FA54)) {
                const unsigned d = Registers.D.W;
                if (CPU.PCBase && Registers.PCw < 0xffff && d + 255 < 0x2000) {
                    const unsigned off = CPU.PCBase[Registers.PCw + 1];
                    fprintf(stderr, "UR_ZOO_RDP %u %u %06X %04X %02X %02X %04X %04X\\n",
                            zf, ur_zoo_seq, ur_zoo_pc, d, off,
                            (unsigned)Memory.RAM[d + off],
                            (unsigned)Registers.A.W, (unsigned)Registers.S.W);
                }
            }
"""
        hook += """            if (zf >= 6172 && zf <= 6179) {
                static unsigned previous = ~0u;
                const unsigned now = ((unsigned)Memory.RAM[0xAD]<<24u) |
                    ((unsigned)Memory.RAM[0xC8]<<16u) | ((unsigned)Memory.RAM[0xC9]<<8u) |
                    Memory.FillRAM[0x4200];
                if (now != previous) {
                    fprintf(stderr, "UR_ZOO_RSTATE %u %u %06X %08X %u %u %u %u\\n",
                        zf, ur_zoo_seq, ur_zoo_pc, now,
                        (unsigned)CPU.V_Counter, (unsigned)CPU.Cycles,
                        (unsigned)CPU.NMIPending, (unsigned)Timings.NMITriggerPos);
                    previous = now;
                }
            }
"""
        t = once(t, a, hook + a)
        a = "\t\t\t\tS9xOpcode_NMI();"
        return once(t, a, """                if (ur_zoo_frame() >= 6172 && ur_zoo_frame() <= 6179)
                    fprintf(stderr, "UR_ZOO_RNMI %u %06X %u %u %02X %02X %02X %02X %04X\\n",
                        ur_zoo_frame(), (unsigned)Registers.PBPC & 0xffffffu,
                        (unsigned)CPU.V_Counter, (unsigned)CPU.Cycles,
                        (unsigned)Memory.FillRAM[0x4200], (unsigned)Memory.RAM[0xAD],
                        (unsigned)Memory.RAM[0xC8], (unsigned)Memory.RAM[0xC9],
                        (unsigned)Registers.S.W);
""" + a)
    put(cp, patch_dispatch)
    def patch_journal(t):
        a = "static bool     g_frame_pinned;  /* frontend drives the tag */\n"
        t = once(t, a, a + "unsigned ur_zoo_frame(void) { return g_frame_tag; }\nextern unsigned ur_zoo_pc, ur_zoo_seq;\n")
        a = "\te.source   = CPU.InHDMA ? SNESREF_SRC_HDMA : (CPU.InDMA ? SNESREF_SRC_DMA : SNESREF_SRC_CPU);\n"
        hook = """    if (g_frame_tag >= 6172 && g_frame_tag <= 6179 &&
        (addr == 0x2121 || addr == 0x2122))
        fprintf(stderr, "UR_ZOO_RPORT %u %u %06X %u %04X %02X %u %u\\n",
                g_frame_tag, ur_zoo_seq, ur_zoo_pc, (unsigned)e.source,
                (unsigned)addr, (unsigned)value, (unsigned)e.vcounter,
                (unsigned)e.hcounter);
"""
        return once(t, a, a + hook)
    put(core / "libretro/snesref_debug.cpp", patch_journal)

BLOCK = re.compile(r"(?m)^([ \t]*)cpu_trace_block\(cpu, (0x[0-9A-Fa-f]+)\);[ \t]*$")
def instrument_gen(t):
    if not BLOCK.search(t):
        return t, 0
    t = once(t, '#include "cpu_trace.h"\n', '#include "cpu_trace.h"\nextern void ur_zoo_block(CpuState*, uint32_t);\n')
    t, n = BLOCK.subn(lambda m: m.group(0) + "\n" + m.group(1) + "ur_zoo_block(cpu, " + m.group(2) + ");", t)
    # Wrap the real paced helper return, never perform an additional guest read.
    if any(pc in t.lower() for pc in ("0x80fa4a", "0x80f616", "0x80fa50")):
        header = '#include "cpu_trace.h"\n'
        # cpu_read8_paced is already declared by the generated file's includes.
        wrapper = """extern void ur_zoo_dp_read(CpuState*, unsigned, unsigned, unsigned);
static inline uint8 ur_zoo_read8(CpuState *cpu, uint8 bank, uint16 addr) {
    uint8 value = cpu_read8_paced(cpu, bank, addr);
    ur_zoo_dp_read(cpu, bank, addr, value);
    return value;
}
#define cpu_read8_paced(c,b,a) ur_zoo_read8((c),(b),(a))
"""
        # Put the wrapper after all includes and declarations, before first
        # function body. Rather than redefining a global helper, replace
        # actual call expressions in this generated translation unit.
        wrapper = wrapper.split("#define")[0]
        t = t.replace("cpu_read8_paced(", "ur_zoo_read8(")
        t = once(t, header, header + wrapper)
    return t, n

def native(game):
    total = 0
    for p in sorted((game / "src/gen").glob("bank*_v2.c")):
        t, n = instrument_gen(p.read_text())
        if n:
            p.write_text(t)
            total += n
    assert total > 1000, ("missing generated block sites", total)
    print("native source block sites", total)
    def patch_cpu(t):
        a = "void cpu_write8(CpuState *cpu, uint8 bank, uint16 addr, uint8 v) {\n"
        hook = """uint32_t ur_zoo_last_block;
unsigned ur_zoo_block_seq;
void ur_zoo_dp_read(CpuState *cpu, unsigned bank, unsigned addr, unsigned value) {
    extern int snes_frame_counter;
    if (snes_frame_counter < 6172 || snes_frame_counter > 6179 || bank != 0)
        return;
    if (ur_zoo_last_block != 0x80F616 && ur_zoo_last_block != 0x80FA4A &&
        ur_zoo_last_block != 0x80FA50)
        return;
    fprintf(stderr, "UR_ZOO_NDP %d %u %06X %04X %04X %02X %04X %04X\\n",
            snes_frame_counter, ur_zoo_block_seq, ur_zoo_last_block,
            (unsigned)cpu->D, addr, value, (unsigned)cpu->A, (unsigned)cpu->S);
}
void ur_zoo_block(CpuState *cpu, uint32_t pc24) {
    extern int snes_frame_counter;
    if (snes_frame_counter < 6172 || snes_frame_counter > 6179)
        return;
    ur_zoo_last_block = ((uint32_t)cpu->PB << 16) | (pc24 & 65535);
    ++ur_zoo_block_seq;
    static unsigned previous = ~0u;
    const unsigned now = ((unsigned)cpu->ram[0xAD]<<24u) |
        ((unsigned)cpu->ram[0xC8]<<16u) | ((unsigned)cpu->ram[0xC9]<<8u) |
        (g_snes->nmiEnabled ? 128u : 0u);
    if (now != previous) {
        fprintf(stderr, "UR_ZOO_NSTATE %d %u %06X %08X %u %u %u %u\\n",
            snes_frame_counter, ur_zoo_block_seq, ur_zoo_last_block, now,
            (unsigned)g_snes->vPos, (unsigned)g_snes->hPos,
            (unsigned)g_snes->rdnmiPending, (unsigned)g_snes->inNmi);
        previous = now;
    }
    fprintf(stderr, "UR_ZOO_NBLOCK %d %u %06X %06X %u %u %04X %04X %04X %04X\\n",
            snes_frame_counter, ur_zoo_block_seq, ur_zoo_last_block, pc24,
            (unsigned)g_snes->vPos, (unsigned)g_snes->hPos,
            (unsigned)cpu->A, (unsigned)cpu->X, (unsigned)cpu->Y, (unsigned)cpu->S);
}
"""
        return once(t, a, hook + a)
    put(game / "snesrecomp/runner/src/cpu_state.c", patch_cpu)
    def patch_beam(t):
        t = once(t, "#include <stdint.h>", "#include <stdint.h>\n#include <stdio.h>")
        a = "  if (!booting && g_snes->nmiEnabled) {"
        return once(t, a, """  extern int snes_frame_counter;
  if (snes_frame_counter >= 6172 && snes_frame_counter <= 6179)
    fprintf(stderr, "UR_ZOO_NGATE %d %06X %u %u %u %u %02X %02X %02X %04X\\n",
      snes_frame_counter, (unsigned)s_resume_pc, (unsigned)g_snes->vPos,
      (unsigned)g_snes->hPos, (unsigned)g_snes->nmiEnabled,
      (unsigned)g_snes->rdnmiPending, (unsigned)g_cpu.ram[0xAD],
      (unsigned)g_cpu.ram[0xC8], (unsigned)g_cpu.ram[0xC9], (unsigned)g_cpu.S);
""" + a)
    put(game / "snesrecomp/runner/src/beam_frame_driver.c", patch_beam)
    def patch_enable(t):
        a = "      snes->nmiEnabled = val & 0x80;"
        return once(t, a, """      {
        extern int snes_frame_counter;
        if (snes_frame_counter >= 6172 && snes_frame_counter <= 6179)
          fprintf(stderr, "UR_ZOO_NENABLE %d %u %u %u %u %02X\\n",
            snes_frame_counter, (unsigned)snes->vPos, (unsigned)snes->hPos,
            (unsigned)snes->nmiEnabled, (unsigned)snes->rdnmiPending, (unsigned)val);
      }
""" + a)
    put(game / "snesrecomp/runner/src/snes/snes.c", patch_enable)
    def patch_ppu(t):
        a = '    fprintf(stderr, "UR_CGRAM %d %u %u %u %u %u %u %u %u %u\\n",\n'
        hook = """    if (snes_frame_counter >= 6172 && snes_frame_counter <= 6179) {
        extern uint32_t ur_zoo_last_block;
        extern unsigned ur_zoo_block_seq;
        extern const char *g_last_recomp_func;
        fprintf(stderr, "UR_ZOO_NPORT %d %u %06X %u %02X %02X %u %u %s\\n",
                snes_frame_counter, ur_zoo_block_seq, ur_zoo_last_block,
                (unsigned)g_ppu_wlog_src, (unsigned)adr, (unsigned)val,
                (unsigned)g_snes->vPos, (unsigned)g_snes->hPos,
                g_last_recomp_func ? g_last_recomp_func : "?");
    }
"""
        return once(t, a, hook + a)
    put(game / "snesrecomp/runner/src/snes/ppu.c", patch_ppu)


def late_nmi_candidate(game):
    """Experimental block-boundary delivery of an actual late NMITIMEN edge.

    This is not production scheduling: the AOT boundary may be later than an
    instruction boundary, and handler nesting is intentionally excluded.
    """
    def beam(t):
        a = "static bool s_wai_halted;"
        t = once(t, a, a + r"""
#include <stdlib.h>
int ur_zoo_late_pending;
static bool ur_zoo_late_active, ur_zoo_late_handler;
void ur_zoo_late_arm(unsigned old, unsigned val, unsigned pending,
                     unsigned v, unsigned h) {
  if (!ur_zoo_late_active || ur_zoo_late_handler || old ||
      !(val & 128u) || !pending || v < 225u ||
      !getenv("UR_ZOO_LATE_NMI")) return;
  ur_zoo_late_pending = 1;
  fprintf(stderr, "UR_ZOO_LATE_ARM %u %u\n", v, h);
}
""")
        t = once(t, "  (void)interp_bridge_run_interrupt(&g_cpu, vector);",
            """  ur_zoo_late_handler = true;
  (void)interp_bridge_run_interrupt(&g_cpu, vector);
  ur_zoo_late_handler = false;""")
        t = once(t, "  const bool booting = s_resume_pc == 0;",
            """  ur_zoo_late_pending = 0;
  ur_zoo_late_active = true;
  const bool booting = s_resume_pc == 0;""")
        a = "void snes_beam_frame_driver_run_frame(void) {"
        t = once(t, a, r"""/* Late-edge-only architectural entry treatment. Snes9x cpuops.cpp
 * S9xOpcode_NMI charges opcode fetch + internal cycle, pushes PB/PC/P,
 * clears D/sets I, then reads the native vector. The pinned beam driver's
 * generic push helper only writes bytes; it never performs these charges
 * or flag transitions. Do not change ordinary frame-edge delivery here. */
static void ur_zoo_run_late_interrupt(uint64_t deadline) {
  if (g_cpu.emulation) abort(); /* native-mode experiment, no emulation claim */
  const uint32_t pc = s_resume_pc;
  const uint16_t sp = g_cpu.S;
  cpu_mirrors_to_p(&g_cpu);
  const unsigned prior_p = g_cpu.P;
  const uint64_t before = g_cpu.master_cycles;
  const uint64_t debt = beam_debt();
  const unsigned clocks = cpu_region_speed(pc) + 6u +
      cpu_region_speed(sp) + cpu_region_speed((uint16_t)(sp-1u)) +
      cpu_region_speed((uint16_t)(sp-2u)) + cpu_region_speed((uint16_t)(sp-3u)) +
      cpu_region_speed(0x00FFEAu) + cpu_region_speed(0x00FFEBu);
  cpu_push_interrupt_frame_at(&g_cpu, pc);
  g_cpu._flag_D = 0;
  g_cpu._flag_I = 1;
  cpu_mirrors_to_p(&g_cpu);
  g_cpu.cycles += 8u;
  g_cpu.master_cycles += clocks;
  snes_refresh_charge();
  snes_sync_master_clock(g_snes, g_cpu.master_cycles);
  cart_sync_coprocessors(g_snes->cart, g_cpu.master_cycles);
  const uint32_t vector = nmi_vector();
  fprintf(stderr, "UR_ZOO_LATE_ENTRY %06X %04X %02X %02X %u %llu %llu %u %u\n",
          (unsigned)pc, (unsigned)sp, prior_p, (unsigned)g_cpu.P, clocks,
          (unsigned long long)debt,
          (unsigned long long)(g_cpu.master_cycles-before),
          (unsigned)g_snes->vPos, (unsigned)g_snes->hPos);
  interp_bridge_set_master_deadline(deadline);
  ur_zoo_late_handler = true;
  int rc = interp_bridge_run_interrupt(&g_cpu, vector);
  ur_zoo_late_handler = false;
  interp_bridge_set_master_deadline(0);
  update_resume_pc();
  cpu_mirrors_to_p(&g_cpu);
  fprintf(stderr, "UR_ZOO_LATE_RETURN %06X %04X %02X %d %llu %u %u\n",
          (unsigned)s_resume_pc, (unsigned)g_cpu.S, (unsigned)g_cpu.P, rc,
          (unsigned long long)beam_debt(),
          (unsigned)g_snes->vPos, (unsigned)g_snes->hPos);
}
""" + a)
        a = "    if (irq_wanted()) {"
        t = once(t, a, r"""    if (ur_zoo_late_pending) {
      ur_zoo_late_pending = 0;
      g_snes->inNmi = true;
      s_wai_halted = false;
      fprintf(stderr, "UR_ZOO_LATE_ACCEPT %06X %u %u %02X %02X %02X %04X\n",
          (unsigned)s_resume_pc, (unsigned)g_snes->vPos,
          (unsigned)g_snes->hPos, (unsigned)g_cpu.ram[0xAD],
          (unsigned)g_cpu.ram[0xC8], (unsigned)g_cpu.ram[0xC9],
          (unsigned)g_cpu.S);
      ur_zoo_run_late_interrupt(frame_end);
      g_snes->inNmi = false;
      continue;
    }
""" + a)
        a = "}\n\nvoid snes_beam_frame_driver_draw_ppu_frame(void)"
        t = once(t, a, "  ur_zoo_late_active = false;\n  ur_zoo_late_pending = 0;\n" + a)
        return once(t, "  s_resume_pc = 0;\n  s_wai_halted = false;",
            "  ur_zoo_late_pending = 0;\n  ur_zoo_late_active = ur_zoo_late_handler = false;\n  s_resume_pc = 0;\n  s_wai_halted = false;")
    def regs(t):
        a = "      snes->nmiEnabled = val & 0x80;"
        return once(t, a, """      extern void ur_zoo_late_arm(unsigned, unsigned, unsigned, unsigned, unsigned);
      ur_zoo_late_arm(snes->nmiEnabled, val, snes->rdnmiPending, snes->vPos, snes->hPos);
""" + a)
    def bridge(t):
        a = "int interp_bridge_lle_master_deadline_reached(const CpuState *cpu) {"
        t = once(t, a, "extern int ur_zoo_late_pending;\n" + a)
        a = """        cpu->master_cycles >= s_lle_master_deadline;
    if (reached) {"""
        t = once(t, a, """        (cpu->master_cycles >= s_lle_master_deadline || ur_zoo_late_pending);
    if (reached) {""")
        a = """        if (auto_quiescent && s_lle_master_deadline &&
            cpu->master_cycles >= s_lle_master_deadline) {"""
        return once(t, a, """        if (auto_quiescent && s_lle_master_deadline &&
            (cpu->master_cycles >= s_lle_master_deadline || ur_zoo_late_pending)) {""")
    root = game / "snesrecomp/runner/src"
    put(root / "beam_frame_driver.c", beam)
    put(root / "snes/snes.c", regs)
    put(root / "snes/interp_bridge.c", bridge)

def tagged(path, label):
    return [l.split()[1:] for l in path.read_text().splitlines() if l.startswith(label + " ")]

def bound_ports(ops, ports):
    by_seq = {int(x[1]): x for x in ops}
    assert len(by_seq) == len(ops), "duplicate dispatch ordinal"
    for p in ports:
        if int(p[3]) != 0:
            continue
        o = by_seq[int(p[1])]
        assert o[0] == p[0] and o[2] == p[2], "unbound original CPU port"
    return by_seq

def compare(root):
    o = tagged(root / "reference.log", "UR_ZOO_ROP")
    rp = tagged(root / "reference.log", "UR_ZOO_RPORT")
    n = tagged(root / "native.log", "UR_ZOO_NBLOCK")
    np = tagged(root / "native.log", "UR_ZOO_NPORT")
    assert len(o)>100 and len(n)>100 and rp and np, (len(o),len(n),len(rp),len(np))
    bound_ports(o, rp)
    target = [p for p in rp if p[0] == "6175"]
    assert len(target) == 12 and all(int(p[3]) == 0 for p in target), target
    # Recover native events by actual host dump markers rather than matching
    # the original frame tag to a native internal counter.
    prior = None
    pending = []
    intervals = {}
    for line in (root / "native.log").read_text().splitlines():
        if line.startswith("UR_ZOO_NPORT "):
            pending.append(line.split()[1:])
        marker = re.fullmatch(r"script f=(\d+) dump qa01-frame-(\d+) ok", line)
        if marker:
            host, rel = map(int, marker.groups())
            assert host == 1017 + rel
            if prior is not None:
                assert rel == prior + 1
                intervals[rel] = pending
            prior, pending = rel, []
    assert sorted(intervals) == list(range(5151,5164))
    # A successful treatment may restore the previously absent writes.
    native_missing_interval = intervals[5158]
    # The raw port comparator verifies snapshot reconstruction independently.
    # Native block membership is a source-local clue only, not proof of opcode execution.
    writer_pcs = sorted({p[2] for p in target})
    near = {}
    for pc in writer_pcs:
        key = int(pc,16) & 0x7fffff
        near[pc] = [sum((int(x[2],16)&0x7fffff)==key and int(x[0])==f for x in n)
                    for f in range(6172,6180)]
    rd = tagged(root / "reference.log", "UR_ZOO_RDP")
    nd = tagged(root / "native.log", "UR_ZOO_NDP")
    assert rd and nd, "branch operands not exposed"
    rstate = tagged(root / "reference.log", "UR_ZOO_RSTATE")
    rnmi = tagged(root / "reference.log", "UR_ZOO_RNMI")
    nstate = tagged(root / "native.log", "UR_ZOO_NSTATE")
    ngate = tagged(root / "native.log", "UR_ZOO_NGATE")
    nenable = tagged(root / "native.log", "UR_ZOO_NENABLE")
    assert rstate and rnmi and nstate and ngate and nenable, "missing NMI phase witness"
    ob = bound_ports(o, [])
    assert all(x[:3] == ob[int(x[1])][:3] for x in rstate)
    nb = {int(x[1]):x for x in n}
    assert all(x[:3] == nb[int(x[1])][:3] for x in nstate)
    return {"late_arm":tagged(root / "native.log", "UR_ZOO_LATE_ARM"),
            "late_accept":tagged(root / "native.log", "UR_ZOO_LATE_ACCEPT"),
            "late_entry":tagged(root / "native.log", "UR_ZOO_LATE_ENTRY"),
            "late_return":tagged(root / "native.log", "UR_ZOO_LATE_RETURN"),
            "native_interval_5158":native_missing_interval,
            "original_state_transitions":rstate,"original_interrupt_acceptance":rnmi,
            "native_block_state_transitions":nstate,"native_frame_gate":ngate,
            "native_actual_enable_writes":nenable,
            "original_branch_prestate":rd, "native_consumed_paced_reads":nd,
            "original_dispatches":len(o),"native_aot_blocks":len(n),
            "original_port_contexts":len(rp),"native_port_contexts":len(np),
            "original_missing_group":target,"native_exact_block_entry_counts_by_local_frame":near,
            "scope":"original fetched dispatch PC; native AOT block entry only; no cross-clock pairing or course credit"}

def selftest():
    t='#include "cpu_trace.h"\n  cpu_trace_block(cpu, 0x80ABCD);\n'
    out,n=instrument_gen(t)
    assert n==1 and "ur_zoo_block(cpu, 0x80ABCD);" in out
    assert instrument_gen("/* no trace */") == ("/* no trace */",0)
    for bad in ("absent", "xx"):
        try: once(bad,"x","y")
        except ValueError: pass
        else: raise AssertionError("ambiguous/missing anchor accepted")
    op=[["6175","9","80ABCD","8D","230","600"]]
    port=[["6175","9","80ABCD","0","2122","4A","230","150"]]
    assert bound_ports(op,port)
    try: bound_ports(op,[["6175","9","80ABCE","0","2122","4A","230","150"]])
    except AssertionError: pass
    else: raise AssertionError("wrong original PC accepted")
    print("terminal source origin controls passed")

if __name__ == "__main__":
    action=sys.argv[1]
    if action=="selftest": selftest()
    elif action=="original": original(Path(sys.argv[2]))
    elif action=="native": native(Path(sys.argv[2])); late_nmi_candidate(Path(sys.argv[2]))
    elif action=="compare": print(json.dumps(compare(Path(sys.argv[2])),indent=2))
    else: raise ValueError(action)
