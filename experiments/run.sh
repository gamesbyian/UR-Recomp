#!/usr/bin/env bash
set -euo pipefail
# Exact source-bound regression is kept in tests/native for reuse.
exec bash tests/native/run_dragster_paired_progression.sh
