"""Source-matched active-race and cross-course renderer experiment; no release credit."""
import json
import shutil
import sys
from pathlib import Path
from zoo_pixels import compare

def collect(replay, dest):
    # Select sparse scene tags by index, without inspecting raster values.
    scenes = sorted(p.name.removesuffix(".wram.bin") for p in (replay/"ref").glob("scene-*.wram.bin"))
    if len(scenes) < 2:
        raise ValueError("missing sparse race scenes")
    tags = sorted(set(scenes[i*(len(scenes)-1)//9] for i in range(10)) |
                  {"race-entered", "result-onset", "result-stable", "original-follow-32"})
    (dest/"tags.json").write_text(json.dumps(tags))
    for side in ("ref","native"):
        (dest/side).mkdir()
        for tag in tags:
            for ext in ("fb.bgrx","info.json","wram.bin","sram.bin"):
                source = replay/side/(tag+"."+ext)
                if source.is_file():
                    shutil.copyfile(source, dest/side/source.name)

def review(root):
    result = {}
    for course in ("zoom-zoo","dragster"):
        c,t = (root/arm/course for arm in ("control","treatment"))
        tags = json.loads((c/"tags.json").read_text())
        if tags != json.loads((t/"tags.json").read_text()):
            raise ValueError("control/treatment tag mismatch")
        out = {}
        for tag in tags:
            try:
                def raw(arm,side,ext):
                    return (arm/side/(tag+"."+ext)).read_bytes()
                def paired(arm):
                    a,b = (raw(arm,s,"fb.bgrx") for s in ("ref","native"))
                    ai,bi = (json.loads(raw(arm,s,"info.json")) for s in ("ref","native"))
                    return compare(a,b,ai,bi)
                x,y = paired(c),paired(t)
                if x["original_sha256"] != y["original_sha256"] or x["frame"] != y["frame"]:
                    raise ValueError("original control changed")
                if any(raw(c,s,e)!=raw(t,s,e) for s in ("ref","native") for e in ("wram.bin","sram.bin")):
                    raise ValueError("guest state changed across arms")
                raster = raw(c,"ref","fb.bgrx")
                out[tag] = {"control":x,"treatment":y,
                            "original_lit":any(raster[i:i+3]!=bytes(3) for i in range(0,len(raster),4))}
            except (OSError,ValueError,KeyError) as exc:
                out[tag]={"invalid":str(exc)}
        result[course]=out
    return {"courses":result,"usa_course_credit":0,"release_gate_credit":0}
if __name__=="__main__":
    if sys.argv[1]=="collect":
        collect(Path(sys.argv[2]),Path(sys.argv[3]))
    else:
        print(json.dumps(review(Path(sys.argv[2])),indent=2))
