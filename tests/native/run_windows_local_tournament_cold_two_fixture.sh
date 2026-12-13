#!/usr/bin/env bash
set -Eeuo pipefail
# Explicit negative diagnostics, never inverted-grep under Bash errexit.
source "$(dirname "${BASH_SOURCE[0]}")/assert_absent_grep.sh"

# Cold two-fixture regression for the player-facing Local Tournament route, run on
# the EXTRACTED portable package through its own launcher (run-uniracers.cmd)
# with an isolated per-user data root:
#   real SDL join -> F4 panel -> OS-minted event -> armed fixture -> genuine
#   stock 2P Dragster -> cold Switcher -> optional cold Dragster third leg
#   -> fresh Standings/History. QA03_THREE_LEGS=1 selects the 3X journey.
# No gate credit: hosted offscreen scripted input, not physical signoff.
# Usage (Git Bash on Windows): <extracted-package-dir> <work-dir>
if [ "$#" -ne 2 ]; then
  echo "usage: $0 <extracted-package-dir> <work-dir>" >&2
  exit 2
fi
PACKAGE="$1"
WORK="$2"
# This is an independent test with a disposable profile root. Refuse an
# existing work directory (including symlinks) rather than recursively
# deleting a caller's saves, fixtures or earlier acceptance evidence.
if [[ -z "$WORK" || -e "$WORK" || -L "$WORK" ]]; then
  echo "Windows tournament QA requires a new, non-existing work directory" >&2
  exit 2
fi
# Only an already-existing parent is admissible: canonicalize it before
# touching anything, including junction/symlink ancestors. A work tree under
# the extracted package would itself contaminate immutable package evidence.
if [[ ! -d "$PACKAGE" || ! -d "$(dirname "$WORK")" ]]; then
  echo "Windows tournament QA requires existing package and work parent directories" >&2
  exit 2
fi
package_root="$(cd -P -- "$PACKAGE" && pwd -P)"
work_parent="$(cd -P -- "$(dirname "$WORK")" && pwd -P)"
if [[ "$work_parent" == "$package_root" || "$work_parent" == "$package_root/"* ]]; then
  echo "Windows tournament QA work directory cannot be inside the package" >&2
  exit 2
fi
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
USER_DATA="$WORK/user data"
LOG="$WORK/first.log"
SECOND_LOG="$WORK/second.log"
REOPEN_LOG="$WORK/reopen.log"
THIRD_LOG="$WORK/third.log"
THREE="${QA03_THREE_LEGS:-0}"
FIRST_MODE=cold_first
SECOND_MODE=cold_second
if [[ "$THREE" == 1 ]]; then
  FIRST_MODE=cold_three_first
  SECOND_MODE=cold_three_second
elif [[ "$THREE" != 0 ]]; then
  echo "QA03_THREE_LEGS must be 0 or 1" >&2
  exit 2
fi
mkdir -p "$USER_DATA" "$WORK/multiplayer-runs"
test -f "$PACKAGE/run-uniracers.cmd"

cat >"$USER_DATA/profiles-v1.txt" <<'CATALOG_EOF'
UR-PROFILE-CATALOG/1
join.alpha|0|MIKE
join.bravo|1|ANDREW
CATALOG_EOF
if [[ "${QA03_J04:-0}" == 1 ]]; then
  printf 'join.charlie|2|MARTIN\n' >>"$USER_DATA/profiles-v1.txt"
fi
printf 'seen-v1\n' >"$USER_DATA/onboarding-v1.seen"
printf 'UR-HOST-STATE/6\nprofile=\npause_on_focus_loss=0\nvibration_enabled=1\n' >"$WORK/host-state.txt"

PACKAGE_WIN="$(cygpath -w "$PACKAGE")"
USER_DATA_WIN="$(cygpath -w "$USER_DATA")"
HOST_STATE_WIN="$(cygpath -w "$WORK/host-state.txt")"
RUNS_WIN="$(cygpath -w "$WORK/multiplayer-runs")"
INPUT_WIN="$(cygpath -w "$REPO/tests/input/two-player-joined-records-acceptance.input")"
SCRIPT_WIN="$(cygpath -w "$REPO/tests/input/two-player-records-acceptance.script")"

