#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
git clone --no-checkout https://github.com/baldosa/snesrecomp.git "$TMP/framework"
git -C "$TMP/framework" checkout --detach 075fbe4c8e0d97b0013be541795c39cb644a9709
test "$(git -C "$TMP/framework" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
HOST="$TMP/framework/runner/src/desktop/host_main.c"
test "$(git -C "$TMP/framework" hash-object "$HOST")" = 7936a495cd25cf18bbf766f11468bb21c8b5af41
python3 -m py_compile tools/baldosa_nogap_script_candidate.py
python3 tools/baldosa_nogap_script_candidate.py --host "$HOST" --selftest | tee "$OUT/transport-controls.txt"
python3 tools/baldosa_nogap_script_candidate.py --host "$HOST" --apply
git -C "$TMP/framework" diff --check
git -C "$TMP/framework" diff -- runner/src/desktop/host_main.c > "$OUT/host-candidate.diff"
sha256sum "$HOST" tools/baldosa_nogap_script_candidate.py > "$OUT/source-hashes.txt"
printf 'No full host build, guest execution, persistence or shipping acceptance claimed.\n' > "$OUT/scope.txt"
