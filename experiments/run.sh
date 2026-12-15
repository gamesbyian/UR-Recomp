#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
cd "$GITHUB_WORKSPACE"
test ! -e baldosa
trap 'rm -rf -- "$TMP" "$GITHUB_WORKSPACE/baldosa"' EXIT
export RUNNER_TEMP="$TMP"
export GITHUB_STEP_SUMMARY="$TMP/stage-summary"
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxfixes-dev libxtst-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles2-mesa-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git baldosa
git -C baldosa checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C baldosa submodule update --init --recursive
test "$(git -C baldosa rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C baldosa/snesrecomp rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
HOST="$GITHUB_WORKSPACE/baldosa/snesrecomp/runner/src/desktop/host_main.c"
test "$(git -C baldosa/snesrecomp hash-object "$HOST")" = 7936a495cd25cf18bbf766f11468bb21c8b5af41
python3 tools/baldosa_nogap_script_candidate.py --host "$HOST" --selftest | tee "$OUT/transport-controls.txt"
python3 tools/baldosa_nogap_script_candidate.py --host "$HOST" --apply
git -C baldosa/snesrecomp diff --check
git -C baldosa/snesrecomp diff -- runner/src/desktop/host_main.c > "$OUT/host-candidate.diff"
# Same source staging commands as the exact Windows build-only producer.
set -euo pipefail
# RF-015: source-qualified DRAM-refresh beam correction.
python tools/baldosa_dram_refresh_beam_rate_patch.py --game baldosa
# RF-017: source-qualified in-order CPU I/O clocks.
# The existing Windows bridge must regenerate exact USA game source,
# not link RF-015-only code.
python tools/baldosa_io_access_clock_order_patch.py --game baldosa
(cd baldosa && bash tools/regen.sh --cfg-roots \
  --rom "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc")
python tools/baldosa_io_access_clock_order_patch.py \
  --game baldosa --verify-gen | tee "$RUNNER_TEMP/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' \
  "$RUNNER_TEMP/rf017-generated-source.txt"
echo "RF-015 + RF-017 generated game/CPU clock-order source verified; independent Windows event acceptance remains outstanding." >> "$GITHUB_STEP_SUMMARY"
python tools/baldosa_decode_symbol_cycle_patch.py baldosa/src/gen/bank01_part07_v2.c
python tools/baldosa_beam_execution_state_patch.py --game baldosa
python tools/baldosa_apu_rollback_clock_patch.py baldosa/snesrecomp/runner/src/common_rtl.c
python tools/baldosa_persistent_execution_patch.py --game baldosa
python tools/baldosa_joy_word_timing_patch.py baldosa/snesrecomp/runner/src/cpu_state.c
python tools/baldosa_hvbjoy_operand_patch.py baldosa/src/gen/bank80_part0f_v2.c
python tools/baldosa_legacy_rgb565_patch.py baldosa/snesrecomp/runner/src/snes/ppu_legacy.c
python tools/baldosa_dsp_signed_mix_patch.py --game baldosa --reference third_party/src/snes9x-libretro --apply
python tools/baldosa_guest_adapter_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_product_execution_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_product_pause_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_modern_user_data_spike.py --game baldosa
python tools/baldosa_modern_user_data_spike.py --game baldosa
python tools/baldosa_modern_profile_activation_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_modern_profile_activation_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_modern_options_spike.py --game baldosa
python tools/baldosa_modern_options_spike.py --game baldosa
python tools/baldosa_sdl_controller_lifecycle_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_sdl_controller_lifecycle_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
# After the Options seam: SDL3 exclusive/borderless and display events.
python tools/baldosa_sdl_display_lifecycle_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_sdl_display_lifecycle_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
# After the display seam: exit-time saves also on session end / console close.
python tools/baldosa_session_end_spike.py --game baldosa
python tools/baldosa_session_end_spike.py --game baldosa
# No second native core, ROM or alternate product frontend.
test -s baldosa/src/main.c
test -s baldosa/snesrecomp/runner/src/desktop/host_main.c

