#!/usr/bin/env python3
"""Bounded actual-machine CGRAM port trace; no guest state modification."""
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

PIN = "25dcfe03b6615138c04c376ec83f7a52ca5fe5de"
ANCHOR = "void ppu_write(Ppu* ppu, uint8_t adr, uint8_t val) {\n"
HOOK = r"""  /* Diagnostic only: capture before the real machine port mutation.
   * Do not include scratch render replays or rely on the display journal,
   * which deliberately excludes bulk CGDATA. */
  if (ppu == raster_machine_ppu() && (adr == 0x21 || adr == 0x22) &&
      snes_frame_counter >= 6100 && snes_frame_counter <= 6250) {
    fprintf(stderr, "UR_CGRAM %d %u %u %u %u %u %u %u %u %u\n",
            snes_frame_counter, (unsigned)g_snes->vPos, (unsigned)g_snes->hPos,
            (unsigned)g_ppu_wlog_src, (unsigned)adr, (unsigned)val,
            (unsigned)ppu->cgramPointer, (unsigned)ppu->cgramSecondWrite,
            (unsigned)ppu->cgramBuffer, (unsigned)ppu->cgram[ppu->cgramPointer]);
  }
"""

def patch(path):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() == PIN
    src = data.decode()
    assert src.count(ANCHOR) == 1 and "UR_CGRAM" not in src
    path.write_bytes(src.replace(ANCHOR, ANCHOR + HOOK, 1).encode())

def words(path):
    data = path.read_bytes()
    assert len(data) == 512
    return list(struct.unpack("<256H", data))

def ref_apply(before, lines):
    out = before[:]
    ptr = low = None
    writes = []
    for line in lines:
        if line.startswith("#"):
            continue
        f, v, h, a, b, src = line.split("\t")
        reg, val = int(a, 16), int(b, 16)
        if reg == 0x2121:
            ptr, low = val, None
        elif reg == 0x2122:
            assert ptr is not None, "reference trace starts inside an address sequence"
            if low is None:
                low = val
            else:
                value = low | ((val & 127) << 8)
                writes.append([ptr, value, int(v), int(h), src])
                out[ptr] = value
                ptr, low = (ptr + 1) & 255, None
    assert low is None, "reference trace ends inside a word"
    return out, writes

def native_apply(before, events):
    out = before[:]
    writes = []
    for f, v, h, src, addr, val, ptr, second, low, old in events:
        assert addr in (0x21, 0x22) and second in (0, 1) and 0 <= ptr < 256
        assert old == out[ptr], ("native pre-write memory disagrees with replay", f, ptr, old, out[ptr])
        if addr == 0x22 and second:
            value = low | (val << 8)
            writes.append([ptr, value, v, h, src, f])
            out[ptr] = value
    return out, writes

MARKER = re.compile(r"script f=(\d+) dump qa01-frame-(\d+) ok")
def intervals(log):
    result, pending, previous = {}, [], None
    for line in log.splitlines():
        if line.startswith("UR_CGRAM "):
            fields = list(map(int, line.split()[1:]))
            assert len(fields) == 10
            pending.append(fields)
        m = MARKER.fullmatch(line)
        if m:
            host, rel = map(int, m.groups())
            assert host == 1017 + rel and rel not in result
            if previous is not None:
                assert rel == previous + 1
                result[rel] = pending
            else:
                result[rel] = []
            previous, pending = rel, []
    assert sorted(result) == list(range(5150, 5164))
    return result

def compare(root):
    report = json.loads((root / "report.json").read_text())
    assert report["course_id"] == "course:02"
    assert report["reference_entry"] == report["native_entry"] == 1017
    ev = intervals((root / "native.log").read_text())
    rows = []
    for i in range(5151, 5164):
        def path(side, rel, ext):
            return root / side / f"qa01-frame-{rel:06d}.{ext}"
        ref_before, ref_after = [words(path("ref", j, "cgram.bin")) for j in (i-1,i)]
        nat_before, nat_after = [words(path("native", j, "cgram.bin")) for j in (i-1,i)]
        ref, rw = ref_apply(ref_before, path("ref", i, "ppuw.tsv").read_text().splitlines())
        nat, nw = native_apply(nat_before, ev[i])
        rows.append({"relative": i, "ref_reconstruct_differences": sum(a!=b for a,b in zip(ref,ref_after)),
                     "native_reconstruct_differences": sum(a!=b for a,b in zip(nat,nat_after)),
                     "ref_writes": rw, "native_writes": nw,
                     "native_actual_port_events": len(ev[i]),
                     "raw_different_words": [j for j in range(256) if ref_after[j]!=nat_after[j]]})
    assert sum(r["native_actual_port_events"] for r in rows) > 0, "native actual port trace unexposed"
    return {"rows": rows, "scope": "actual port writes between dump markers; clocks are separate domains",
            "usa_course_credit": 0, "release_gate_credit": 0}

def selftest():
    base = [0]*256
    ref, rw = ref_apply(base, ["1\t2\t3\t2121\t6C\tcpu",
                              "1\t2\t4\t2122\t52\tcpu", "1\t2\t5\t2122\t4A\tcpu"])
    nat, nw = native_apply(base, [[1,2,3,0,33,108,0,0,0,0],
                                   [1,2,4,0,34,82,108,0,0,0],
                                   [1,2,5,0,34,74,108,1,82,0]])
    assert ref == nat and ref[108] == 0x4a52 and base[108] == 0
    assert rw[0][:2] == nw[0][:2] == [108,0x4a52]
    try:
        native_apply(base, [[1,2,5,0,34,74,108,1,82,1]])
    except AssertionError:
        pass
    else:
        raise AssertionError("wrong pre-write value accepted")
    assert native_apply(base, [])[0] != ref
    print("CGRAM consumed-port reconstruction controls passed")

if __name__ == "__main__":
    if sys.argv[1] == "patch":
        patch(Path(sys.argv[2]))
    elif sys.argv[1] == "selftest":
        selftest()
    else:
        print(json.dumps(compare(Path(sys.argv[2])), indent=2))
