"""Read-only CPU register witness for pinned Zoo follow-through.
Classify raw differences without masking or granting acceptance.
"""
import argparse
import json
from pathlib import Path

def once(s, marker, replacement):
    if s.count(marker) != 1:
        raise ValueError("pinned register observer marker drift: " + marker)
    return s.replace(marker, replacement, 1)

def native(s):
    marker = r'  fprintf(f, "{\n  \"frame\": %u,\n", frame);'
    return once(s, marker, marker + "\n" +
        r'  fprintf(f, "  \"guest_s\": %u, \"guest_d\": %u,\n", (unsigned)g_cpu.S, (unsigned)g_cpu.D);')

def reference(s):
    marker = 'jbuf j = { out, cap, 0, false };'
    start = s.index("SNESREF_EXPORT size_t snesref_dbg_regs_json(")
    prefix, tail = s[:start], s[start:]
    marker = r'	j.f("\"v_counter\":%d,\n\"h_cycles\":%d,\n", CPU.V_Counter, CPU.Cycles);'
    return prefix + once(tail, marker, marker + "\n" +
        r'	j.f("\"guest_s\":%u,\n\"guest_d\":%u,\n", (unsigned)Registers.S.W, (unsigned)Registers.D.W);')

def classify(a, b, sp_a, sp_b):
    if len(a) != 131072 or len(b) != 131072:
        raise ValueError("not complete WRAM")
    if any(type(x) is not int or not 0 <= x <= 65535 for x in (sp_a, sp_b)):
        raise ValueError("invalid or missing observed S")
    diffs = [i for i, (x, y) in enumerate(zip(a,b)) if x != y]
    below = [i for i in diffs if 0x100 <= i <= 0x1ff and i <= min(sp_a, sp_b)]
    return {"reference_s":sp_a,"native_s":sp_b,"offsets":diffs,
            "below_both_stack_pointers":below,
            "unclassified_offsets":[i for i in diffs if i not in below],
            "raw_equal":not diffs}

def report(root):
    result = {}
    refs = {f.name for f in (root/"ref").glob("*.wram.bin")}
    natives = {f.name for f in (root/"native").glob("*.wram.bin")}
    if refs != natives:
        raise ValueError("unpaired WRAM samples")
    for f in sorted((root/"ref").glob("*.wram.bin")):
        tag=f.name.removesuffix(".wram.bin")
        p=root/"native"/f.name
        ar=json.loads((f.parent/(tag+".regs.json")).read_text())
        br=json.loads((p.parent/(tag+".regs.json")).read_text())
        row=classify(f.read_bytes(),p.read_bytes(),ar["guest_s"],br["guest_s"])
        row["reference_d"]=ar["guest_d"]
        row["native_d"]=br["guest_d"]
        result[tag]=row
    if not {"race-entered","result-onset","result-stable"} <= result.keys():
        raise ValueError("missing primary anchors")
    if not any(k.startswith("zoo-next-bowl-") for k in result):
        raise ValueError("missing next-course observations")
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode", choices=["patch","report"])
    p.add_argument("paths",nargs="+",type=Path)
    a=p.parse_args()
    if a.mode=="patch":
        n,r=a.paths
        ns,rs=native(n.read_text()),reference(r.read_text())
        n.write_text(ns); r.write_text(rs)
    else:
        print(json.dumps(report(a.paths[0]),indent=2))
if __name__=="__main__":
    main()
