#!/usr/bin/env python3
"""Bounded actual-return APU port trace, not a production runtime change."""
import gzip, hashlib, json, sys, csv
from pathlib import Path

DECL = "static void ur_phase_trace(char kind, int port, unsigned value, uint64_t target);\n"
BODY = r'''
/* Trace the exact returned CPU port value or requested write, plus actual
 * frame boundary. No extra guest read, lock, advance, or substituted value. */
static FILE *ur_phase_file;
static uint64_t ur_phase_rows;
static void ur_phase_close(void) {
  if (!ur_phase_file) return;
  if (fprintf(ur_phase_file, "# complete,%llu\n",
              (unsigned long long)ur_phase_rows) < 0 ||
      fclose(ur_phase_file) != 0) abort();
  ur_phase_file = NULL;
}
static void ur_phase_trace(char kind, int port, unsigned value, uint64_t target) {
  extern Snes *g_snes;
  if (snes_frame_counter < 740 || snes_frame_counter > 1020) return;
  if (!ur_phase_file) {
    if (!getenv("UR_QA_APU_PORT_TRACE")) return;
    ur_phase_file = fopen("ur-apu-port-phase.csv", "w");
    if (!ur_phase_file || atexit(ur_phase_close)) abort();
    if (fputs("frame,kind,port,value,master,target,spc,h,v,speculative\n",
              ur_phase_file) < 0) abort();
  }
  if (fprintf(ur_phase_file, "%d,%c,%d,%u,%llu,%llu,%llu,%u,%u,%u\n",
      snes_frame_counter, kind, port, value,
      (unsigned long long)g_cpu.master_cycles,
      (unsigned long long)target,
      (unsigned long long)g_snes->apu->portClock,
      (unsigned)g_snes->hPos, (unsigned)g_snes->vPos,
      (unsigned)g_rtl_speculative_frame) < 0) abort();
  ++ur_phase_rows;
}
'''
def once(s,a,b):
    if s.count(a)!=1: raise ValueError("trace source anchor drift: "+a)
    return s.replace(a,b,1)

def transform(s):
    s=once(s,"uint8 rtl_apu_port_observers_read(uint16 reg, uint8 value) {",
           DECL+"static uint64_t rtl_apu_guest_cycle(void);\nuint8 rtl_apu_port_observers_read(uint16 reg, uint8 value) {")
    s=once(s,"if (s_apu_read_observers[i](reg, &value)) break;\n  return value;",
           "if (s_apu_read_observers[i](reg, &value)) break;\n  if (snes_frame_counter >= 740 && snes_frame_counter <= 1020)\n    ur_phase_trace('R', reg & 3, value, rtl_apu_guest_cycle());\n  return value;")
    s=once(s,"// $420D bit 0 (FastROM / MEMSEL):",BODY+"\n// $420D bit 0 (FastROM / MEMSEL):")
    s=once(s,"  audio_trace_on_cpu_port_write(port, val);\n\n  if (!g_apu_frame_time_valid)",
           "  audio_trace_on_cpu_port_write(port, val);\n  if (snes_frame_counter >= 740 && snes_frame_counter <= 1020)\n    ur_phase_trace('W', port, val, rtl_apu_guest_cycle());\n\n  if (!g_apu_frame_time_valid)")
    s=once(s,"  audio_trace_on_guest_sync(1, g_snes->apu->portClock - before);",
           "  ur_phase_trace('B', -1, synced, boundary);\n  audio_trace_on_guest_sync(1, g_snes->apu->portClock - before);")
    return s

def check(raw):
    lines=raw.decode("ascii").splitlines()
    assert lines[0]=="frame,kind,port,value,master,target,spc,h,v,speculative"
    assert lines[-1].startswith("# complete,")
    rows=list(csv.DictReader(lines[:-1]))
    assert len(rows)==int(lines[-1].split(",")[1])
    assert rows
    boundaries=[]
    counts={}
    for r in rows:
        assert set(r)=={"frame","kind","port","value","master","target","spc","h","v","speculative"}
        f=int(r["frame"]); k=r["kind"]; port=int(r["port"]); val=int(r["value"])
        assert 740<=f<=1020 and k in ("R","W","B")
        assert int(r["speculative"]) in (0,1)
        assert all(int(r[x])>=0 for x in ("master","target","spc","h","v"))
        if k=="B":
            assert port==-1 and val==1
            boundaries.append(f)
        else: assert 0<=port<=3 and 0<=val<=255
        counts[k]=counts.get(k,0)+1
    assert set(boundaries)==set(range(740,1021)), boundaries
    assert counts.get("R",0) and counts.get("W",0)
    return {"rows":len(rows),"counts":counts,"boundaries":len(boundaries),
            "raw_bytes":len(raw),"raw_sha256":hashlib.sha256(raw).hexdigest()}

def main():
    if sys.argv[1]=="apply":
        p=Path(sys.argv[2]); s=p.read_text()
        t=transform(s)
        # Reapplying or deleting the exact source anchor must fail closed.
        for bad in (t,s.replace("  audio_trace_on_guest_sync(1, g_snes->apu->portClock - before);","")):
            try: transform(bad)
            except ValueError: pass
            else: raise AssertionError("source negative accepted")
        p.write_text(t)
    else:
        p=Path(sys.argv[2]); out=Path(sys.argv[3]); raw=p.read_bytes()
        report=check(raw)
        for bad in (raw.rsplit(b"# complete,",1)[0],raw.replace(b"# complete,",b"# complete,9",1)):
            try: check(bad)
            except (AssertionError,ValueError): pass
            else: raise AssertionError("truncated/wrong count negative accepted")
        with gzip.open(out/"apu-port-phase.csv.gz","wb",compresslevel=6) as f: f.write(raw)
        with gzip.open(out/"apu-port-phase.csv.gz","rb") as f: assert f.read()==raw
        (out/"apu-port-phase-manifest.json").write_text(json.dumps(report,sort_keys=True)+"\n")
        print(report)
if __name__=="__main__": main()
