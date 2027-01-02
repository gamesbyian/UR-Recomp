#!/usr/bin/env python3
"""Bounded actual guest RGB comparison; no acceptance assertion."""
import hashlib
import json
import sys
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw
from probe_original_event_complete import observed_dump_frame

replay, producer, out = map(Path, sys.argv[1:4])
rc = int(sys.argv[4])
def sha(b):
    return hashlib.sha256(b).hexdigest()
tags = [f"qa01-frame-{f:06d}" for f in range(4650,4703)] + ["result-onset"] + [f"visible-post-{f:02d}" for f in range(1,6)] + ["result-stable"]
sides = {}
images = {}
for side, sub, logname in (("original","ref","reference.log"),("native","native","native.log")):
    folder = replay / sub
    log = (replay / logname).read_text()
    origin = observed_dump_frame(log, "race-entered")
    result = observed_dump_frame(log, "result-onset")
    frames = []
    for tag in tags:
        frame = observed_dump_frame(log, tag)
        info = json.loads((folder / (tag + ".info.json")).read_text())
        assert info["frame"] == frame
        w,h = info["fb_width"],info["fb_height"]
        assert (w,h) == (256,224), (side,tag,w,h)
        raw = (folder / (tag + ".fb.bgrx")).read_bytes()
        assert len(raw) == w*h*4
        img = Image.frombytes("RGB",(w,h),raw,"raw","BGRX")
        rgb = img.tobytes()
        state = (folder / (tag + ".wram.bin")).read_bytes()
        assert len(state) == 131072
        if tag.startswith("qa01-frame-"):
            assert frame-origin == int(tag.rsplit("-",1)[1])
        elif tag == "result-onset":
            assert frame == result
        else:
            expected = 6 if tag == "result-stable" else int(tag.rsplit("-",1)[1])
            assert frame-result == expected
        images[side,tag] = img
        frames.append({"tag":tag,"host_frame":frame,"race_relative":frame-origin,
                       "result_relative":frame-result,"source_fb_frame":info.get("fb_frame"),
                       "rgb_sha256":sha(rgb),"raw_sha256":sha(raw),
                       "track":state[0xce],"menu":state[0x9f],
                       "black_pixels":sum(px==(0,0,0) for px in img.getdata())})
    assert len({f["rgb_sha256"] for f in frames}) > 1, "constant framebuffer"
    sides[side] = {"entry":origin,"result":result,"rows":frames,
                   "log_sha256":sha(log.encode())}
rows = []
for a,b in zip(sides["original"]["rows"],sides["native"]["rows"],strict=True):
    tag = a["tag"]
    i,j = images["original",tag],images["native",tag]
    diff = ImageChops.difference(i,j)
    changed = sum(px!=(0,0,0) for px in diff.getdata())
    rows.append({"tag":tag,"original_host":a["host_frame"],"native_host":b["host_frame"],
                 "changed_pixels":changed,"total_pixels":256*224,"bbox":diff.getbbox(),
                 "same_race_relative":a["race_relative"]==b["race_relative"]})
# Preserve unscaled, lossless paired visible frames, not guest memory.
for start in range(0,len(tags),8):
    group=tags[start:start+8]
    sheet=Image.new("RGB",(512,244*len(group)),(25,25,25))
    draw=ImageDraw.Draw(sheet)
    for n,tag in enumerate(group):
        y=n*244
        a,b=sides["original"]["rows"][start+n],sides["native"]["rows"][start+n]
        draw.text((2,y),f'Original {a["host_frame"]} {tag}',fill="white")
        draw.text((258,y),f'Native {b["host_frame"]} {tag}',fill="white")
        sheet.paste(images["original",tag],(0,y+20))
        sheet.paste(images["native",tag],(256,y+20))
    sheet.save(out / f"visible-{start:03d}.png")
receipt={"scope":"script-dump framebuffer; not physical presents or consumed-input proof",
         "producer_exit":rc,"producer_report_present":producer.is_file(),
         "sides":sides,"pairs":rows,"qualification_credit":0}
(out/"switcher-visible.json").write_text(json.dumps(receipt,indent=2)+"\n")
assert producer.is_file(), "producer report absent"
