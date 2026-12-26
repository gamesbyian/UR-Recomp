#!/usr/bin/env bash
set -euo pipefail
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
curl -fsSL --retry 2 --max-time 45 https://raw.githubusercontent.com/baldosa/snesrecomp/075fbe4c8e0d97b0013be541795c39cb644a9709/runner/src/desktop/host_main.c -o "$work/host_main.c"
python tools/baldosa_nogap_script_candidate.py --host "$work/host_main.c" --selftest 2>&1 | tee "$UR_EXPERIMENT_OUTPUT_DIR/conditional-hold-selftest.txt"
