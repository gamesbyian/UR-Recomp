#!/usr/bin/env bash
set -euo pipefail
root="$UR_EXPERIMENT_OUTPUT_DIR"
mkdir -p "$root"
git rev-parse HEAD > "$root/source.txt"
git ls-files -s analysis/data/course-event-runtime-evidence.json analysis/generated/course-event-qa-census.json analysis/data/course-corpus.json tools/audit_original_course_event_coverage.py > "$root/input-blobs.txt"
test "$(git hash-object analysis/data/course-event-runtime-evidence.json)" = 1adb8688ffb5baed225db644fcec9bbe5913fdd7
test "$(git hash-object analysis/generated/course-event-qa-census.json)" = 10a5b6b6be9234f5fa8c3d699da1c85dccabfad6
python3 tools/audit_original_course_event_coverage.py --check 2>&1 | tee "$root/check.txt"
python3 tools/audit_original_course_event_coverage.py 2>&1 | tee "$root/regenerate.txt"
git diff --exit-code -- analysis/generated/course-event-qa-census.json
python3 tools/audit_original_course_event_coverage.py --check
