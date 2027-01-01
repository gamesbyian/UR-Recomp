#!/usr/bin/env python3
"""Independent RGB comparison for same-guest-frame stock/concurrent captures.

The PPU's fourth byte is unused in the stock renderer (zero); the compositor
changes it. A four-byte memcmp cannot prove that a human-visible colour changed.
This audit intentionally consumes only PPM RGB, with separately reconstructed
historical source indices and live-camera coordinates. Never treat its
synthetic self-test as native evidence.
"""
import argparse
import hashlib
import json
from pathlib import Path


def ppm(path, *, width=256):
    magic, dims, maxval, rgb = path.read_bytes().split(b"\n", 3)
    if width not in (256, 342) or (magic, dims, maxval, len(rgb)) != (b"P6", f"{width} 224".encode(), b"255", width*224*3):
        raise ValueError(f"invalid stock PPM {path}")
    return rgb


def palette_from_hex(text):
    if len(text) != 60:
        raise ValueError("need exactly fifteen RGB15 colours")
    words = [int(text[i:i+4], 16) for i in range(0, 60, 4)]
    if any(c > 0x7fff for c in words):
        raise ValueError("invalid RGB15")
    expand = lambda v: (v << 3) | (v >> 2)
    return [(0,0,0)] + [(expand(c&31),expand((c>>5)&31),expand((c>>10)&31)) for c in words]


def wide_edge_candidate(w, wx, wy):
    """Diagnostic only: ordinary unscaled, unwrapped camera and X rejection."""
    if len(w) != 0x20000:
        raise ValueError("invalid WRAM witness")
    def u(a):
        return int.from_bytes(w[a:a+2], "little")
    def neg(a,b):
        return bool((a-b)&0x8000)
    if u(0x3ed) or w[0xddb] or u(0xd49)&255 != 255:
        return None
    x,y=(wx-u(0x419))&0xffff,(wy-u(0x41d))&0xffff
    if neg(y,0xffd7) or not neg(y,0xe1):
        return None
    if not (neg(x,u(0x421)) or not neg(x,u(0x423))):
        return None
    x=x-65536 if x&0x8000 else x
    y=y-65536 if y&0x8000 else y
    # 64-pixel source grid intersects [-43,299); actual opaque pixels
    # are checked separately against the complete RGB field.
    return (x,y) if -106<=x<=298 else None


def expected_composition(base, indices, palette, x, y, *, width=256):
    # x is stock-relative; wide diagnostic also admits counterfactual X.
    if width not in (256, 342) or len(base) != width*224*3 or len(indices) != 4096 or max(indices) > 15:
        raise ValueError("bad field or OBJ indices")
    if not -256 <= x <= (298 if width==342 else 255) or not -64 <= y <= 224:
        raise ValueError("bad projected position")
    x += (width - 256)//2
    result = bytearray(base)
    covered = set()
    for i, index in enumerate(indices):
        px, py = x+i%64, y+i//64
        if index == 0 or not (0 <= px < width and 0 <= py < 224):
            continue
        start = (py*width+px)*3
        covered.add(start)
        for k, source in enumerate(palette[index]):
            result[start+k] = (source*128+base[start+k]*127+127)//255
    return bytes(result), covered


def audit(base, actual, indices, palette, x, y, *, width=256):
    expected, covered = expected_composition(base, indices, palette, x, y, width=width)
    if len(actual) != len(base):
        raise ValueError("different field sizes")
    diff = lambda a,b: sum(a[i:i+3] != b[i:i+3] for i in range(0,len(a),3))
    changed = {i for i in range(0,len(base),3) if base[i:i+3] != actual[i:i+3]}
    wrong = diff(expected,actual)
    if not changed or not covered or wrong or changed-covered:
        raise ValueError(f"RGB witness failed: changed={len(changed)} covered={len(covered)} mismatched={wrong} outside={len(changed-covered)}")
    # A shifted coordinate is deliberately wrong; require a discriminating
    # frame rather than accepting a solid raster or invisible ghost.
    shifted,_ = expected_composition(base,indices,palette,x-1 if x==(298 if width==342 else 255) else x+1,y,width=width)
    wrong_position = diff(shifted,actual)
    if not wrong_position:
        raise ValueError("non-discriminating projected-position negative")
    return {"changed_rgb_pixels":len(changed),"covered_pixels":len(covered),
            "mismatched_pixels":wrong,"wrong_position_mismatches":wrong_position,
            "baseline_sha256":hashlib.sha256(base).hexdigest(),
            "composite_sha256":hashlib.sha256(actual).hexdigest(),
            "gate_credit":0}


