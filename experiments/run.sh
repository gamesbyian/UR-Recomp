#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
ROUTE="$GITHUB_WORKSPACE/reference/imported/reverse-engineering/baldosa-uniracers-recomp/tests/routes/race_2p.txt"
# Repository and pinned upstream blobs are LF; historical capture recorded CRLF.
python3 - "$ROUTE" > "$OUT/route-identity.txt" <<'PY'
import hashlib, sys
from pathlib import Path
b = Path(sys.argv[1]).read_bytes()
lf = hashlib.sha256(b).hexdigest()
crlf = hashlib.sha256(b.replace(b"\n", b"\r\n")).hexdigest()
assert b"\r" not in b and lf == "220ff1d5ce032311fc85b2199880d342a7c60ea8aa7759e3afcb5d3894c3b735"
assert crlf == "ef74ec51fa585aa76652f4a14d2727f0074434b3925522ab2607e3bd29aa0194"
print("repository LF SHA256", lf)
print("historical CRLF SHA256", crlf)
PY
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
cmp "$ROUTE" "$TMP/baldosa/tests/routes/race_2p.txt"
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
make -C "$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro" -j2 GIT_VERSION=+1bcc369
python3 -m py_compile experiments/qa08-moving.py
python3 experiments/qa08-moving.py patch-ref "$TMP/baldosa/snesrecomp"
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_upload_pair_bus_order_patch.py --game "$TMP/baldosa" > "$OUT/upload-repair.txt"
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
# Qualify the pristine DSP blob before adding the RF095 observation hooks.
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
python3 tools/baldosa_dsp_streaming_patch.py --game "$TMP/baldosa"
python3 experiments/qa08-moving.py patch "$TMP/baldosa/snesrecomp"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cp "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c" "$TMP/pristine-ppu-legacy.c"
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
REF="$TMP/snesref/snesref"
cp "$NATIVE" "$TMP/native-before"
(
# Candidate: replay preceding vblank writes before initializing/consuming V=0 HDMA.
python3 - "$TMP/baldosa/snesrecomp/runner/src/beam_frame_driver.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
old="  ppu_rasterRenderBegin(g_ppu);\n  dma_initHdma(g_snes->dma);"
new="""  ppu_rasterRenderBegin(g_ppu);
  /* Replay the preceding vblank before the first consuming HDMA slot.
   * Leave line zero's own journal entries in the existing line loop. */
  ppu_rasterApplyLine(g_ppu, 261);
  uint8_t vblank_hdmaen;
  if (ppu_rasterTakeHdmaen(&vblank_hdmaen))
    dma_startDma(g_snes->dma, vblank_hdmaen, true);
  dma_initHdma(g_snes->dma);"""
assert s.count(old)==1
p.write_text(s.replace(old,new,1))
PY

cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/rebuild.log" 2>&1
sha256sum "$CORE" "$REF" "$TMP/native-before" "$NATIVE" > "$OUT/source-identities.txt"
for route in race_1p race_2p; do
  routefile="$GITHUB_WORKSPACE/reference/imported/reverse-engineering/baldosa-uniracers-recomp/tests/routes/$route.txt"
  cmp "$routefile" "$TMP/baldosa/tests/routes/$route.txt"
  sha256sum "$routefile" >> "$OUT/source-identities.txt"
  if [[ "$route" == race_1p ]]; then lo=1800; hi=1880; else lo=5150; hi=5230; fi
  root="$TMP/$route"
  mkdir -p "$root"/{ref,before,after}/{frames,state}
  grep -v '^turbo ' "$routefile" > "$root/route.script"
  (cd "$root/ref"; SNESREF_HEADLESS=1 SNESREF_FAST=1 SNESREF_WRAM_FILL=0 SNESREF_SCRIPT="$root/route.script" SNESREF_DUMP_DIR="$root/ref/state" SNESREF_FRAME_DUMP_DIR="$root/ref/frames" SNESREF_FRAME_DUMP_NATIVE=1 SNESREF_FRAME_DUMP_FROM="$lo" SNESREF_FRAME_DUMP_TO="$hi" SNESREF_FRAME_DUMP_STEP=1 SDL_AUDIODRIVER=dummy timeout 300 "$REF" "$CORE" "$ROM") > "$OUT/$route-ref.log" 2>&1
  for mode in before after; do
    exe="$NATIVE"
    if [[ "$mode" == before ]]; then exe="$TMP/native-before"; fi
    printf '[General]\nDisableFrameDelay = 1\n[Graphics]\nNewRenderer = 0\n[Sound]\nEnableAudio = 0\n' > "$root/$mode/config.ini"
    (cd "$root/$mode"; SDL_AUDIODRIVER=dummy SNESRECOMP_FRAMEDUMP_PIXELS=1 SNESRECOMP_FRAMEDUMP_VIDEO=1 SNESRECOMP_FRAMEDUMP_START="$lo" SNESRECOMP_FRAMEDUMP_END="$hi" SNESRECOMP_DUMP_DIR="$root/$mode/state" timeout 300 xvfb-run -a "$exe" --no-launcher --config "$root/$mode/config.ini" --script "$root/route.script" --framedump "$root/$mode/frames" "$ROM") > "$OUT/$route-$mode.log" 2>&1
  done
  python3 experiments/qa08-regression.py "$root" "$OUT" "$route" "$lo" "$hi"
done
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