# Observe the existing completed-frame word, not a second input producer.
python3 - "$HOST" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
a="    frameCtr++;\n    g_present_frame = frameCtr;"
assert s.count(a)==1 and ".resolved_controller_word = resolved_guest_word," in s
s=s.replace(a,a+'\n    if (getenv("UR_NOGAP_GUEST_WITNESS") && frameCtr <= 32)\n      fprintf(stderr, "UR_NOGAP_GUEST frame=%u word=%08x\\n", frameCtr, (unsigned)resolved_guest_word);',1)
p.write_text(s)
PY
python3 tools/bootstrap_toolchain.py --offline --tool sdl3 --clone-only
test -f .tools/src/sdl3/SDL3-3.4.10/CMakeLists.txt
cmake -S baldosa -B "$TMP/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_ENABLE_TRACE=OFF -DSNESRECOMP_SDL_BACKEND=SDL3 -DSNESRECOMP_SDL3_FETCH=ON -DSNESRECOMP_SDL3_SOURCE_DIR="$GITHUB_WORKSPACE/.tools/src/sdl3/SDL3-3.4.10" -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
grep -Fx 'SNESRECOMP_ENABLE_TRACE:BOOL=OFF' "$TMP/build/CMakeCache.txt" > "$OUT/trace-disabled.txt"
EXE="$TMP/build/UniracersSNESRecomp"
test -x "$EXE"
sha256sum "$EXE" "$GITHUB_WORKSPACE/baldosa/snesrecomp/runner/src/desktop/host_main.c" > "$OUT/binaries-source.sha256"
python3 - "$EXE" "$ROM" "$TMP" "$OUT" <<'PY'
import json,os,re,subprocess,sys
from pathlib import Path
exe,rom,root,out=map(Path,sys.argv[1:])
cases={
 "legacy":("press b 2\npress a 1\nquit\n",[1,1,0,0x100,0],0),
 "exact":("holdword 001 2\nholdword 100 1\nholdword 000 2\nholdword 240 1\nquit\n",[1,1,0x100,0,0,0x240],0),
 "mixed":("press b 1\nholdword 100 2\npress x 1\nquit\n",[1,0,0x100,0x100,0x200,0],0),
 "invalid":("holdword 001 2\nholdword 000 0\nquit\n",[],3),
}
report={}
for name,(script,expected,rc) in cases.items():
    work=root/name;work.mkdir();user=work/"user";user.mkdir()
    config=work/"config.ini";config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    route=work/"input.script";route.write_text(script,encoding="ascii")
    env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="authentic",UR_NOGAP_GUEST_WITNESS="1",SDL_AUDIODRIVER="dummy")
    result=subprocess.run(["xvfb-run","-a",str(exe),"--no-launcher","--config",str(config),"--script",str(route),str(rom)],cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
    log=result.stdout.decode(errors="replace");(out/(name+".log")).write_text(log)
    rows=[(int(f),int(w,16)) for f,w in re.findall(r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$",log,re.M)]
    report[name]={"exit":result.returncode,"completed_guest_words":rows,"expected_low24":expected}
    (out/"transport-full-host.json").write_text(json.dumps(report,indent=2))
    assert result.returncode==rc,(name,result.returncode,rc)
    assert [f for f,w in rows]==list(range(1,len(expected)+1)),(name,rows)
    assert [w&0xffffff for f,w in rows]==expected,(name,rows,expected)
    if name=="invalid": assert "script: invalid or excessive holdword" in log
print("Actual completed authentic guest frames preserve exact no-gap transport, explicit idle and legacy gap; malformed prefix ran zero frames.")
PY
printf 'Linux full host only; no Windows PE, Modern career route, process-cut persistence, candidate nomination or course credit.\n' > "$OUT/scope.txt"