run_package() {
  local mode="$1" log="$2" limit="$3" input="$4"
  set +e
  env -u UR_MULTIPLAYER_MATCH_ACCEPTANCE -u UR_LOCAL_TOURNAMENT_NATIVE_ACCEPTANCE \
      SDL_VIDEODRIVER=offscreen \
      SDL_AUDIODRIVER=dummy \
      UR_RECOMP_USER_DATA_ROOT="$USER_DATA_WIN" \
      UR_HOST_STATE_PATH="$HOST_STATE_WIN" \
      UR_MULTIPLAYER_MATCH_CAPTURE_DIRECTORY="$RUNS_WIN" \
      UR_LOCAL_MULTIPLAYER_JOIN_ACCEPTANCE=capture \
      UR_LOCAL_TOURNAMENT_PANEL_ACCEPTANCE="$mode" \
      UR_PRODUCT_DIAGNOSTICS=1 \
      SNESRECOMP_INPUT_FILE="$input" \
      QA_PACKAGE_LAUNCHER="$PACKAGE_WIN\\run-uniracers.cmd" \
      QA_SCRIPT_PATH="$SCRIPT_WIN" \
    timeout "$limit" powershell.exe -NoProfile -NonInteractive -Command \
      '& $env:QA_PACKAGE_LAUNCHER --script $env:QA_SCRIPT_PATH; exit $LASTEXITCODE' \
      >"$log" 2>&1
  local rc=$?
  set -e
  echo "$rc"
}

python - "$REPO/tests/input/two-player-joined-records-acceptance.input" "$WORK/qa03-second.input" <<'PY'
from pathlib import Path
import sys
src,dst=map(Path,sys.argv[1:])
lines=[]
for line in src.read_text().splitlines():
    if not line or line.startswith('#'):
        continue
    frame,duration,p1,p2=line.split(':')
    frame=int(frame)
    if frame==1120:
        lines.extend(['1100:2:020:000','1160:2:020:000','1220:2:020:000'])
    if frame>=1120:
        frame+=180
    lines.append(f'{frame}:{duration}:{p1}:{p2}')
dst.write_text(chr(10).join(lines)+chr(10))
assert len(dst.read_text().splitlines())==len(lines)
PY

SECOND_WIN="$(cygpath -w "$WORK/qa03-second.input")"
# Preserve diagnostics even on a failed stage, but no saves/ROM/package.
retain_logs() {
  for phase in first second third reopen; do
    if [[ -f "$WORK/$phase.log" ]]; then
      cp "$WORK/$phase.log" "$(dirname "$WORK")/qa03-cold-$phase.log"
    fi
  done
}
trap retain_logs EXIT
# J04: all three scheduled pairs, one real result per cold process.
if [[ "${QA03_J04:-0}" == 1 ]]; then
  trap 'for phase in first second third reopen; do if [[ -f "$WORK/$phase.log" ]]; then cp "$WORK/$phase.log" "$(dirname "$WORK")/qa03-j04-$phase.log"; fi; done' EXIT
  # Modern profile confirmation does not choose the guest's stock rider.
  # The baseline input chooses rider 0/1; rotate guest selections too,
  # before their original confirmations. Keep course/race inputs intact.
  python - "$REPO/tests/input/two-player-joined-records-acceptance.input" "$WORK/qa03-second.input" "$WORK" <<'PY'
from pathlib import Path
import sys
base, switcher, root = map(Path, sys.argv[1:])
for phase, src in (('first', base), ('second', switcher)):
    rows = [line for line in src.read_text().splitlines() if line and not line.startswith('#')]
    assert '837:2:100:000' in rows and '905:2:000:080' in rows and '925:2:000:100' in rows
    if phase == 'first':
        rows.append('817:2:080:000')  # P1 stock rider 0 -> 1
    rows.append('915:2:000:080')      # P2 stock rider 1 -> 2
    rows.sort(key=lambda row: int(row.split(':')[0]))
    assert all(int(a.split(':')[0])+int(a.split(':')[1]) <= int(b.split(':')[0]) for a,b in zip(rows,rows[1:]))
    (root / ('j04-'+phase+'.input')).write_text('\n'.join(rows)+'\n')
