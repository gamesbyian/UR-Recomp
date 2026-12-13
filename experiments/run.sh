#!/usr/bin/env bash
set -Eeuo pipefail
trap 'printf "experiment failed at line %s: %s\n" "$LINENO" "$BASH_COMMAND" >&2' ERR
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
bash -n experiments/run.sh
python3 -m py_compile experiments/zoo_terminal_stack_pair.py experiments/zoo_terminal_capture.py
python3 experiments/zoo_terminal_capture.py selftest
python3 experiments/zoo_hvbjoy_operand.py selftest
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
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"


# Verify exact vendored original source closure before instrumentation.
python3 - <<'PY'
from pathlib import Path
import json
entry, = [x for x in json.loads(Path("third_party/manifest.json").read_text())["components"] if x["id"]=="snes9x-libretro"]
assert entry["mode"]=="vendored"
assert entry["revision"]=="1bcc369e89f08243e0a462882fb1f3e42e51de3a"
for name in ("cpuexec.cpp","cpumacro.h"):
    assert (Path(".tools/src/snes9x-libretro")/name).read_bytes()==(Path(entry["source_path"])/name).read_bytes()
PY
# Trace only actual returned record bytes, with source closure and explicit rebuild.
python3 experiments/zoo_terminal_stack_pair.py .tools/src/snes9x-libretro/getset.h third_party/src/snes9x-libretro/getset.h "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
python3 experiments/zoo_hvbjoy_operand.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" .tools/src/snes9x-libretro/ppu.cpp third_party/src/snes9x-libretro/ppu.cpp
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
status=0
python3 experiments/zoo_terminal_capture.py --work "$TMP/layers" --out "$OUT/layers" --rom "$ROM" --native "$NATIVE" --candidate "$NATIVE" --core "$CORE" --snesref "$REF" > "$OUT/capture.log" 2>&1 || status=$?
python3 - "$OUT" <<'PY'
import gzip, hashlib, json, sys
from pathlib import Path
root=Path(sys.argv[1]); manifest={}
for path in sorted(root.glob("layers/*/*/*.log")):
    raw=path.read_bytes(); count=raw.count(b"TERM_STACK f=")
    packed=path.with_suffix(".log.gz")
    packed.write_bytes(gzip.compress(raw,compresslevel=6,mtime=0))
    assert gzip.decompress(packed.read_bytes())==raw
    manifest[str(path.relative_to(root))]={"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"rows":count,"hvbjoy_rows":raw.count(b"HVBJOY_NATIVE f=")+raw.count(b"HVBJOY_ORIGINAL f="),"truncated":b"TERM_STACK_TRUNCATED" in raw}
    path.unlink()
(root/"trace-retention.json").write_text(json.dumps(manifest,indent=2))
if len(manifest)!=4 or any(not x["rows"] or not x["hvbjoy_rows"] or x["truncated"] for x in manifest.values()):
    raise ValueError("missing or incomplete original/native trace")
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
exit "$status"
