#!/usr/bin/env bash
set -Eeuo pipefail
trap 'printf "experiment failed at line %s: %s\n" "$LINENO" "$BASH_COMMAND" >&2' ERR
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
bash -n experiments/run.sh
python3 -m py_compile experiments/zoo_nmi_capture.py experiments/zoo_nmi_phase.py
python3 experiments/zoo_nmi_capture.py selftest
python3 experiments/zoo_nmi_phase.py selftest
for pattern in 'test_qa01_rf076*.py' 'test_qa01_rf077*.py' 'test_qa01_rf079*.py' 'test_qa01_rf080*.py'; do
  python3 -m unittest discover -s tests/unit -p "$pattern"
done > "$OUT/rf076-unit.log" 2>&1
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
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
cp -a "$TMP/baldosa/src/gen" "$TMP/without-markers"
python3 tools/qa01_rf035_sound_consumer_observer.py native --root "$TMP/baldosa"
python3 - "$TMP/baldosa" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,"tools")
import qa01_rf037_sound_transaction_window as rf037
p=Path(sys.argv[1])/"snesrecomp/runner/src/cpu_state.c"
p.write_text(rf037.native_cpu(p.read_text()))
PY
python3 tools/qa01_rf044_stack_bus_witness.py native --root "$TMP/baldosa"
python3 tools/qa01_rf047_native_nmi_phase_witness.py --root "$TMP/baldosa"
python3 tools/qa01_rf076_rf047_capacity_patch.py --root "$TMP/baldosa" --out "$OUT/rf076-capacity.json"
python3 tools/qa01_rf074_nmi_resume_origin_source.py --root "$TMP/baldosa"
python3 tools/qa01_rf047_executed_guest_pc_witness.py --root "$TMP/baldosa"
python3 experiments/zoo_nmi_phase.py stage-native "$TMP/baldosa"
python3 experiments/zoo_nmi_phase.py stage-host "$TMP/baldosa"
python3 tools/qa01_rf080_rf047_strict_source_sidecar.py --root "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/qa01_rf076_generated_exec_pc_gate.py --root "$TMP/baldosa" --out "$OUT/rf076-source-gate.json"
python3 experiments/zoo_nmi_phase.py generated "$TMP/without-markers" "$TMP/baldosa/src/gen"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify


# Verify exact vendored original source closure before instrumentation.
python3 - <<'PY'
from pathlib import Path
import json
entry, = [x for x in json.loads(Path("third_party/manifest.json").read_text())["components"] if x["id"]=="snes9x-libretro"]
assert entry["mode"]=="vendored"
assert entry["revision"]=="1bcc369e89f08243e0a462882fb1f3e42e51de3a"
for name in ("cpuexec.cpp","cpumacro.h","getset.h","cpuops.cpp"):
    assert (Path(".tools/src/snes9x-libretro")/name).read_bytes()==(Path(entry["source_path"])/name).read_bytes()
PY
CORE_SRC="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro"
python3 tools/qa01_rf044_stack_bus_witness.py original --root "$CORE_SRC"
python3 tools/qa01_rf045_source_stack_macro_witness.py --root "$CORE_SRC"
python3 tools/qa01_rf063_original_shared_sequence.py --root "$CORE_SRC"
python3 tools/qa01_rf064_original_post_call_pull.py --root "$CORE_SRC"
python3 tools/qa01_rf066_original_consumed_sequence.py --root "$CORE_SRC"
python3 tools/qa01_rf070_original_sa1_probe_isolation.py --root "$CORE_SRC"
python3 tools/qa01_rf076_original_opcode_fetch_source.py --root "$CORE_SRC"
python3 experiments/zoo_nmi_phase.py stage-original "$CORE_SRC"
sha256sum "$CORE_SRC"/{getset.h,cpuexec.cpp,cpuops.cpp} "$TMP/baldosa"/snesrecomp/runner/src/{cpu_state.c,beam_frame_driver.c,snes/interp_bridge.c,desktop/host_main.c} > "$OUT/instrumented-source.sha256"
make -C .tools/src/snes9x-libretro/libretro clean
make -C .tools/src/snes9x-libretro/libretro -j2
python3 tools/qa01_rf069_original_getset_binary_audit.py --binary "$CORE_SRC/libretro/snes9x_libretro.so" --out "$OUT/rf069-binary.json"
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
python3 experiments/zoo_nmi_capture.py --work "$TMP/layers" --out "$OUT/layers" --rom "$ROM" --native "$NATIVE" --candidate "$NATIVE" --core "$CORE" --snesref "$REF" > "$OUT/capture.log" 2>&1 || status=$?
test "$status" -eq 0
review=0
python3 experiments/zoo_nmi_phase.py inspect "$OUT/layers/zoom-zoo/candidate" "$OUT/nmi-phase.json" > "$OUT/nmi-review.log" 2>&1 || review=$?
python3 - "$OUT" <<'PY'
import gzip, hashlib, json, sys
from pathlib import Path
root=Path(sys.argv[1]); manifest={}
for path in sorted(root.glob("layers/*/*/*.log")):
    raw=path.read_bytes()
    packed=path.with_suffix(".log.gz")
    packed.write_bytes(gzip.compress(raw,compresslevel=6,mtime=0))
    assert gzip.decompress(packed.read_bytes())==raw
    manifest[str(path.relative_to(root))]={"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
    path.unlink()
(root/"trace-retention.json").write_text(json.dumps(manifest,indent=2))
assert len(manifest)==5, "missing control/trace raw log or native source-only sidecar"
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
exit "$review"
