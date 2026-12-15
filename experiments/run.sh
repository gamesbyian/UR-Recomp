#!/usr/bin/env bash
set -Eeuo pipefail
trap 'printf "experiment failed at line %s: %s\n" "$LINENO" "$BASH_COMMAND" >&2' ERR
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
bash -n experiments/run.sh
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


# Same production inputs on both arms; only the accepted-KON output envelope differs.
make -C .tools/src/snes9x-libretro/libretro clean
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify
DSP="$TMP/baldosa/snesrecomp/runner/src/snes/dsp.c"
cp "$DSP" "$TMP/raw-dsp.c"
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --qualify --apply
cp "$DSP" "$TMP/production-dsp.c"
python3 - "$DSP" "$TMP/raw-dsp.c" <<'PY_KON'
import sys
from pathlib import Path
from tools.baldosa_dsp_signed_mix_patch import patch, patch_endx, patch_kon_output
p=Path(sys.argv[1])
raw=Path(sys.argv[2]).read_bytes().replace(b"\r\n",b"\n").decode("utf-8")
baseline=patch_endx(patch(raw))
assert patch_kon_output(baseline).encode()==p.read_bytes()
p.write_bytes(baseline.encode())
PY_KON
cp "$DSP" "$TMP/baseline-dsp.c"
diff -u "$TMP/baseline-dsp.c" "$TMP/production-dsp.c" > "$OUT/kon-production.diff" || test "$?" -eq 1
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baseline"
cp "$TMP/production-dsp.c" "$DSP"
cmp "$TMP/production-dsp.c" "$DSP"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cmp "$TMP/production-dsp.c" "$DSP"
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
CANDIDATE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
sha256sum "$TMP/baseline" "$CANDIDATE" "$CORE" "$REF" > "$OUT/binaries.sha256"
for arm in baseline candidate; do
  if test "$arm" = baseline; then NATIVE="$TMP/baseline"; else NATIVE="$CANDIDATE"; fi
  for course in zoom-zoo dragster bowl; do
    dest="$OUT/$arm/$course"
    mkdir -p "$dest"
    extra=()
    if test "$course" = zoom-zoo; then extra=(--source-followthrough --zoo-next-bowl --qa01-frame-start 5039 --qa01-frame-end 5056 --qa01-frame-max-retained 18); fi
    rc=0
    python3 tools/probe_original_event_complete.py --case "$course" --native-backend pinned-baldosa "${extra[@]}" --work-dir "$TMP/$arm-$course" --json-out "$dest/report.json" --rom "$ROM" --native "$NATIVE" --snesref "$REF" --core "$CORE" > "$dest/paired.log" 2>&1 || rc=$?
    test "$rc" -eq 0 || test "$rc" -eq 1
    test -s "$dest/report.json"
    printf '%s\n' "$rc" > "$dest/producer-exit.txt"
    replay="$TMP/$arm-$course/$course/replay"
    for side in ref native; do
      mkdir -p "$dest/$side"
      for tag in race-entered result-onset result-stable; do
        for ext in wram.bin sram.bin regs.json; do
          raw="$replay/$side/$tag.$ext"
          test -f "$raw"
          cp "$raw" "$dest/$side/"
        done
      done
      if test "$course" = zoom-zoo; then
        for raw in "$replay/$side"/{original-follow-*,zoo-next-bowl-*}.{wram.bin,sram.bin,regs.json}; do
          test ! -f "$raw" || cp "$raw" "$dest/$side/"
        done
      fi
    done
    if test "$course" = zoom-zoo; then
      for raw in host-exit.sram.bin host-reloaded.sram.bin host-reloaded.wram.bin host-save-exit.txt; do
        cp "$replay/native/$raw" "$dest/native/"
      done
    fi
    for name in ref.input pinned-baldosa.input complete.script; do cp "$replay/$name" "$dest/"; done
  done
done
python3 - "$OUT" <<'PY'
import json,sys
from pathlib import Path
root=Path(sys.argv[1]); report={}
for course in ("zoom-zoo","dragster","bowl"):
    a=root/"baseline"/course; b=root/"candidate"/course
    ar=json.loads((a/"report.json").read_text()); br=json.loads((b/"report.json").read_text())
    assert ar["comparison"]["both_reached_terminal_menu"] and br["comparison"]["both_reached_terminal_menu"],course
    for k in ("rom_sha256","original_movie_sha256","source_sram_sha256","reference_core_sha256","original_movie_window_sha256","reference_entry","native_entry"):
        assert ar[k]==br[k],(course,k)
    assert ar["native_executable_sha256"]!=br["native_executable_sha256"],course
    for name in ("ref.input","pinned-baldosa.input","complete.script"):
        assert (a/name).read_bytes()==(b/name).read_bytes(),(course,name)
    for f in sorted((a/"ref").glob("*.bin")):
        orig=f.read_bytes()
        assert orig==(b/"ref"/f.name).read_bytes(),f
        old=(a/"native"/f.name).read_bytes()
        new=(b/"native"/f.name).read_bytes()
        assert len(orig)==len(old)==len(new)
        # Preserve all sampled differences; if KON output affects game state, this
        # must be independently investigated rather than silently accepted.
        before={i for i,(x,y) in enumerate(zip(orig,old)) if x!=y}
        after={i for i,(x,y) in enumerate(zip(orig,new)) if x!=y}
        report[course+"/"+f.name]={"before":len(before),"after":len(after),"native_ab_different_bytes":sum(x!=y for x,y in zip(old,new)),"new_offsets":sorted(after-before),"resolved_offsets":sorted(before-after)}
    for side in ("ref","native"):
        for f in sorted((a/side).glob("*.regs.json")):
            assert f.read_bytes()==(b/side/f.name).read_bytes(),f
    if course=="zoom-zoo":
        for name in ("host-exit.sram.bin","host-reloaded.sram.bin"):
            assert (a/"native"/name).read_bytes()==(b/"native"/name).read_bytes(),name
(root/"nonregression.json").write_text(json.dumps(report,indent=2))
assert report and all(not x["new_offsets"] and x["native_ab_different_bytes"]==0 for x in report.values()),"sampled native state changed"
print("Three actual terminal events; strict native A/B raw state and disk SRAM payloads passed; zero acceptance credit")
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
