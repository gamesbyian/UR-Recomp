#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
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
# Independently repair rollback of the existing clock; no beam timing treatment.
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
test "$(git hash-object "$TMP/baldosa/snesrecomp/runner/src/apu_frame_clock.h")" = f00c233438db217c18779e0e0c2024d304aa4871
test "$(git hash-object "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c")" = f47a42b5df4293a9936b7b68726bfe0861a9dd7d
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baldosa/build/UniracersSNESRecomp-control"
python3 experiments/beam_resume_rollback_patch.py "$TMP/baldosa"
git -C "$TMP/baldosa" diff -- src/game_rtl.c > "$OUT/game.patch"
git -C "$TMP/baldosa/snesrecomp" diff -- runner/src/beam_frame_driver.c runner/src/beam_frame_driver.h > "$OUT/driver.patch"
# Compile the exact injected functions and original reset function in a
# standalone negative/positive regression, without a ROM or graphics.
python3 - "$TMP/baldosa/snesrecomp/runner/src/beam_frame_driver.c" "$TMP/exec_test.c" <<'PY'
from pathlib import Path
import sys
s=Path(sys.argv[1]).read_text()
tail=s[s.index('void snes_beam_frame_driver_reset(void) {'):]
Path(sys.argv[2]).write_text('#include <stdint.h>\n#include <stddef.h>\n#include <stdbool.h>\n#include <assert.h>\nstatic uint32_t s_resume_pc;\nstatic bool s_wai_halted;\n'+tail+'''
int main(void) {
  uint8_t b[5], bad[5]={1,0,0,0,1};
  s_resume_pc=0x82d4e9; s_wai_halted=true;
  assert(snes_beam_frame_driver_exec_bound()==5);
  assert(!snes_beam_frame_driver_exec_save(b,4));
  assert(snes_beam_frame_driver_exec_save(b,5)==5);
  s_resume_pc=0x808001; s_wai_halted=false;
  assert(!snes_beam_frame_driver_exec_load(b,4));
  assert(!snes_beam_frame_driver_exec_load(bad,5));
  assert(s_resume_pc==0x808001 && !s_wai_halted);
  assert(snes_beam_frame_driver_exec_load(b,5));
  assert(s_resume_pc==0x82d4e9 && s_wai_halted);
  snes_beam_frame_driver_reset();
  assert(!s_resume_pc && !s_wai_halted);
  assert(snes_beam_frame_driver_exec_save(b,5)==5);
  assert(snes_beam_frame_driver_exec_load(b,5));
  assert(!s_resume_pc && !s_wai_halted);
}
''')
PY
cc -std=c11 -Wall -Wextra -Werror -fsanitize=undefined "$TMP/exec_test.c" -o "$TMP/exec_test"
"$TMP/exec_test"
echo EXEC_STATE_UNIT_PASS >> "$OUT/unit.log"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
CONTROL="$TMP/baldosa/build/UniracersSNESRecomp-control"
printf '[Sound]\nEnableAudio = 0\n' > "$TMP/config.ini"
prev=0
for n in 20 21 22 23 24 25 40 60 120 600 660; do
  printf 'wait %d\ndump f%03d\n' "$((n-prev))" "$n"
  prev="$n"
done > "$TMP/boot.script"
printf 'quit\n' >> "$TMP/boot.script"
printf 'wait 600\ndump before\nreset\nwait 180\ndump after-reset\nquit\n' > "$TMP/reset.script"
run() {
  local name="$1" bin="$2" script="$3" ahead="$4"
  mkdir -p "$TMP/$name" "$OUT/$name"
  (cd "$TMP/$name"; env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD="$ahead" SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" timeout 180s xvfb-run -a "$bin" --no-launcher --config "$TMP/config.ini" --script "$script" "$ROM") > "$OUT/$name/host.log" 2>&1
  find "$OUT/$name" -type f ! -name '*.wram.bin' ! -name '*.sram.bin' ! -name '*.info.json' ! -name '*.regs.json' ! -name 'host.log' -delete
}
for side in control repair; do
  bin="$CONTROL"; if [ "$side" = repair ]; then bin="$NATIVE"; fi
  run ordinary-$side "$bin" "$TMP/boot.script" 0
  run ahead-$side "$bin" "$TMP/boot.script" 1
  run reset-$side "$bin" "$TMP/reset.script" 0
done
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys, hashlib, json
p=Path(sys.argv[1])
report={}
for a,b in [('ordinary-control','ordinary-repair'),('ordinary-control','ahead-control'),('ordinary-repair','ahead-repair'),('reset-control','reset-repair')]:
    rows=[]
    for f in sorted((p/a).glob('*.bin')):
        g=p/b/f.name
        assert g.exists(), g
        x,y=f.read_bytes(),g.read_bytes()
        assert len(x)==len(y)
        rows.append(dict(file=f.name,sha256=[hashlib.sha256(v).hexdigest() for v in (x,y)],differing=sum(m!=n for m,n in zip(x,y))))
    assert len(rows)==(4 if a.startswith('reset') else 22), (a,b,len(rows))
    report[a+':'+b]=rows
report['first_brk']={d.name:next((l for l in (d/'host.log').read_text().splitlines() if '[brk]' in l),None) for d in p.iterdir() if d.is_dir() and (d/'host.log').is_file()}
(p/'boot-reset-comparison.json').write_text(json.dumps(report,indent=2))
assert all(not r['differing'] for r in report['ordinary-control:ordinary-repair'])
for side in ('control','repair'):
    log=(p/('ahead-'+side)/'host.log').read_text()
    assert 'snapshot buffer is' in log and 'rollback load FAILED' not in log
# Negative control must reproduce the existing crash. Treatment is reported
# independently: no claim of success merely because evidence was collected.
assert report['first_brk']['ahead-control']
assert report['first_brk']['reset-control']
PY
sha256sum "$NATIVE" "$CONTROL" "$TMP/baldosa/snesrecomp/runner/src/beam_frame_driver.c" "$TMP/baldosa/src/game_rtl.c" > "$OUT/binaries-source.sha256"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
