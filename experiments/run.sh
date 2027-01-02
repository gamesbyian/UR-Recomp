#!/usr/bin/env bash
set -euo pipefail
root="$UR_EXPERIMENT_OUTPUT_DIR"
mkdir -p "$root"
git rev-parse HEAD > "$root/source.txt"
git ls-files -s analysis/data/course-event-runtime-evidence.json analysis/generated/course-event-qa-census.json analysis/data/course-corpus.json tools/audit_original_course_event_coverage.py > "$root/input-blobs.txt"
test "$(git hash-object analysis/data/course-event-runtime-evidence.json)" = 00f5f041e45035b878a078399089bb29eb1fc6c2
test "$(git hash-object analysis/generated/course-event-qa-census.json)" = 4b7bfdbd4d1dc7e42d27959b6fb5a03d9fb78180
python3 tools/audit_original_course_event_coverage.py --check 2>&1 | tee "$root/check.txt"
python3 tools/audit_original_course_event_coverage.py 2>&1 | tee "$root/regenerate.txt"
git diff --exit-code -- analysis/generated/course-event-qa-census.json
python3 tools/audit_original_course_event_coverage.py --check