PY
  for phase in first second third; do
    input="$INPUT_WIN"
    if [[ "$phase" != third ]]; then input="$(cygpath -w "$WORK/j04-$phase.input")"; fi
    RC="$(run_package "j04_$phase" "$WORK/$phase.log" 480 "$input")"
    test "$RC" -eq 0
    python - "$WORK" "$phase" <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
phase = sys.argv[2]
i = ('first','second','third').index(phase)
log = (root / (phase+'.log')).read_text(errors='replace')
p1,p2,course,notice = [
    ('bravo','charlie','01','LEADS: ANDREW 3 PTS 1/3'),
    ('alpha','charlie','04','LEAD SHARED 3 PTS 2/3'),
    ('alpha','bravo','01','CHAMPION: MIKE')][i]
assert f'ARMED fixture={i} course=course:{course}' in log
assert f'course=course:{course} p1=join.{p1} p2=join.{p2} outcome=1' in log
assert f'RESULT_NOTICE screen=F9 text={notice}' in log
assert log.count('UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED') == 1
assert log.count('UR_MULTIPLAYER_MATCH CAPTURED ') == 1
assert ('CHAMPION:' in log) == (i == 2)
if i == 0:
    assert 'CREATED entrants=3 fixtures=3 courses=2 legs=1' in log
else:
    assert 'QA03_J04_INCOMPLETE_HISTORY_EMPTY' in log
    expected = [(0,0),(1,3),(1,0)] if i == 1 else [(1,3),(1,3),(2,0)]
    for name, (played, points) in zip(('alpha','bravo','charlie'), expected):
        assert f'QA03_J04_RESTORED_STANDING profile=join.{name} played={played} points={points}' in log
for bad in ('UNEXPECTED_PAGE','FIXTURE_COMMIT_REJECTED','CAPTURE_CANCEL_REJECTED','SESSION_RESTORE_REJECTED','QA03_J04_ROSTER_FAILED','QA03_J04_STANDINGS_FAILED','QA03_J04_HISTORY_FAILED','QA03_J04_FIXTURE_FOCUS_FAILED'):
    assert bad not in log, bad
store = root / 'user data/local-tournaments'
receipts = sorted(store.rglob('fixture-*.urfixture'))
runs = list((root/'multiplayer-runs').glob('*.urrun'))
matches = list((root/'multiplayer-runs').glob('*.urrun.urmatch'))
assert [p.name for p in receipts] == [f'fixture-{j}.urfixture' for j in range(i+1)]
assert len({p.parent for p in receipts}) == 1
assert len(runs) == len(matches) == i+1
assert not list(store.rglob('pending.urlaunch'))
records = {}
for p in receipts+runs+matches:
    assert p.is_file() and not p.is_symlink() and 0 < p.stat().st_size <= 1024*1024
    data = p.read_bytes()
    records[str(p.relative_to(root))] = {'sha256':hashlib.sha256(data).hexdigest(),'base64':base64.b64encode(data).decode('ascii')}
if i:
    before = json.loads((root / (('first','second')[i-1]+'.json')).read_text())
    assert all(records[k]==v for k,v in before.items())
(root/(phase+'.json')).write_text(json.dumps(records))
PY
  done
  RC="$(run_package reopen "$REOPEN_LOG" 300 "$INPUT_WIN")"
  test "$RC" -eq 0
  grep -Fq 'UR_LOCAL_TOURNAMENT SESSION_RESTORED' "$REOPEN_LOG"
  grep -Fq 'UR_LOCAL_TOURNAMENT HISTORY completed=1 unavailable=0' "$REOPEN_LOG"
  grep -Fq 'UR_LOCAL_TOURNAMENT_PANEL_ACCEPTANCE DONE mode=reopen step=2 armed=0' "$REOPEN_LOG"
  python - "$WORK" "$PACKAGE" <<'PY'
import base64, hashlib, json, os, sys
from pathlib import Path
root, package = map(Path,sys.argv[1:])
phases=('first','second','third')
snapshots={p:json.loads((root/(p+'.json')).read_text()) for p in phases}
for path, record in snapshots['third'].items():
    assert (root/path).read_bytes()==base64.b64decode(record['base64'],validate=True)
