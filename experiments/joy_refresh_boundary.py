#!/usr/bin/env python3
"""Falsifiable scoped refresh-settlement treatment. Same binary for both arms.

Advance the existing refresh accountant's remainder through actual parked
beam time without charging the CPU. This is not an absolute H=538 model.
Neither arm changes input, source ROM, or reference execution.
"""
from collections import Counter
import json
from pathlib import Path
import sys
from input_returns import once
from zoo_input_instruction import parse

HEAD = "uint8_t cpu_read8_paced(CpuState *cpu, uint8_t bank, uint16_t addr) {"
WORD = "uint16_t cpu_read16_paced(CpuState *cpu, uint8_t bank, uint16_t addr) {"
END = "\nvoid cpu_write8_paced("
HELPER = r"""
/* UR_JOY_REFRESH_BOUNDARY: diagnostic, not production timing. */
extern void snes_refresh_charge(void);
extern void snes_refresh_state_get(uint64_t *, uint64_t *);
static void ur_joy_refresh(CpuState *cpu, uint8_t bank, uint16_t addr) {
    if (cpu != &g_cpu || !is_hw_reg(bank, addr) || addr < 0x4218 || addr > 0x421b)
        return;
    static int mode = -1;
    if (mode < 0) {
        const char *v = getenv("UR_JOY_REFRESH_TREATMENT");
        mode = v && v[0] == '1' && v[1] == 0;
    }
    uint64_t before = cpu->master_cycles, phase, watermark, after_phase, after_watermark;
    snes_refresh_state_get(&phase, &watermark);
    /* Observe only; parked-phase treatment is applied in the beam driver. */
    snes_refresh_state_get(&after_phase, &after_watermark);
    extern int snes_frame_counter;
    if (snes_frame_counter >= 1017 && snes_frame_counter <= 6451)
        fprintf(stderr, "QA01REFRESH mode=%d f=%d reg=%04X before=%llu after=%llu phase=%llu watermark=%llu after_phase=%llu after_watermark=%llu\n",
                mode, snes_frame_counter, (unsigned)addr,
                (unsigned long long)before, (unsigned long long)cpu->master_cycles,
                (unsigned long long)phase, (unsigned long long)watermark,
                (unsigned long long)after_phase, (unsigned long long)after_watermark);
}
"""
def patch(s):
    if "UR_JOY_REFRESH_BOUNDARY" in s:
        raise ValueError("duplicate treatment")
    if any(s.count(x)!=1 for x in (HEAD, WORD, END)):
        raise ValueError("paced helper source drift")
    i,j,k=s.index(HEAD),s.index(WORD),s.index(END)
    if not i<j<k: raise ValueError("helper order drift")
    byte=once(s[i:j], "    return cpu_read8(cpu, bank, addr);",
              "    ur_joy_refresh(cpu, bank, addr);\n    return cpu_read8(cpu, bank, addr);")
    word=s[j:k]
    word=once(word, "        uint8 lo = ReadRegOpenBus(addr, cpu->open_bus);",
              "        ur_joy_refresh(cpu, bank, addr);\n        uint8 lo = ReadRegOpenBus(addr, cpu->open_bus);")
    word=once(word, "        uint8 hi = ReadRegOpenBus((uint16)(addr + 1), cpu->open_bus);",
              "        ur_joy_refresh(cpu, bank, (uint16)(addr + 1));\n        uint8 hi = ReadRegOpenBus((uint16)(addr + 1), cpu->open_bus);")
    return s[:i]+HELPER+byte+word+s[k:]

def selftest():
    fixture=HEAD+"\n    return cpu_read8(cpu, bank, addr);\n}\n"+WORD+"""
        uint8 lo = ReadRegOpenBus(addr, cpu->open_bus);
        uint8 hi = ReadRegOpenBus((uint16)(addr + 1), cpu->open_bus);
}\n"""+END+"void)"
    result=patch(fixture)
    assert "if (mode) snes_refresh_charge();" not in result
    assert result.count("    ur_joy_refresh(cpu, bank, addr);")==2
    assert result.count("    ur_joy_refresh(cpu, bank, (uint16)(addr + 1));")==1
    assert result.count("ReadRegOpenBus(")==fixture.count("ReadRegOpenBus(")
    assert "cpu != &g_cpu || !is_hw_reg(bank, addr) || addr < 0x4218 || addr > 0x421b" in result
    for bad in (result, fixture.replace("uint8 hi", "uint8_t hi"),fixture.replace(HEAD,"")):
        try: patch(bad)
        except ValueError: pass
        else: raise AssertionError("drift accepted")
    print("scoped treatment source and negative controls PASS")


