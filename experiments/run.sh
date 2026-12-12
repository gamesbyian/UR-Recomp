#!/usr/bin/env bash
set -Eeuo pipefail
trap 'printf "experiment failed at line %s: %s\\n" "$LINENO" "$BASH_COMMAND" >&2' ERR
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 experiments/zoo_ppu_raw.py selftest > "$OUT/ppu-raw-unit.log"
python3 experiments/zoo_cgram_consumed.py selftest >> "$OUT/ppu-raw-unit.log"
python3 experiments/zoo_cgram_origin.py selftest >> "$OUT/ppu-raw-unit.log"
python3 experiments/zoo_aot_rti.py selftest >> "$OUT/ppu-raw-unit.log" 2>&1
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
# Offline bootstrap stages a vendored source closure without .git. Checking
# rev-parse here would resolve the enclosing UR-Recomp repository instead.
python3 - <<'PY'
import json
from pathlib import Path
manifest = json.loads(Path("third_party/manifest.json").read_text())
entry, = [x for x in manifest["components"] if x["id"] == "snes9x-libretro"]
assert entry["mode"] == "vendored"
assert entry["revision"] == "1bcc369e89f08243e0a462882fb1f3e42e51de3a"
assert entry["source_path"] == "third_party/src/snes9x-libretro"
assert entry["source_sha256"] == "ba85424ee81b08bc8ae392c089ace824da57d2bbd4000e7215edbed8dfddea6e"
staged = Path(".tools/src/snes9x-libretro")
assert not (staged / ".git").exists()
assert (staged / "cpuexec.cpp").read_bytes() == (Path(entry["source_path"]) / "cpuexec.cpp").read_bytes()
print("Original vendored manifest and staged dispatch source verified")
PY
# The origin instrumenter independently verifies the exact dispatch blob.

python3 experiments/zoo_cgram_origin.py original .tools/src/snes9x-libretro
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
python3 experiments/zoo_cgram_consumed.py patch "$TMP/baldosa/snesrecomp/runner/src/snes/ppu.c"
python3 experiments/zoo_cgram_origin.py native "$TMP/baldosa"
python3 experiments/zoo_aot_rti.py patch "$TMP/baldosa"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
# Single shipping-source witness, no treatment.
run_case() {
  local arm="$1" rc=0
  mkdir -p "$OUT/$arm"
  python3 tools/probe_original_event_complete.py --case zoom-zoo --native-backend pinned-baldosa --source-followthrough --zoo-next-bowl --qa01-frame-start 5150 --qa01-frame-end 5163 --qa01-frame-max-retained 14 --work-dir "$TMP/$arm" --json-out "$OUT/$arm/report.json" --rom "$ROM" --native "$NATIVE" --snesref "$REF" --core "$CORE" > "$OUT/$arm/paired.log" 2>&1 || rc=$?
  test "$rc" -eq 0 || test "$rc" -eq 1
  test -s "$OUT/$arm/report.json"
  printf '%s\n' "$rc" > "$OUT/$arm/producer-exit.txt"
  sha256sum "$CORE" "$NATIVE" "$REF" "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/$arm/binaries.sha256"
  local replay="$TMP/$arm/zoom-zoo/replay"
  cp "$replay"/{ref.input,pinned-baldosa.input,complete.script,reference.log,native.log} "$OUT/$arm/"
  for side in ref native; do
    mkdir -p "$OUT/$arm/$side"
    for raw in "$replay/$side"/{race-entered,result-onset,result-stable,original-follow-*,zoo-next-bowl-*}.wram.bin; do
      tag="$(basename "$raw" .wram.bin)"
      cp "$raw" "$replay/$side/$tag.regs.json" "$OUT/$arm/$side/"
      if test -f "$replay/$side/$tag.sram.bin"; then cp "$replay/$side/$tag.sram.bin" "$OUT/$arm/$side/"; fi
    done
  done
  cp -r "$replay/qa01-frame-evidence" "$OUT/$arm/bounded-raw"
  (cd "$replay" && find ref native -maxdepth 1 -name "qa01-frame-*.regs.json" -print0 | tar --null -T - -czf "$OUT/$arm/frame-registers.tar.gz")
}
export UR_ZOO_LATE_NMI=1
run_case witness
replay="$TMP/witness/zoom-zoo/replay"
# Preserve raw PPU state for the exact same source-owned replay tags.
for side in ref native; do
  for raw in "$OUT/witness/$side/"*.wram.bin; do
    tag="$(basename "$raw" .wram.bin)"
    for kind in vram cgram oam; do
      cp "$replay/$side/$tag.$kind.bin" "$OUT/witness/$side/"
    done
  done
done
# Retain all actual consecutive tail captures and native PPU write traces when produced.
for side in ref native; do
  for frame in $(seq 5150 5163); do
    tag=$(printf 'qa01-frame-%06d' "$frame")
    for kind in wram sram vram cgram oam; do
      cp "$replay/$side/$tag.$kind.bin" "$OUT/witness/$side/"
    done
    cp "$replay/$side/$tag.regs.json" "$OUT/witness/$side/"
    if test -f "$replay/$side/$tag.ppuw.tsv"; then
      cp "$replay/$side/$tag.ppuw.tsv" "$OUT/witness/$side/"
    fi
  done
done
python3 experiments/zoo_ppu_raw.py compare "$OUT/witness" > "$OUT/ppu-raw-review.json"
python3 experiments/zoo_cgram_consumed.py compare "$OUT/witness" > "$OUT/cgram-consumed-review.json"
python3 experiments/zoo_cgram_origin.py compare "$OUT/witness" > "$OUT/cgram-origin-review.json"
python3 experiments/zoo_cgram_origin.py fetched "$OUT/witness" > "$OUT/fetched-nmi-review.json"
grep -E "^UR_AOT_(PULL|END) " "$OUT/witness/native.log" > "$OUT/aot-rti-consumed.txt"
test -s "$OUT/aot-rti-consumed.txt"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