report={'schema':'ur-qa03-j04-evidence/1','source_commit':os.environ.get('GITHUB_SHA','unbound'),'run_id':os.environ.get('GITHUB_RUN_ID','unbound'),
        'pe_sha256':hashlib.sha256((package/'UniracersSNESRecomp.exe').read_bytes()).hexdigest(),
        'snapshots':snapshots,'log_sha256':{p:hashlib.sha256((root/(p+'.log')).read_bytes()).hexdigest() for p in (*phases,'reopen')},
        'gate_credit':0}
(root.parent/'qa03-j04-evidence.json').write_text(json.dumps(report,indent=2))
PY
  echo 'QA03_WINDOWS_J04_THREE_ENTRANTS_PASS receipts=3 pairs=3 restored_standings=1 history=1 gate_credit=0'
  exit 0
fi
# Same-process J05: source-observed F9 -> 5A -> 91 via SELECT TRACK.
# First race retains the exact proven neutral input file; only after it
# finishes does the script drive normal stock menu and gameplay input.
if [[ "${QA03_SAME_SESSION:-0}" == 1 ]]; then
  LOG="$WORK/same-session.log"
  trap 'if [[ -f "$LOG" ]]; then cp "$LOG" "$(dirname "$WORK")/qa03-same-session.log"; fi' EXIT
  python - "$WORK/same-session.script" <<'PY'
from pathlib import Path
import sys
lines = ['turbo on', 'until 009F == F9 48000', 'wait 600',
         'press a 2', 'until 009F == 5A 1200', 'wait 60',
         'press down 2', 'wait 30', 'press down 2', 'wait 60',
         'press a 2', 'until 009F == 91 1200', 'wait 60']
for _ in range(3):
    lines += ['press down 2', 'wait 60']
lines += ['press a 2', 'until 009F == 16 1200', 'wait 60',
          'press a 2', 'until 0313 == 01 1800', 'wait 60',
          'press right 60', 'press right 60', 'press right 60']
for _ in range(50):
    lines += ['press right+b 24', 'press right 24']
lines += ['until 009F == F9 42000', 'wait 1200', 'quit']
Path(sys.argv[1]).write_text('\n'.join(lines) + '\n')
PY
  SCRIPT_WIN="$(cygpath -w "$WORK/same-session.script")"
  # Snapshot first immutable records during the live second attempt, not
  # retrospectively after both races. The process has a bounded deadman.
  run_package same_session "$LOG" 900 "$INPUT_WIN" > "$WORK/rc.txt" &
  game_job=$!
  for ((i=0; i<900; ++i)); do
    if [[ -f "$LOG" ]] && grep -q 'UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED' "$LOG"; then
      python - "$WORK" <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
receipts = list((root / 'user data/local-tournaments').rglob('fixture-*.urfixture'))
pairs = list((root / 'multiplayer-runs').glob('*.urrun.urmatch'))
assert len(receipts) == len(pairs) == 1
assert receipts[0].name == 'fixture-0.urfixture'
paths = receipts + pairs + [Path(str(pairs[0]).removesuffix('.urmatch'))]
records = {}
for p in paths:
    assert p.is_file() and not p.is_symlink()
    data = p.read_bytes()
    assert 0 < len(data) <= 1024*1024
    records[str(p.relative_to(root))] = {'sha256':hashlib.sha256(data).hexdigest(), 'base64':base64.b64encode(data).decode('ascii')}
(root / 'same-first.json').write_text(json.dumps(records))
PY
      break
    fi
    if ! kill -0 "$game_job" 2>/dev/null; then break; fi
    sleep 1
  done
  wait "$game_job"
  test "$(cat "$WORK/rc.txt")" -eq 0
  python - "$WORK" "$PACKAGE" <<'PY'
