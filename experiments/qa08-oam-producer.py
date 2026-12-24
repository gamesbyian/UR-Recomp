#!/usr/bin/env python3
"""Observe OAM producer writes and renderer-consumed snapshots; no guest changes."""
import hashlib
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path

LO, HI = 4025, 4182
LINES = (1, 92, 154, 224)
FRAMES = list(range(4027,4036))+list(range(4043,4052))+list(range(4171,4180))

def patch(root):
    p = root/"runner/src/snes/ppu.c"
    s = p.read_text()
    def once(a,b):
        nonlocal s
        if s.count(a)!=1: raise ValueError("OAM trace anchor drift: "+a[:80])
        s=s.replace(a,b,1)
    once("void ppu_runLine(Ppu* ppu, int line) {", """/* QA08 observation only; files in the ephemeral runner directory. */
static FILE *qa08_trace_file(const char *name) {
  const char *dir = getenv("UR_QA08_TRACE_DIR");
  if (!dir) return NULL;
  char path[1024];
  if (snprintf(path, sizeof(path), "%s/%s", dir, name) >= (int)sizeof(path))
    abort();
  FILE *f = fopen(path, "ab");
  if (!f) abort();
  return f;
}
static void qa08_oam_line(Ppu *ppu, int line) {
  unsigned counter = (unsigned)snes_frame_counter;
  if (counter < 4026 || counter > 4183 ||
      (line != 1 && line != 92 && line != 154 && line != 224)) return;
  static FILE *f;
  if (!f) f = qa08_trace_file("lines.bin");
  if (!f) return;
  uint32_t head[2] = {counter, (uint32_t)line};
  if (fwrite(head, sizeof(head), 1, f)!=1 ||
      fwrite(ppu->oam, sizeof(ppu->oam), 1, f)!=1 ||
      fwrite(ppu->highOam, sizeof(ppu->highOam), 1, f)!=1) abort();
}
void ppu_runLine(Ppu* ppu, int line) {
  qa08_oam_line(ppu, line);""")
    once("void ppu_write(Ppu* ppu, uint8_t adr, uint8_t val) {\n  ppu_wlog_note(adr, val);",
         """void ppu_write(Ppu* ppu, uint8_t adr, uint8_t val) {
  if (snes_frame_counter >= 4025 && snes_frame_counter <= 4182 &&
      adr >= 2 && adr <= 4 && ppu == raster_machine_ppu() &&
      g_ppu_wlog_src <= kPpuWlogHdma) {
    static FILE *f;
    if (!f) f = qa08_trace_file("writes.tsv");
    if (f) fprintf(f, "%u\\t%u\\t%u\\t%04X\\t%02X\\t%u\\n",
                   (unsigned)snes_frame_counter, (unsigned)g_snes->vPos,
                   (unsigned)g_snes->hPos, (unsigned)(0x2100u|adr),
                   (unsigned)val, (unsigned)g_ppu_wlog_src);
  }
  ppu_wlog_note(adr, val);""")
    p.write_text(s)

def sha(b): return hashlib.sha256(b).hexdigest()

def journal(path, native=False):
    rows=[]
    for l in path.read_text().splitlines():
        if l.startswith("#"):
            if "truncated" in l: raise ValueError("truncated original journal")
            continue
        frame,v,h,addr,val,src=l.split("\t")
        addr=int(addr,16)
        if addr not in (0x2102,0x2103,0x2104): continue
        if native: src=("cpu","dma","hdma")[int(src)]
        rows.append((int(frame),int(v),int(h),addr,int(val,16),src))
    return rows

def describe(rows):
    return dict(count=len(rows),first_vh=list(rows[0][1:3]) if rows else None,
                last_vh=list(rows[-1][1:3]) if rows else None,
                visible=sum(1<=x[1]<=224 for x in rows),
                vblank=sum(x[1]>=225 for x in rows),
                data_sha256=sha(bytes(x[4] for x in rows)),
                register_sequence_sha256=sha(bytes(x[3]&255 for x in rows)))

def compare(root,out):
    prior=json.loads((out/"comparison.json").read_text())["rows"]
    by_f={x["frame"]:x for x in prior}
    if not all(by_f[f]["historical_mask"] for f in (4031,4175)) or by_f[4047]["wrong_rgb5"]:
        raise ValueError("positive or negative raster control lost")
    native=root/"native/trace"
    raw=(native/"lines.bin").read_bytes()
    if not raw or len(raw)%552: raise ValueError("invalid native line snapshot records")
    lines=defaultdict(list)
    for i in range(0,len(raw),552):
        counter,line=struct.unpack_from("<II",raw,i)
        lines[counter-1,line].append(raw[i+8:i+552])
    writes=defaultdict(list)
    for x in journal(native/"writes.tsv",True): writes[x[0]].append(x)
    if not writes: raise ValueError("native OAM write trace empty")
    result=[]
    for f in FRAMES:
        stem=root/"ref/state"/f"phase_{f+1:06d}"
        info=json.loads(stem.with_suffix(".info.json").read_text())
        ref=stem.with_suffix(".oam.bin").read_bytes()
        rr=journal(stem.with_suffix(".ppuw.tsv"))
        if any(x[0]!=f+1 for x in rr): raise ValueError("original frame journal mismatch")
        if not rr: raise ValueError("original OAM journal empty")
        r=dict(frame=f,original_host_frame=f+1,
               original_dma=describe([x for x in rr if x[5]=="dma" and x[3]==0x2104]),
               original_all=describe(rr),native_write_candidates=[],native_line_candidates=[])
        for n in (f-1,f,f+1):
            nw=writes[n]
            dma=describe([x for x in nw if x[5]=="dma" and x[3]==0x2104])
            r["native_write_candidates"].append(dict(raw_counter=n,dma=dma,all=describe(nw),
                dma_equal=dma["count"]>0 and dma["count"]==r["original_dma"]["count"] and dma["data_sha256"]==r["original_dma"]["data_sha256"]))
            for line in LINES:
                snaps=lines[n,line]
                r["native_line_candidates"].append(dict(presentation_index=n,line=line,count=len(snaps),
                    hashes=[sha(b) for b in snaps],postrun_oam_equal=[b==ref for b in snaps]))
        if any(not lines[f,line] for line in LINES):
            raise ValueError("missing native line snapshot at "+str(f))
        result.append(r)
    (out/"oam-producer-chronology.json").write_text(json.dumps(dict(
        rows=result,scope="original journal host labels; native raw writer counter and separate presentation index; raw OAM and journal bytes remain ephemeral; no beam equivalence inferred",
        native_line_record_count=len(raw)//552,native_write_event_count=sum(map(len,writes.values())),course_credit=0),indent=2))
if __name__=="__main__":
    if sys.argv[1]=="patch": patch(Path(sys.argv[2]))
    elif sys.argv[1]=="compare": compare(Path(sys.argv[2]),Path(sys.argv[3]))
    else: raise ValueError("unknown command")