PARK = """static void advance_parked(uint64_t until) {
  g_cpu.master_cycles = until;
  snes_refresh_exempt();
"""
PARK_TREAT = r"""static void advance_parked(uint64_t until) {
  uint64_t ur_park_start = g_cpu.master_cycles;
  g_cpu.master_cycles = until;
  snes_refresh_exempt();
  /* UR_PARK_REFRESH_PHASE: do not charge CPU for parked time.
   * Advance only the remainder through the actual forward parked interval. */
  extern void snes_refresh_state_get(uint64_t *, uint64_t *);
  extern void snes_refresh_state_set(uint64_t, uint64_t);
  static int mode = -1;
  static unsigned logged;
  if (mode < 0) {
    const char *v = getenv("UR_JOY_REFRESH_TREATMENT");
    mode = v && v[0] == '1' && v[1] == 0;
  }
  uint64_t phase, watermark, after_phase, after_watermark;
  snes_refresh_state_get(&phase, &watermark);
  uint64_t delta = until >= ur_park_start ? until - ur_park_start : 0;
  if (mode && delta) snes_refresh_state_set((phase + delta % 1364u) % 1364u, watermark);
  snes_refresh_state_get(&after_phase, &after_watermark);
  if (delta && logged < 512u) {
    ++logged;
    fprintf(stderr, "QA01PARK mode=%d start=%llu until=%llu phase=%llu after_phase=%llu watermark=%llu after_watermark=%llu master=%llu\\n",
      mode, (unsigned long long)ur_park_start, (unsigned long long)until,
      (unsigned long long)phase, (unsigned long long)after_phase,
      (unsigned long long)watermark, (unsigned long long)after_watermark,
      (unsigned long long)g_cpu.master_cycles);
  }
"""
def patch_park(s):
    if "UR_PARK_REFRESH_PHASE" in s or s.count(PARK)!=1:
        raise ValueError("parked source drift or duplicate")
    return "#include <stdio.h>\n#include <stdlib.h>\n"+s.replace(PARK,PARK_TREAT,1)

def park_selftest():
    result=patch_park(PARK)
    assert result.count("snes_refresh_exempt();")==1
    assert result.count("g_cpu.master_cycles = until;")==1
    assert "until >= ur_park_start" in result
    assert "(phase + delta % 1364u) % 1364u, watermark" in result
    for bad in (result,PARK.replace("snes_refresh_exempt();","")):
        try: patch_park(bad)
        except ValueError: pass
        else: raise AssertionError("park drift accepted")


def review(root):
    report={}
    previous=None
    for arm,mode in (("control",0),("treatment",1)):
        p=root/arm
        orig=parse((p/"reference.log").read_text(),False)
        log=(p/"native.log").read_text()
        rows=parse(log,True)
        charges=[dict(x.split("=",1) for x in line.split()[1:])
                 for line in log.splitlines() if line.startswith("QA01REFRESH ")]
        if not charges or any(int(c["mode"])!=mode for c in charges):
            raise ValueError("missing or misbound actual treatment")
        if len(rows)!=len(charges):
            raise ValueError("refresh calls are not paired to actual retained register returns")
        amounts=Counter()
        for c,r in zip(charges,rows):
            if (c["f"],c["reg"],c["after"])!=(r["f"],r["reg"],r["master"]):
                raise ValueError("refresh/return context not paired")
            delta=int(c["after"])-int(c["before"])
            if delta or c["phase"]!=c["after_phase"] or c["watermark"]!=c["after_watermark"]:
                raise ValueError("invalid charge or mutated control")
            amounts[delta]+=1
        key=lambda x:(x["reg"],x["value"])
        clocks=Counter()
        for a,b,c,d in zip(orig,orig[1:],rows,rows[1:]):
            if a["f"]==b["f"] and c["f"]==d["f"]:
                ref=(int(b["v"])-int(a["v"]))*1364+int(b["h"])-int(a["h"])
                native=int(d["master"])-int(c["master"])
                clocks[(ref,native)]+=1
        parks=[dict(x.split("=",1) for x in line.split()[1:]) for line in log.splitlines() if line.startswith("QA01PARK ")]
        changed=0
        for row in parks:
            vals={k:int(v) for k,v in row.items()}
            delta=vals["until"]-vals["start"]
            expect=(vals["phase"]+delta)%1364 if mode else vals["phase"]
            if vals["mode"]!=mode or delta<=0 or vals["after_phase"]!=expect or vals["master"]!=vals["until"] or vals["watermark"]!=vals["after_watermark"] or vals["watermark"]!=vals["until"]:
                raise ValueError("park treatment charged time or misaccounted phase")
            changed+=vals["phase"]!=vals["after_phase"]
        if not parks or (mode and not changed) or (not mode and changed):
            raise ValueError("missing positive parked-phase treatment/control")
        data={"park_samples":len(parks),"park_phase_changes":changed,"actual_charge_counts":dict(amounts),"original_rows":len(orig),"native_rows":len(rows),
              "ordered_payload_equal":list(map(key,orig))==list(map(key,rows)),
              "local_interval_counts":{str(k):v for k,v in clocks.items()}}
        raw={}
        for f in sorted((p/"bounded-raw"/"retained").glob("*.bin")): raw[f.name]=f.read_bytes()
        if len(raw)!=72: raise ValueError("missing raw frame controls")
        if previous is not None:
            data["same_side_changed_files"]=[n for n in raw if raw[n]!=previous[n]]
            # Both arms are read-only at joy boundaries; only park changes phase.
        previous=raw
        report[arm]=data
    for name in ("ref.input","pinned-baldosa.input","complete.script"):
        if (root/"control"/name).read_bytes()!=(root/"treatment"/name).read_bytes():
            raise ValueError("input/script drift: "+name)
    report["course_credit"]=0
    print(json.dumps(report,indent=2))

if __name__=="__main__":
    if sys.argv[1]=="selftest": selftest(); park_selftest()
    elif sys.argv[1]=="stage-park":
        p=Path(sys.argv[2]); p.write_text(patch_park(p.read_text()))
    elif sys.argv[1]=="stage":
        p=Path(sys.argv[2]); p.write_text(patch(p.read_text()))
    elif sys.argv[1]=="review": review(Path(sys.argv[2]))
    else: raise ValueError("unknown stage")