import base64, hashlib, json, os, sys
from pathlib import Path
root, package = map(Path, sys.argv[1:])
log = (root / 'same-session.log').read_bytes()
text = log.decode('utf-8', errors='replace')
first = json.loads((root / 'same-first.json').read_text())
receipts = sorted((root / 'user data/local-tournaments').rglob('fixture-*.urfixture'))
pairs = list((root / 'multiplayer-runs').glob('*.urrun.urmatch'))
paths = receipts + pairs + [Path(str(p).removesuffix('.urmatch')) for p in pairs]
records = {}
for p in paths:
    assert p.is_file() and not p.is_symlink()
    data = p.read_bytes()
    assert 0 < len(data) <= 1024*1024
    records[str(p.relative_to(root))] = {'sha256':hashlib.sha256(data).hexdigest(), 'base64':base64.b64encode(data).decode('ascii')}
report = {'source_commit':os.environ.get('GITHUB_SHA','unbound'),
          'run_id':os.environ.get('GITHUB_RUN_ID','unbound'),
          'pe_sha256':hashlib.sha256((package/'UniracersSNESRecomp.exe').read_bytes()).hexdigest(),
          'first':first,'final':records,'log_sha256':hashlib.sha256(log).hexdigest(),'gate_credit':0}
(root.parent / 'qa03-same-session-evidence.json').write_text(json.dumps(report,indent=2))
assert [p.name for p in receipts] == ['fixture-0.urfixture','fixture-1.urfixture']
assert receipts[0].parent == receipts[1].parent and len(pairs) == 2 and len(records) == 6
assert all(records[k] == v for k,v in first.items())
assert not list((root / 'user data/local-tournaments').rglob('pending.urlaunch'))
markers = ['ARMED fixture=0 course=course:01','CAPTURE_TAGGED',
           'UR_MULTIPLAYER_MATCH CAPTURED ', 'FIXTURE_COMMITTED',
           'RESULT_NOTICE screen=F9 text=LEADS: MIKE',
           'ARMED fixture=1 course=course:04', 'CAPTURE_TAGGED',
           'UR_MULTIPLAYER_MATCH CAPTURED ', 'FIXTURE_COMMITTED',
           'RESULT_NOTICE screen=F9 text=CHAMPION: MIKE',
           'QA03_SAME_SESSION_SECOND_RESULT']
pos = 0
for marker in markers:
    pos = text.index(marker,pos) + len(marker)
assert text.count('UR_MULTIPLAYER_MATCH CAPTURED ') == text.count('FIXTURE_COMMITTED') == 2
for course in ('01','04'):
    assert f'course=course:{course} p1=join.alpha p2=join.bravo outcome=1' in text
for bad in ('UNEXPECTED_PAGE','FIXTURE_COMMIT_REJECTED','CAPTURE_CANCEL_REJECTED','SESSION_RESTORE_REJECTED'):
    assert bad not in text, bad
PY
  echo 'QA03_WINDOWS_SAME_SESSION_TWO_GUEST_FIXTURES_PASS receipts=2 pairs=2 first_bytes_unchanged=1 gate_credit=0'
  exit 0
fi
# J05 independent ordinary-results End Event route. Reuse the existing
# native legs input driver; do not synthesize a second score or change guest
# input timing. Its explicit replacement must retire the armed attempt.
if [[ "${QA03_CANCEL:-0}" == 1 ]]; then
  LOG="$WORK/cancel.log"
  trap 'if [[ -f "$LOG" ]]; then cp "$LOG" "$(dirname "$WORK")/qa03-cancel.log"; fi' EXIT
  RC="$(run_package legs "$LOG" 480 "$INPUT_WIN")"
  test "$RC" -eq 0
  python - "$WORK" <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
log = (root / 'cancel.log').read_bytes()
text = log.decode('utf-8', errors='replace')
ordered = [
    'UR_LOCAL_TOURNAMENT CREATED entrants=2 fixtures=2 courses=2 legs=2',
    'UR_LOCAL_TOURNAMENT ARMED fixture=0 course=course:01',
    'UR_LOCAL_TOURNAMENT CAPTURE_TAGGED',
    'UR_MULTIPLAYER_MATCH CAPTURED ',
    'UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED',
    'UR_LOCAL_TOURNAMENT RESULT_NOTICE screen=F9 text=LEADS: MIKE',
    'UR_LOCAL_TOURNAMENT ARMED fixture=1 course=course:04',
    'UR_LOCAL_TOURNAMENT END_CONFIRMED',
    'UR_LOCAL_TOURNAMENT CREATED entrants=2 fixtures=1 courses=2 legs=1',
    'UR_LOCAL_TOURNAMENT_PANEL_ACCEPTANCE ENDED_AND_REPLACED pending=0 fixtures=1 legs=1',
]
pos = 0
for marker in ordered:
    pos = text.index(marker, pos) + len(marker)
