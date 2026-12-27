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
python3 experiments/qa08-moving.py patch-brightness-ref "$GITHUB_WORKSPACE/.tools/src/snes9x-libretro"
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
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
# Qualify the pristine DSP blob before adding the RF095 observation hooks.
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
python3 tools/baldosa_dsp_streaming_patch.py --game "$TMP/baldosa"
python3 experiments/qa08-moving.py patch "$TMP/baldosa/snesrecomp"
python3 experiments/qa08-moving.py patch-brightness-native "$TMP/baldosa/snesrecomp"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cp "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c" "$TMP/pristine-ppu-legacy.c"
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
sha256sum "$CORE" "$NATIVE" "$REF" "$ROUTE" > "$OUT/source-identities.txt"
mkdir -p "$TMP/ref/frames" "$TMP/ref/state" "$TMP/native/frames" "$TMP/native/state"
grep -v '^turbo ' "$ROUTE" > "$TMP/ref/route.script"
printf '[General]\nDisableFrameDelay = 1\n[Graphics]\nNewRenderer = 0\n[Sound]\nEnableAudio = 0\n' > "$TMP/native/config.ini"
set +e
(cd "$TMP/ref"; SNESREF_HEADLESS=1 SNESREF_FAST=1 SNESREF_WRAM_FILL=0 SNESREF_SCRIPT="$TMP/ref/route.script" SNESREF_DUMP_DIR="$TMP/ref/state" SNESREF_FRAME_DUMP_DIR="$TMP/ref/frames" SNESREF_FRAME_DUMP_NATIVE=1 SNESREF_FRAME_DUMP_FROM=3680 SNESREF_FRAME_DUMP_TO=3775 SNESREF_FRAME_DUMP_STEP=1 SDL_AUDIODRIVER=dummy timeout 300 "$REF" "$CORE" "$ROM") > "$OUT/reference.log" 2>&1
R=$?
(cd "$TMP/native"; SDL_AUDIODRIVER=dummy SNESRECOMP_FRAMEDUMP_PIXELS=1 SNESRECOMP_FRAMEDUMP_VIDEO=1 SNESRECOMP_FRAMEDUMP_START=3679 SNESRECOMP_FRAMEDUMP_END=3776 SNESRECOMP_DUMP_DIR="$TMP/native/state" timeout 300 xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/native/config.ini" --script "$TMP/ref/route.script" --framedump "$TMP/native/frames" "$ROM") > "$OUT/native.log" 2>&1
N=$?
set -e
printf '%s %s\n' "$R" "$N" > "$OUT/exit-status.txt"
test "$R" = 0 && test "$N" = 0
python3 experiments/qa08-moving.py compare-moving "$TMP" "$OUT"
python3 experiments/qa08-moving.py brightness-summary "$OUT"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
