#!/usr/bin/env python3
"""Falsifiable scoped refresh-settlement treatment. Same binary for both arms.

Use the already-existing refresh accountant at actual AOT auto-joy byte
boundaries; this is not a model of the hardware's absolute H=538 phase.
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
    if (mode) snes_refresh_charge();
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
    assert result.count("if (mode) snes_refresh_charge();")==1
    assert result.count("    ur_joy_refresh(cpu, bank, addr);")==2
    assert result.count("    ur_joy_refresh(cpu, bank, (uint16)(addr + 1));")==1
    assert result.count("ReadRegOpenBus(")==fixture.count("ReadRegOpenBus(")
    assert "cpu != &g_cpu || !is_hw_reg(bank, addr) || addr < 0x4218 || addr > 0x421b" in result
    for bad in (result, fixture.replace("uint8 hi", "uint8_t hi"),fixture.replace(HEAD,"")):
        try: patch(bad)
        except ValueError: pass
        else: raise AssertionError("drift accepted")
    print("scoped treatment source and negative controls PASS")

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
            if delta<0 or delta%40 or (not mode and (delta or c["phase"]!=c["after_phase"] or c["watermark"]!=c["after_watermark"])):
                raise ValueError("invalid charge or mutated control")
            amounts[delta]+=1
        key=lambda x:(x["reg"],x["value"])
        clocks=Counter()
        for a,b,c,d in zip(orig,orig[1:],rows,rows[1:]):
            if a["f"]==b["f"] and c["f"]==d["f"]:
                ref=(int(b["v"])-int(a["v"]))*1364+int(b["h"])-int(a["h"])
                native=int(d["master"])-int(c["master"])
                clocks[(ref,native)]+=1
        data={"actual_charge_counts":dict(amounts),"original_rows":len(orig),"native_rows":len(rows),
              "ordered_payload_equal":list(map(key,orig))==list(map(key,rows)),
              "local_interval_counts":{str(k):v for k,v in clocks.items()}}
        raw={}
        for f in sorted((p/"bounded-raw"/"retained").glob("*.bin")): raw[f.name]=f.read_bytes()
        if len(raw)!=72: raise ValueError("missing raw frame controls")
        if previous is not None:
            data["same_side_changed_files"]=[n for n in raw if raw[n]!=previous[n]]
            if not any(int(k)>0 for k in amounts): raise ValueError("treatment never actually settled a charge")
        previous=raw
        report[arm]=data
    for name in ("ref.input","pinned-baldosa.input","complete.script"):
        if (root/"control"/name).read_bytes()!=(root/"treatment"/name).read_bytes():
            raise ValueError("input/script drift: "+name)
    report["course_credit"]=0
    print(json.dumps(report,indent=2))

if __name__=="__main__":
    if sys.argv[1]=="selftest": selftest()
    elif sys.argv[1]=="stage":
        p=Path(sys.argv[2]); p.write_text(patch(p.read_text()))
    elif sys.argv[1]=="review": review(Path(sys.argv[2]))
    else: raise ValueError("unknown stage")