assert text.count('UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED') == 1
assert text.count('UR_MULTIPLAYER_MATCH CAPTURED ') == 1
assert 'course=course:01 p1=join.alpha p2=join.bravo outcome=1' in text
for marker in ('CHAMPION:', 'UNEXPECTED_PAGE', 'FIXTURE_COMMIT_REJECTED',
               'SESSION_RESTORE_REJECTED', 'END_CANCEL_FAILED', 'CREATE_FAILED',
               'CAPTURE_CANCEL_REJECTED'):
    assert marker not in text, marker
store = root / 'user data/local-tournaments'
receipts = list(store.rglob('fixture-*.urfixture'))
sessions = list(store.rglob('session.urtournament'))
pairs = list((root / 'multiplayer-runs').glob('*.urrun.urmatch'))
runs = list((root / 'multiplayer-runs').glob('*.urrun'))
assert len(receipts) == len(pairs) == len(runs) == 1
assert receipts[0].name == 'fixture-0.urfixture'
assert pairs[0] == Path(str(runs[0]) + '.urmatch')
assert len(sessions) == 2
assert not list(store.rglob('pending.urlaunch'))
active = store / 'active.urtournament'
old_session = receipts[0].parent.parent / 'session.urtournament'
assert old_session in sessions
new_session = next(p for p in sessions if p != old_session)
assert active.read_bytes() == new_session.read_bytes() != old_session.read_bytes()
def collect(p):
    assert p.is_file() and not p.is_symlink()
    assert 0 < p.stat().st_size <= 1024*1024
    data = p.read_bytes()
    return {'sha256': hashlib.sha256(data).hexdigest(),
            'base64': base64.b64encode(data).decode('ascii')}
report = {'records': {str(p.relative_to(root)): collect(p)
                      for p in receipts + pairs + runs + sessions + [active]},
          'log_sha256': hashlib.sha256(log).hexdigest(),
          'scored': 1, 'pending_after_replacement': 0, 'gate_credit': 0}
(root / 'cancel-evidence.json').write_text(json.dumps(report))
PY
  echo 'QA03_WINDOWS_RESULTS_CANCEL_PASS receipts=1 pairs=1 pending=0 replacement=1 gate_credit=0'
  exit 0
fi
RC="$(run_package "$FIRST_MODE" "$LOG" 480 "$INPUT_WIN")"
test "$RC" -eq 0
grep -Fq 'QA03_COLD_FIRST_RESULT' "$LOG"
grep -Fq 'UR_LOCAL_TOURNAMENT ARMED fixture=0 course=course:01' "$LOG"
grep -q 'UR_MULTIPLAYER_MATCH CAPTURED .*course=course:01 p1=join.alpha p2=join.bravo outcome=1' "$LOG"
test "$(grep -c 'UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED' "$LOG")" -eq 1
python - "$WORK" first <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
receipts = list((root / 'user data/local-tournaments').rglob('fixture-*.urfixture'))
pairs = list((root / 'multiplayer-runs').glob('*.urrun.urmatch'))
assert len(receipts) == len(pairs) == 1
assert receipts[0].name == 'fixture-0.urfixture'
paths = receipts + pairs + [Path(str(pairs[0]).removesuffix('.urmatch'))]
def collect(p):
    assert p.is_file() and not p.is_symlink()
    assert 0 < p.stat().st_size <= 1024*1024
    data = p.read_bytes()
    return {'sha256':hashlib.sha256(data).hexdigest(), 'base64':base64.b64encode(data).decode('ascii')}
