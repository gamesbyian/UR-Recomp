#!/usr/bin/env bash
set -euo pipefail
# Genuine original USA moving-course oracle; preserve failure logs and receipts.
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
mkdir -p "$OUT"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
SEED="$GITHUB_WORKSPACE/reference/imported/reverse-engineering/dessyreqt/SRAM/All Silvers - No Hunter.srm"
python3 tools/verify_rom.py "$ROM" | tee "$OUT/rom-identity.txt"
test -s "$SEED"
# A missing library is an installation job, not grounds to stop development.
if ! pkg-config --exists sdl2; then
  sudo apt-get -o Acquire::Retries=3 update >"$OUT/apt-update.log" 2>&1
  sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends libsdl2-dev >>"$OUT/apt-update.log" 2>&1
fi
git submodule update --init --recursive snesrecomp >"$OUT/submodule.log" 2>&1
git -C snesrecomp rev-parse HEAD >"$OUT/snesref-source-head.txt"
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2 >"$OUT/original-core-build.log" 2>&1
ROOT="/tmp/wide07-original-snesref"
mkdir -p "$ROOT"
cmake -S snesrecomp/tools/snesref -B "$ROOT" -DCMAKE_BUILD_TYPE=Release >"$OUT/snesref-cmake.log" 2>&1
cmake --build "$ROOT" -j2 >>"$OUT/snesref-cmake.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
EXE="$ROOT/snesref"
test -f "$CORE" && test -x "$EXE"
sha256sum "$ROM" "$SEED" "$CORE" "$EXE" >"$OUT/source-and-executables.sha256"
python3 - "$WORK" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,'tools')
from probe_jumpover_fallthrough_native import MENU_SCRIPT
root=Path(sys.argv[1])
# Reuse the established Bounder menu navigation, selecting rows 0 and 3.
prefix=MENU_SCRIPT.split('until 009F == F6 1200\nwait 60\n')[0]+'until 009F == F6 1200\nwait 60\n'
for name,row in [('last-one',0),('plinkey',3)]:
    lines=[prefix.rstrip()]
    for _ in range(row):
        lines += ['press down 2','wait 12']
    lines += [f'until 009B == {row:02X} 120','wait 20','press a 2',
              'until 009F == 16 1200','wait 60','press a 2',
              'until 0313 == 01 1800','dump entry','wait 60','dump settled',
              'press left 60','dump left60','press left 60','dump left120',
              'press right 120','dump right120','press right 120','dump right240','quit']
    d=root/name
    d.mkdir()
    (d/'route.script').write_text('\n'.join(lines)+'\n')
PY
for case in last-one plinkey; do
  d="$WORK/$case"
  mkdir "$d/frames"
  cp "$d/route.script" "$OUT/$case.route.script"
  set +e
  (cd "$d"; SNESREF_HEADLESS=1 SNESREF_FAST=1 SNESREF_WRAM_FILL=0 SNESREF_SRAM_IN="$SEED" SNESREF_SCRIPT="$d/route.script" SNESREF_DUMP_DIR="$d/frames" SDL_AUDIODRIVER=dummy timeout --signal=TERM --kill-after=10s 360s "$EXE" "$CORE" "$ROM") >"$d/script.log" 2>&1
  status=$?
  set -e
  printf '%s\n' "$status" >"$OUT/$case.exit.txt"
  # Publish only command/dump diagnostics, not raw guest RAM, ROM, save, or raster.
  grep -E 'SCRIPT|[Dd]ump|[Ee]rror|[Tt]imeout' "$d/script.log" | tail -100 >"$OUT/$case.log" || true
done
PYTHONPATH=tools python3 experiments/rd02-edge-observe.py "$WORK" "$ROM" "$OUT"
