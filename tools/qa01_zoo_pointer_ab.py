"""Independent Zoo baseline/treatment comparison. No admission or frame offsets."""
import hashlib
import json
import sys
from pathlib import Path

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def relative_native_input(path, entry):
    """Native supplied starts are absolute; compare only calibrated relative masks."""
    rows = []
    for line in path.read_text(encoding="ascii").splitlines():
        start, duration, mask = line.split(":")
        start, duration, mask = int(start), int(duration), int(mask, 16)
        if start < entry or duration < 1 or not 0 < mask <= 0xFFF:
            raise ValueError("invalid native controller interval")
        if rows and start - entry < rows[-1][0] + rows[-1][1]:
            raise ValueError("overlapping or reversed controller intervals")
        rows.append((start - entry, duration, mask))
    if not rows:
        raise ValueError("empty native input")
    return rows

def compare(root):
    b, t = (root / arm for arm in ("baseline", "repaired"))
    x, y = (json.loads((p / "report.json").read_text()) for p in (b,t))
    for key in ("course_id","rom_sha256","original_movie_sha256","source_sram_sha256",
                "reference_core_sha256","original_source_event"):
        if x[key] != y[key]:
            raise ValueError("control drift: " + key)
    if x["native_executable_sha256"] == y["native_executable_sha256"]:
        raise ValueError("no distinct treatment executable")
    if x["name"] != "zoom-zoo" or not all(z["comparison"]["both_reached_terminal_menu"] for z in (x,y)):
        raise ValueError("missing complete Zoo event")
    for f in ("ref.input","complete.script"):
        if digest(b/f) != digest(t/f):
            raise ValueError("input or route drift: " + f)
    if relative_native_input(b/"pinned-baldosa.input", x["native_entry"]) != relative_native_input(t/"pinned-baldosa.input", y["native_entry"]):
        raise ValueError("relative native input drift")
    for p, report in ((b,x),(t,y)):
        if relative_native_input(p/"ref.input", report["reference_entry"]) != relative_native_input(p/"pinned-baldosa.input", report["native_entry"]):
            raise ValueError("original/native relative input drift: " + p.name)
    tags = ("race-entered","result-onset","result-stable",*(f"scene-{i:05d}" for i in range(5034,5047)))
    raw = {}
    for side in ("ref","native"):
        raw[side] = {}
        for tag in tags:
            name = side+"/"+tag+".wram.bin"
            a,c = b/name,t/name
            if a.stat().st_size != 131072 or c.stat().st_size != 131072:
                raise ValueError("invalid raw capture "+name)
            raw[side][tag] = [digest(a),digest(c)]
            if side == "ref" and raw[side][tag][0] != raw[side][tag][1]:
                raise ValueError("original control drift: "+name)
    return {"credit":0,"raw":raw,"arms":{
      arm:{"entry":[z["reference_entry"],z["native_entry"]],
           "comparison":z["comparison"],"executable":z["native_executable_sha256"]}
      for arm,z in (("baseline",x),("repaired",y))}}

if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1])),indent=2))