(root / 'first.json').write_text(json.dumps({str(p.relative_to(root)):collect(p) for p in paths}))
PY
RC="$(run_package "$SECOND_MODE" "$SECOND_LOG" 480 "$SECOND_WIN")"
test "$RC" -eq 0
grep -Fq 'QA03_COLD_RESTORED_FIRST_RECEIPT' "$SECOND_LOG"
grep -Fq 'UR_LOCAL_TOURNAMENT ARMED fixture=1 course=course:04' "$SECOND_LOG"
grep -Fq 'UR_LOCAL_TOURNAMENT CAPTURE_TAGGED' "$SECOND_LOG"
grep -q 'UR_MULTIPLAYER_MATCH CAPTURED .*course=course:04 p1=join.alpha p2=join.bravo outcome=1' "$SECOND_LOG"
grep -Fq 'QA03_COLD_SECOND_RESULT' "$SECOND_LOG"
if [[ "$THREE" == 1 ]]; then
  grep -Fq 'LEADS: MIKE' "$SECOND_LOG"
  assert_absent_grep -q 'CHAMPION:' "$SECOND_LOG" || exit 1
else
  grep -Fq 'CHAMPION: MIKE' "$SECOND_LOG"
fi
test "$(grep -c 'UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED' "$SECOND_LOG")" -eq 1
python - "$WORK" second <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
before = json.loads((root / 'first.json').read_text())
receipts = sorted((root / 'user data/local-tournaments').rglob('fixture-*.urfixture'))
pairs = list((root / 'multiplayer-runs').glob('*.urrun.urmatch'))
assert [p.name for p in receipts] == ['fixture-0.urfixture', 'fixture-1.urfixture']
assert receipts[0].parent == receipts[1].parent and len(pairs) == 2
assert receipts[0].read_bytes() != receipts[1].read_bytes()
paths = receipts + pairs + [Path(str(p).removesuffix('.urmatch')) for p in pairs]
def collect(p):
    assert p.is_file() and not p.is_symlink()
    assert 0 < p.stat().st_size <= 1024*1024
    data = p.read_bytes()
    return {'sha256':hashlib.sha256(data).hexdigest(), 'base64':base64.b64encode(data).decode('ascii')}
after = {str(p.relative_to(root)):collect(p) for p in paths}
assert len(after) == 6 and all(after[k] == v for k,v in before.items())
(root / 'second.json').write_text(json.dumps(after))
PY

if [[ "$THREE" == 1 ]]; then
  RC="$(run_package cold_three_third "$THIRD_LOG" 480 "$INPUT_WIN")"
  test "$RC" -eq 0
  grep -Fq 'QA03_COLD_RESTORED_TWO_RECEIPTS' "$THIRD_LOG"
  grep -Fq 'UR_LOCAL_TOURNAMENT ARMED fixture=2 course=course:01' "$THIRD_LOG"
  grep -Fq 'UR_LOCAL_TOURNAMENT CAPTURE_TAGGED' "$THIRD_LOG"
  grep -q 'UR_MULTIPLAYER_MATCH CAPTURED .*course=course:01 p1=join.alpha p2=join.bravo outcome=1' "$THIRD_LOG"
  grep -Fq 'QA03_COLD_THIRD_RESULT' "$THIRD_LOG"
  grep -Fq 'CHAMPION: MIKE' "$THIRD_LOG"
  test "$(grep -c 'UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED' "$THIRD_LOG")" -eq 1
  python - "$WORK" <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
before = json.loads((root / 'second.json').read_text())
receipts = sorted((root / 'user data/local-tournaments').rglob('fixture-*.urfixture'))
pairs = list((root / 'multiplayer-runs').glob('*.urrun.urmatch'))
assert [p.name for p in receipts] == ['fixture-0.urfixture', 'fixture-1.urfixture', 'fixture-2.urfixture']
assert len({p.parent for p in receipts}) == 1 and len(pairs) == 3
assert len({p.read_bytes() for p in receipts}) == 3
paths = receipts + pairs + [Path(str(p).removesuffix('.urmatch')) for p in pairs]
def collect(p):
    assert p.is_file() and not p.is_symlink()
    assert 0 < p.stat().st_size <= 1024*1024
    data = p.read_bytes()
    return {'sha256':hashlib.sha256(data).hexdigest(), 'base64':base64.b64encode(data).decode('ascii')}
