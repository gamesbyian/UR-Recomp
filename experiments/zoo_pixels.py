"""QA-only exact-tag original/native guest framebuffer comparison."""
import hashlib
import json
import sys
from pathlib import Path

TAGS = ("race-entered", "result-onset", "result-stable",
        *(f"original-follow-{n:02}" for n in (8,16,24,32,64,72)),
        *(f"zoo-next-bowl-{n}" for n in (259,263,264,265,266,267,268,269,272,276,280)))

def compare(a, b, ai, bi):
    dims = (ai["fb_width"], ai["fb_height"])
    if dims != (bi["fb_width"], bi["fb_height"]) or dims[0] != 256 or dims[1] not in (224,239,240):
        raise ValueError("incompatible framebuffer dimensions")
    if ai["frame"] != bi["frame"] or ai["fb_frame"] != ai["frame"]:
        raise ValueError("unpaired or stale reference frame")
    if ai["fb_dump_format"] != "BGRX8888" or bi["pixel_format"] != "BGRX8888":
        raise ValueError("incompatible pixel format")
    if int(ai["layer_mask"],16) & 31 != 31 or bi["layer_mask"] & 31 != 31 or ai["no_colormath"] or ai["no_clip"]:
        raise ValueError("debug layer/colour/clip override")
    if len(a) != len(b) or len(a) != dims[0]*dims[1]*4:
        raise ValueError("missing or truncated framebuffer")
    count = coarse = x_diff = 0
    first = None
    max_delta = 0
    for i in range(0,len(a),4):
        p,q = a[i:i+3],b[i:i+3]
        if p != q:
            count += 1
            if first is None:
                first = {"x":i//4%dims[0],"y":i//4//dims[0],"original_bgr":list(p),"native_bgr":list(q)}
            max_delta = max(max_delta,*(abs(x-y) for x,y in zip(p,q)))
        coarse += any(x>>3 != y>>3 for x,y in zip(p,q))
        x_diff += a[i+3] != b[i+3]
    return dict(frame=ai["frame"],width=dims[0],height=dims[1],different_rgb_pixels=count,
                different_high5_pixels=coarse, different_padding_bytes=x_diff,first=first,max_channel_delta=max_delta,
                original_sha256=hashlib.sha256(a).hexdigest(),native_sha256=hashlib.sha256(b).hexdigest())

def selftest():
    a=bytes(256*224*4)
    ai=dict(frame=1,fb_frame=1,fb_width=256,fb_height=224,fb_dump_format="BGRX8888",layer_mask="1F",no_colormath=False,no_clip=False)
    bi=dict(frame=1,fb_width=256,fb_height=224,pixel_format="BGRX8888",layer_mask=31)
    assert compare(a,a,ai,bi)["different_rgb_pixels"]==0
    b=bytes([0,0,0,255])+a[4:]
    assert compare(a,b,ai,bi)["different_rgb_pixels"]==0 and compare(a,b,ai,bi)["different_padding_bytes"]==1
    b=bytes([1,0,0,0])+a[4:]
    assert compare(a,b,ai,bi)["different_rgb_pixels"]==1 and compare(a,b,ai,bi)["different_high5_pixels"]==0
    b=bytes([8,0,0,0])+a[4:]
    assert compare(a,b,ai,bi)["different_high5_pixels"]==1
    for bad in [(a[:-1],a,ai,bi),(a,a,dict(ai,fb_frame=0),bi),(a,a,ai,dict(bi,frame=2)),(a,a,ai,dict(bi,fb_width=512)),(a,a,dict(ai,no_clip=True),bi),(a,a,ai,dict(bi,layer_mask=1))]:
        try:
            compare(*bad)
        except ValueError:
            continue
        raise AssertionError("negative fixture accepted")
    print("4 positive / 6 negative framebuffer fixtures passed")

def review(root):
    out={}
    for tag in TAGS:
        try:
            a,b=(root/side for side in ("ref","native"))
            ai,bi=(json.loads((p/(tag+".info.json")).read_text()) for p in (a,b))
            out[tag]=compare(*( (p/(tag+".fb.bgrx")).read_bytes() for p in (a,b)),ai,bi)
        except (OSError,KeyError,ValueError) as exc:
            out[tag]={"invalid":str(exc)}
    return {"anchors":out,"scope":"Guest raster buffer, no display/compositor or course credit. High-five-bit counts diagnostic only; no RGB tolerance accepted.","usa_course_credit":0,"release_gate_credit":0}

if __name__=="__main__":
    if sys.argv[1]=="selftest":
        selftest()
    else:
        print(json.dumps(review(Path(sys.argv[1])),indent=2))
