#!/usr/bin/env python3
"""Audit retained QA11 stock screenshots against native OBJ and source projection.

Only existing ROM-free evidence is consumed; do not infer CGRAM readback or
concurrent ghost correctness from these two original frames.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import zipfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def projection(w):
    def u(offset):
        return int.from_bytes(w[offset:offset + 2], "little")
    def neg(a, b):
        return (a - b) & 0x8000
    x = (u(0x411) - u(0x419)) & 0xffff
    y = (u(0x415) - u(0x41d)) & 0xffff
    shifts = u(0x3ed)
    if shifts > 15 or w[0xddb]:
        return None
    scaled = (x << shifts) & 0xffff
    if (neg(y, 0xffd7) or not neg(y, 0xe1) or
            neg(scaled, u(0x421)) or not neg(scaled, u(0x423))):
        return None
    return ((x & u(0xd49) & 255) - (256 if scaled & 0x8000 else 0),
            y - (65536 if y & 0x8000 else 0))


def native(z, f):
    p = f"source-{f}"
    w = z.read(p + ".wram.bin")
    v = z.read(p + ".vram.bin")
    o = z.read(p + ".oam.bin")
    reg = json.loads(z.read(p + ".regs.json"))
    assert len(w) == 0x20000 and len(v) == 0x10000 and len(o) == 544
    assert reg["frame"] == f and reg["inidisp"] == 15 and reg["obsel"] == 131
    x, y, tile, attr = o[98*4:98*4+4]
    high = (o[512+98//4] >> (2*(98%4))) & 3
    assert high == 2 and tile == 0 and (attr & 15) == 6
    assert projection(w) == (x, y) and w[0x150c] == attr
    return v, x, y, attr


def colors(image, obj, flip=False):
    v, x, y, attr = obj
    if flip:
        attr ^= 64
    result = defaultdict(set)
    pixels = []
    for yy in range(64):
        for xx in range(64):
            sx = 63-xx if attr & 64 else xx
            sy = 63-yy if attr & 128 else yy
            # OBSEL=131: 0xc000 byte base, tile zero, 64x64 object.
            offset = 0xc000 + ((sy//8)*16 + sx//8)*32
            tile = v[offset:offset+32]
            bit = 7-sx%8
            row = sy%8
            index = sum(((tile[2*row + (16 if k >= 2 else 0) + k%2] >> bit) & 1) << k for k in range(4))
            if not index:
                continue
            assert x+xx < 256 and y+yy < 224
            start = ((y+yy)*256+x+xx)*3
            color = tuple(image[start:start+3])
            result[index].add(color)
            pixels.append((index, color))
    return result, pixels


def audit(path):
    assert sha(path.read_bytes()) == "c09ad7e85e5c30fe9669d47fab120a908b90be504bc5935cb8ea2bf66c192df3"
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        report = json.loads(z.read("report.json"))
        assert report["test_sha"] == "aafa8e5f86cddb1456654cce237dce0f102c4fef"
        assert report["passed"] is False and report["exact_requested_source_frames"] == 0
        frames = sorted(int(n.split("-")[1].split(".")[0]) for n in z.namelist() if n.endswith(".wram.bin"))
        assert frames == list(range(1626,1633)) + list(range(2226,2233))
        for f in frames:
            native(z, f)
        palette = None
        results = []
        for delta, f in ((600,1629),(1200,2229)):
            magic, dims, maxval, image = z.read(f"original-replay-{delta}.ppm").split(b"\n",3)
            assert (magic,dims,maxval,len(image)) == (b"P6",b"256 224",b"255",256*224*3)
            observed, pixels = colors(image, native(z,f))
            assert set(observed) == set(range(1,16)) and all(len(c)==1 for c in observed.values())
            p = {i:next(iter(c)) for i,c in observed.items()}
            if palette is None:
                palette = p
            assert p == palette
            for rgb in p.values():
                assert all(c == ((c >> 3) << 3 | (c >> 3) >> 2) for c in rgb)
            negatives = {}
            for name, obj, flip in (("previous",native(z,f-1),False),("next",native(z,f+1),False),("reverse_flip",native(z,f),True)):
                _, wrong = colors(image,obj,flip)
                negatives[name] = sum(palette[i] != c for i,c in wrong)
            assert all(n>0 for n in negatives.values())
            results.append({"frame":f,"opaque_pixels_exact":len(pixels),"palette_indices_exact":15,"negative_pixel_mismatches":negatives})
        palette_rgb15 = b"".join((r>>3 | (g>>3)<<5 | (b>>3)<<10).to_bytes(2,"little") for r,g,b in (palette[i] for i in range(1,16)))
        return {"native_source":report["source"],"experiment_sha":report["test_sha"],"projection_and_attribute_matches":len(frames),"unique_positions":len({native(z,f)[1:3] for f in frames}),"palette_rgb15_sha256":sha(palette_rgb15),"frames":results,"cgram_readback":False,"concurrent_ghost":False,"gate_credit":0}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    print(json.dumps(audit(p.parse_args().archive),indent=2))