after = {str(p.relative_to(root)):collect(p) for p in paths}
assert len(after) == 9 and all(after[k] == v for k,v in before.items())
(root / 'third.json').write_text(json.dumps(after))
PY
fi
RC="$(run_package reopen "$REOPEN_LOG" 300 "$INPUT_WIN")"
test "$RC" -eq 0
grep -Fq 'UR_LOCAL_TOURNAMENT SESSION_RESTORED' "$REOPEN_LOG"
grep -Fq 'UR_LOCAL_TOURNAMENT HISTORY completed=1 unavailable=0' "$REOPEN_LOG"
grep -Fq 'UR_LOCAL_TOURNAMENT PANEL_OPENED page=overview' "$REOPEN_LOG"
grep -Fq 'UR_LOCAL_TOURNAMENT_PANEL_ACCEPTANCE DONE mode=reopen step=2 armed=0' "$REOPEN_LOG"
logs=("$LOG" "$SECOND_LOG" "$REOPEN_LOG")
if [[ "$THREE" == 1 ]]; then logs+=("$THIRD_LOG"); fi
for log in "${logs[@]}"; do
  assert_absent_grep -q 'UR_LOCAL_TOURNAMENT_PANEL_ACCEPTANCE UNEXPECTED_PAGE' "$log" || exit 1
  assert_absent_grep -q 'UR_LOCAL_TOURNAMENT FIXTURE_COMMIT_REJECTED' "$log" || exit 1
  assert_absent_grep -q 'UR_LOCAL_TOURNAMENT SESSION_RESTORE_REJECTED' "$log" || exit 1
done
python - "$WORK" "$PACKAGE" "$THREE" <<'PY'
import base64, hashlib, json, os, sys
from pathlib import Path
root, package = map(Path, sys.argv[1:3])
three = sys.argv[3] == '1'
before = json.loads((root / 'first.json').read_text())
second = json.loads((root / 'second.json').read_text())
after = json.loads((root / 'third.json').read_text()) if three else second
paths = list((root / 'user data/local-tournaments').rglob('fixture-*.urfixture'))
paths += list((root / 'multiplayer-runs').glob('*.urrun'))
paths += list((root / 'multiplayer-runs').glob('*.urrun.urmatch'))
assert {str(p.relative_to(root)) for p in paths} == set(after)
for p in paths:
    assert p.is_file() and not p.is_symlink()
    assert 0 < p.stat().st_size <= 1024*1024
    assert p.read_bytes() == base64.b64decode(after[str(p.relative_to(root))]['base64'], validate=True)
exe = package / 'UniracersSNESRecomp.exe'
assert exe.is_file()
receipt = {'schema':'ur-qa03-cold-fixture-evidence/1',
           'source_commit':os.environ.get('GITHUB_SHA','unbound'),
           'run_id':os.environ.get('GITHUB_RUN_ID','unbound'),
           'pe_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
           'first':before,'second':second,'fresh_history':True,
           'log_sha256':{phase:hashlib.sha256((root/(phase+'.log')).read_bytes()).hexdigest() for phase in (('first','second','third','reopen') if three else ('first','second','reopen'))},
           'gate_credit':0}
if three:
    receipt['third'] = after
(root.parent / 'qa03-cold-fixture-evidence.json').write_text(json.dumps(receipt,indent=2))
PY
if [[ "$THREE" == 1 ]]; then
  echo 'QA03_WINDOWS_COLD_THREE_GUEST_FIXTURES_PASS receipts=3 pairs=3 earlier_bytes_unchanged=1 history=1 gate_credit=0'
  # Same compiled package, independent disposable profile root.
  QA03_CANCEL=1 QA03_THREE_LEGS=0 bash "$0" "$PACKAGE" "$WORK-cancel"
  python - "$WORK" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
path = root.parent / 'qa03-cold-fixture-evidence.json'
evidence = json.loads(path.read_text())
evidence['results_cancel'] = json.loads(
    (Path(str(root) + '-cancel') / 'cancel-evidence.json').read_text())
path.write_text(json.dumps(evidence, indent=2))
PY
else
  echo 'QA03_WINDOWS_COLD_TWO_GUEST_FIXTURES_PASS receipts=2 pairs=2 first_bytes_unchanged=1 history=1 gate_credit=0'
fi
