#!/usr/bin/env bash
set -Eeuo pipefail
trap 'printf "experiment failed at line %s: %s\n" "$LINENO" "$BASH_COMMAND" >&2' ERR
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
bash -n experiments/run.sh
python3 -m py_compile experiments/zoo_same_payload.py experiments/zoo_sram_access.py experiments/zoo_sram_access_review.py
python3 experiments/zoo_same_payload.py selftest
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_rf095_event_pcm.py >> "$OUT/unit.log" 2>&1


(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2

cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
# Verify the uninstrumented production generator first. Then require that the
# independently regenerated trace arm differs ONLY by exact diagnostic lines.
cp -a "$TMP/baldosa/src/gen" "$TMP/gen-uninstrumented"
cp "$TMP/baldosa/recomp/funcs.h" "$TMP/funcs-uninstrumented.h"
python3 experiments/zoo_sram_access.py emitter "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
cmp "$TMP/funcs-uninstrumented.h" "$TMP/baldosa/recomp/funcs.h"
python3 - "$TMP/gen-uninstrumented" "$TMP/baldosa/src/gen" <<'PY' | tee "$OUT/sram-emitter-verification.txt"
import hashlib, re, sys
from pathlib import Path
marker = re.compile(rb"[ \t]*ur_zoo_sram_mark\(0x[0-9A-F]{6}u, 1u\);[ \t]*\n")
decl = re.compile(rb"[ \t]*extern void ur_zoo_sram_mark\(uint32_t, unsigned\);[ \t]*\n")
def verify(before, after):
    if b"ur_zoo_sram_mark" in before:
        raise ValueError("baseline already instrumented")
    kept, counts = [], [0, 0]
    for line in after.splitlines(keepends=True):
        if marker.fullmatch(line):
            counts[0] += 1
        elif decl.fullmatch(line):
            counts[1] += 1
        else:
            kept.append(line)
    if b"".join(kept) != before:
        raise ValueError("instrumentation changed non-marker source")
    if bool(counts[0]) != bool(counts[1]):
        raise ValueError("marker/declaration mismatch")
    return counts
base = b"cpu->cycles += 2;\n"
prefix = b"  extern void ur_zoo_sram_mark(uint32_t, unsigned);\n"
call = b"  ur_zoo_sram_mark(0x80ABCDu, 1u);\n"
assert verify(base, prefix + call + base) == [1, 1]
for bad in (prefix + call + base.replace(b"2", b"3"), prefix + call.replace(b"1u", b"2u") + base, call + base):
    try:
        verify(base, bad)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid generated delta accepted")
a, b = map(Path, sys.argv[1:])
paths = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
assert paths == sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
totals = [0, 0]
for path in paths:
    old, new = (a/path).read_bytes(), (b/path).read_bytes()
    n, d = verify(old, new)
    totals[0] += n
    totals[1] += d
    if n:
        print(path, n, d, hashlib.sha256(old).hexdigest(), hashlib.sha256(new).hexdigest())
assert totals[0] > 1000 and totals[1] > 0
print("Verified marker-only regeneration across", len(paths), "files;", totals, "and three negatives.")
PY
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
python3 experiments/zoo_sram_access.py bus "$TMP/baldosa"


# Verify exact vendored original source closure before instrumentation.
python3 - <<'PY'
from pathlib import Path
import json
entry, = [x for x in json.loads(Path("third_party/manifest.json").read_text())["components"] if x["id"]=="snes9x-libretro"]
assert entry["mode"]=="vendored"
assert entry["revision"]=="1bcc369e89f08243e0a462882fb1f3e42e51de3a"
for name in ("cpuexec.cpp","cpumacro.h","getset.h"):
    assert (Path(".tools/src/snes9x-libretro")/name).read_bytes()==(Path(entry["source_path"])/name).read_bytes()
PY
python3 experiments/zoo_sram_access.py original "$GITHUB_WORKSPACE/.tools/src/snes9x-libretro"
make -C .tools/src/snes9x-libretro/libretro clean
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
sha256sum "$NATIVE" "$CORE" > "$OUT/binaries.sha256"
REF="$TMP/snesref/snesref"
python3 experiments/zoo_same_payload.py --work "$TMP/control" --out "$OUT/control" --rom "$ROM" --native "$NATIVE" --core "$CORE" --snesref "$REF" > "$OUT/control.log" 2>&1
python3 experiments/zoo_same_payload.py --trace --work "$TMP/trace" --out "$OUT/trace" --rom "$ROM" --native "$NATIVE" --core "$CORE" --snesref "$REF" > "$OUT/trace.log" 2>&1
python3 experiments/zoo_sram_access_review.py "$OUT" > "$OUT/review.log" 2>&1
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
