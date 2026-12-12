#!/usr/bin/env python3
"""Compare unmasked, source-bound PPU snapshots, not rendered-pixel parity."""
import hashlib
import json
from pathlib import Path
import sys

SIZES = {"vram": 65536, "cgram": 512, "oam": 544, "wram": 131072, "sram": 8192}

def compare_bytes(a, b, size):
    if len(a) != size or len(b) != size:
        raise ValueError("incorrect raw PPU size")
    offsets = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    return {"bytes": size, "original_sha256": hashlib.sha256(a).hexdigest(),
            "native_sha256": hashlib.sha256(b).hexdigest(), "different": len(offsets),
            "first_differences": [[i, a[i], b[i]] for i in offsets[:32]]}

def palette_words(a, b):
    if len(a) != 512 or len(b) != 512:
        raise ValueError("incorrect CGRAM size")
    return [[i // 2, int.from_bytes(a[i:i+2], "little"), int.from_bytes(b[i:i+2], "little")]
            for i in range(0, 512, 2) if a[i:i+2] != b[i:i+2]]

def compare(root):
    ref, native = root / "ref", root / "native"
    tags = lambda d: {p.name.removesuffix(".wram.bin") for p in d.glob("*.wram.bin")}
    names = tags(ref)
    if names != tags(native) or not {"race-entered","result-onset","result-stable"} <= names:
        raise ValueError("missing or unpaired source anchors")
    dense = {f"qa01-frame-{i:06d}" for i in range(5150, 5164)}
    if not dense <= names:
        raise ValueError("missing consecutive terminal captures")
    result = {}
    for tag in sorted(names):
        row = {}
        for k, size in SIZES.items():
            row[k] = compare_bytes((ref / f"{tag}.{k}.bin").read_bytes(),
                                   (native / f"{tag}.{k}.bin").read_bytes(), size)
        row["palette_words"] = palette_words((ref / f"{tag}.cgram.bin").read_bytes(),
                                              (native / f"{tag}.cgram.bin").read_bytes())
        row["ppu_write_trace_present"] = {side.name: (side / f"{tag}.ppuw.tsv").is_file()
                                          for side in (ref, native)}
        result[tag] = row
    first = next((tag for tag in sorted(dense) if result[tag]["cgram"]["different"]), None)
    return {"first_unequal_in_dense_window": first, "anchors": result, "scope": "raw PPU state only; rendered pixels and full-course equivalence unproven",
            "usa_course_credit": 0, "release_gate_credit": 0}

def selftest():
    for size in SIZES.values():
        a = bytes(size)
        b = a[:-1] + b"\x01"
        assert compare_bytes(a, a, size)["different"] == 0
        assert compare_bytes(a, b, size)["first_differences"] == [[size-1,0,1]]
        try:
            compare_bytes(a, b[:-1], size)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted truncated image")
    a = bytes(512)
    b = bytearray(a)
    b[510:512] = b"\x34\x12"
    assert palette_words(a, b) == [[255, 0, 0x1234]]
    assert palette_words(a, a) == []
    try:
        palette_words(a, b[:-1])
    except ValueError:
        pass
    else:
        raise AssertionError("accepted truncated CGRAM")
    print("Raw compare: 12 positive and six negative fixtures passed")

if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        selftest()
    elif len(sys.argv) == 3 and sys.argv[1] == "compare":
        print(json.dumps(compare(Path(sys.argv[2])), indent=2))
    else:
        raise ValueError("expected selftest or compare ROOT")