def self_test():
    base=bytes([20,40,60])*(256*224)
    raster=bytearray(4096)
    raster[0]=1
    raster[64]=2
    raster[65]=3
    palette=[(0,0,0)]+[(255,0,0),(0,255,0),(0,0,255)]+[(0,0,0)]*12
    actual,_=expected_composition(base,raster,palette,10,20)
    assert audit(base,actual,raster,palette,10,20)["changed_rgb_pixels"]==3
    for wrong in (base,actual[:3]+b"\xff"+actual[4:]):
        try:
            audit(base,wrong,raster,palette,10,20)
        except ValueError:
            pass
        else:
            raise AssertionError("incorrect RGB accepted")
    # Clipping and transparent index are exact; no destination outside the
    # visible source field is addressed.
    clipped,_=expected_composition(base,raster,palette,-1,0)
    assert audit(base,clipped,raster,palette,-1,0)["changed_rgb_pixels"]==1
    wide=bytes([20,40,60])*(342*224)
    actual,covered=expected_composition(wide,raster,palette,-1,0,width=342)
    assert covered=={42*3,(342+42)*3,(342+43)*3}
    assert audit(wide,actual,raster,palette,-1,0,width=342)["changed_rgb_pixels"]==3
    w=bytearray(0x20000)
    def put(a,v): w[a:a+2]=(v&0xffff).to_bytes(2,"little")
    put(0x419,1000)
    put(0x41d,200)
    put(0x421,-64)
    put(0x423,256)
    put(0xd49,255)
    assert wide_edge_candidate(w,1260,220)==(260,20)
    assert wide_edge_candidate(w,930,220)==(-70,20)
    assert wide_edge_candidate(w,1255,220) is None
    assert wide_edge_candidate(w,1299,220) is None
    assert wide_edge_candidate(w,1260,158) is None
    put(0x3ed,1)
    assert wide_edge_candidate(w,1260,220) is None
    put(0x3ed,0)
    put(0xd49,127)
    assert wide_edge_candidate(w,1260,220) is None
    put(0xd49,255)
    w[0xddb]=1
    assert wide_edge_candidate(w,1260,220) is None
    edge,covered=expected_composition(wide,raster,palette,260,20,width=342)
    assert len(covered)==3 and all((i//3)%342>=299 for i in covered)
    assert audit(wide,edge,raster,palette,260,20,width=342)["changed_rgb_pixels"]==3
    wrong=bytearray(actual)
    wrong[0]=255  # unrelated margin pixel must not be masked
    try:
        audit(wide,bytes(wrong),raster,palette,-1,0,width=342)
    except ValueError:
        pass
    else:
        raise AssertionError("unrelated wide margin corruption accepted")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--stock",type=Path)
    p.add_argument("--ghost",type=Path)
    p.add_argument("--indices",type=Path)
    p.add_argument("--palette")
    p.add_argument("--x",type=int)
    p.add_argument("--y",type=int)
    a=p.parse_args()
    if a.self_test:
        self_test()
        print("PASS synthetic RGB/clipping/negative tests; no native or gate credit")
    else:
        if any(v is None for v in (a.stock,a.ghost,a.indices,a.palette,a.x,a.y)):
            p.error("need stock, ghost, source indices, palette, x and y")
        print(json.dumps(audit(ppm(a.stock),ppm(a.ghost),a.indices.read_bytes(),palette_from_hex(a.palette),a.x,a.y),indent=2))
