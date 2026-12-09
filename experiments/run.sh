#!/usr/bin/env bash
set -euo pipefail
python3 tests/unit/test_qa01_lossless_frame_archive.py -v > "$UR_EXPERIMENT_OUTPUT_DIR/unit.log" 2>&1
grep -F 'Ran 3 tests' "$UR_EXPERIMENT_OUTPUT_DIR/unit.log"
python3 -m py_compile tools/qa01_lossless_frame_archive.py
