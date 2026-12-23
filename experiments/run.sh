#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
git clone --no-checkout https://github.com/baldosa/snesrecomp.git "$TMP/native"
git -C "$TMP/native" checkout --detach 075fbe4c8e0d97b0013be541795c39cb644a9709
test "$(git -C "$TMP/native" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
DIR="$TMP/native/runner/src/snes"
REF=third_party/src/snes9x-libretro/apu/bapu/smp/core/oppseudo_misc.cpp
sha256sum "$DIR/spc.c" "$DIR/spc.h" "$REF" > "$OUT/source.sha256"
python3 - "$DIR/spc.c" "$REF" "$TMP" <<'PY'
import pathlib, sys
source, ref, out = map(pathlib.Path, sys.argv[1:])
s=source.read_text()
start=s.index('    case 0x9e: { // div imp')
end=s.index('    case 0x9f:', start)
old=s[start:end]
assert 'TODO: proper division algorithm' in old and 'result > 0xff' in old
new="""    case 0x9e: { // div imp
      uint16_t dividend = spc->a | (spc->y << 8);
      unsigned divisor = spc->x;
      unsigned high = spc->y;
      spc->v = high >= divisor;
      spc->h = (high & 15) >= (divisor & 15);
      if (high < 2 * divisor) {
        spc->a = dividend / divisor;
        spc->y = dividend % divisor;
      } else {
        unsigned adjusted = dividend - 512 * divisor;
        spc->a = 255 - adjusted / (256 - divisor);
        spc->y = divisor + adjusted % (256 - divisor);
      }
      spc_setZN(spc, spc->a);
      break;
    }
"""
(out/'candidate.c').write_text(s[:start]+new+s[end:])
r=ref.read_text()
i=r.index('case 0x9e: {')
j=r.index('\n}',i)+2
block=r[i:j]
assert 'op_io(11)' in block and 'regs.B.y < (regs.x << 1)' in block
(out/'reference.inc').write_text(block+'\n')
PY
sha256sum "$TMP/candidate.c" "$TMP/reference.inc" >> "$OUT/source.sha256"
for variant in baseline candidate; do
  SRC="$DIR/spc.c"
  if [ "$variant" = candidate ]; then SRC="$TMP/candidate.c"; fi
  cc -std=c11 -O2 -Wall -Wextra -ffunction-sections -fdata-sections -I"$DIR" -I"$TMP" -c "$SRC" -o "$TMP/spc.o"
  cc -std=c11 -O2 -Wall -Wextra -ffunction-sections -fdata-sections -I"$DIR" -I"$TMP" experiments/spc_div_probe.c "$TMP/spc.o" -Wl,--gc-sections -o "$TMP/probe"
  "$TMP/probe" "$variant" | tee "$OUT/$variant.txt"
done
