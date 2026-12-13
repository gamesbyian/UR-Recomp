#!/usr/bin/env bash
set -Eeuo pipefail
OUT="${UR_EXPERIMENT_OUTPUT_DIR:?}"
mkdir -p "$OUT" "$HOME/build"
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends xvfb pkg-config libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxfixes-dev libxkbcommon-dev libwayland-dev libasound2-dev libpulse-dev libxss-dev libxtst-dev
python3 tools/verify_rom.py reference/roms/retail/Uniracers_USA.sfc
python3 tools/bootstrap_toolchain.py --offline --tool snesrecomp --clone-only
python3 tools/bootstrap_toolchain.py --offline --tool sdl3 --clone-only
FRAMEWORK="$GITHUB_WORKSPACE/.tools/src/snesrecomp"
TMP="$HOME/build"
SNESRECOMP_ROOT="$FRAMEWORK" sh "$FRAMEWORK/tools/new_project/setup_project.sh" --rom "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc" --dir "$TMP" --name Uniracers --players 2 --yes --no-ci --no-fetch-boxart --no-recomp-ui --no-netplay --no-github --no-submodules --no-generate --no-build
ROOT="$TMP/UniracersSNESRecomp"
python3 tools/prepare_native_widescreen_product.py --framework "$FRAMEWORK" --project "$ROOT" --rom "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc" --json-out "$OUT/prepare.json"
python3 tools/patch_modern_product_host.py "$ROOT/src/main.c" --game-rtl "$ROOT/src/game_rtl.c" --cmake "$ROOT/CMakeLists.txt"
# Cold continuation: bypass the unresolved stock post-results route.
python3 - <<'PY'
from pathlib import Path
p=Path("native/product/uniracers_modern_host.cpp")
s=p.read_text()
anchor="    const int step = g_local_tournament_panel_acceptance_step;\n"
assert s.count(anchor)==1
s=s.replace(anchor,anchor+'''    const char* cold = std::getenv("UR_QA03_COLD_PHASE");
    if (continue_legs && cold && std::strcmp(cold, "second") == 0) {
        if (step >= 2) {
            // Observe actual stock menu cursor changes; never write guest state.
            static int last_menu = -1, last_row = -1, last_option = -1;
            if (g_ram && g_ram[0x0313] != 1) {
                const int menu = g_ram[0x009F], row = g_ram[0x000E], option = g_ram[0x009B];
                if (menu != last_menu || row != last_row || option != last_option) {
                    std::fprintf(stderr, "QA03_COLD_STOCK_MENU menu=%02X row=%02X option=%02X\\n", menu, row, option);
                    last_menu = menu; last_row = row; last_option = option;
                }
            }
            if (g_local_tournament_session && local_tournament_session_complete() &&
                g_local_tournament_session->results.results.size() == 2 &&
                g_local_tournament_session->results.results[0] &&
                g_local_tournament_session->results.results[1] &&
                !g_local_tournament_session->launch.pending) {
                product_diagnostic("QA03_COLD_SECOND_RESULT");
                (void)request_desktop_quit();
                g_local_tournament_panel_acceptance_step = last_step;
            }
            return;
        }
        if (!local_tournament_panel_context_valid() ||
            local_tournament_results_surface()) {
            g_local_tournament_panel_acceptance_frames = 0;
            return;
        }
        if (++g_local_tournament_panel_acceptance_frames < 60u) return;
        g_local_tournament_panel_acceptance_frames = 0;
        if (step == 0) {
            (void)ur_uniracers_modern_system_key_down(SDLK_F4, 0, 0);
        } else {
            using Page = ur::product::LocalTournamentPanelPage;
            if (!g_local_tournament_panel_visible ||
                g_local_tournament_panel.page != Page::Fixtures ||
                g_local_tournament_panel.fixture_cursor != 1 ||
                !g_local_tournament_session ||
                g_local_tournament_session->results.results.size() != 2 ||
                !g_local_tournament_session->results.results[0] ||
                g_local_tournament_session->results.results[1] ||
                g_local_tournament_session->launch.pending) {
                product_diagnostic("QA03_COLD_RESTORE_FAILED");
                (void)request_desktop_quit();
                g_local_tournament_panel_acceptance_step = last_step;
                return;
            }
            product_diagnostic("QA03_COLD_RESTORED_FIRST_RECEIPT");
            (void)ur_uniracers_modern_system_key_down(SDLK_RETURN, 0, 0);
        }
        ++g_local_tournament_panel_acceptance_step;
        return;
    }
    if (continue_legs && cold && std::strcmp(cold, "first") == 0 && step == 3) {
        if (g_local_tournament_session &&
            g_local_tournament_session->results.results.size() == 2 &&
            g_local_tournament_session->results.results[0] &&
            !g_local_tournament_session->results.results[1] &&
            !g_local_tournament_session->launch.pending) {
            product_diagnostic("QA03_COLD_FIRST_RESULT");
            (void)request_desktop_quit();
            g_local_tournament_panel_acceptance_step = last_step;
        }
        return;
    }
''',1)
p.write_text(s)
PY
# Causal experiment: the old log cancelled on a transient D7 between unrelated
# menu bytes after course selection. Keep input and score authority identical.
# Test whether both session-clearing and fixture cancellation misread loading
# scratch RAM as a settled frontend. Eight successive observations are a
# diagnostic discriminator, not a shipping definition of MAIN_MENU.
python3 - <<'PY'
from pathlib import Path
p=Path("native/product/uniracers_modern_host.cpp")
s=p.read_text()
def once(old,new):
    global s
    assert s.count(old)==1, old
    s=s.replace(old,new,1)
once("bool g_local_tournament_route_seen_two_player_select;",
     "bool g_local_tournament_route_seen_two_player_select;\nunsigned qa03_frontend_streak = 0;")
once("    const bool settled_frontend =\n        g_ram[0x0313] != 0x01 && g_ram[0x009F] == 0xD7;",
     "    const bool settled_frontend = qa03_frontend_streak >= 8u;")
once("    // The stock join-overlay flag is reset at race entry, so own an",
     '''    if (g_ram && g_ram[0x0313] != 0x01 && g_ram[0x009F] == 0xD7) {
        if (qa03_frontend_streak < 8u) ++qa03_frontend_streak;
        if (qa03_frontend_streak == 1u && g_local_tournament_session &&
            g_local_tournament_session->launch.pending) {
            product_diagnostic("QA03_FRONTEND_CANDIDATE_PENDING");
        }
    } else {
        if (qa03_frontend_streak > 0u && qa03_frontend_streak < 8u &&
            g_local_tournament_session && g_local_tournament_session->launch.pending) {
            std::fprintf(stderr, "QA03_TRANSIENT_FRONTEND streak=%u ready=%d\\n",
                         qa03_frontend_streak, multiplayer_participant_session_ready()?1:0);
        }
        qa03_frontend_streak = 0;
    }
    // The stock join-overlay flag is reset at race entry, so own an''')
once("            !g_multiplayer_run_capture.capturing() &&\n            g_ram[0x0313] != 0x01 && g_ram[0x009F] == 0xD7) {",
     "            !g_multiplayer_run_capture.capturing() &&\n            qa03_frontend_streak >= 8u) {")
p.write_text(s)
PY
# Causal discriminator: stock menu bytes become scratch during course load.
# Compare the legacy mode latch (read-only shadow) with an NMI-qualified latch.
# No guest writes, no participant override, no input-timing changes.
python3 - <<'PY'
from pathlib import Path
p=Path("native/product/uniracers_modern_host.cpp")
s=p.read_text()
old="""    g_widescreen_scene = ur::product::observe_widescreen_scene(
        &g_widescreen_scene_state,
        g_ram[0x0313],
        g_ram[0x009F]);"""
new="""    // The stock frontend NMI is $F60C. During course load $009F is
    // scratch, even before $0313 becomes active; do not relatch the mode.
    const unsigned qa03_nmi = unsigned(g_ram[0x0053]) |
                              (unsigned(g_ram[0x0054]) << 8);
    static ur::product::HostWidescreenSceneState qa03_legacy_mode;
    const auto qa03_old_legacy = qa03_legacy_mode.race_mode;
    const auto qa03_old_guarded = g_widescreen_scene_state.race_mode;
    (void)ur::product::observe_widescreen_scene(
        &qa03_legacy_mode, g_ram[0x0313], g_ram[0x009F]);
    g_widescreen_scene = ur::product::observe_widescreen_scene(
        &g_widescreen_scene_state, g_ram[0x0313],
        qa03_nmi == 0xF60C ? g_ram[0x009F] : 0);
    if (qa03_old_legacy != qa03_legacy_mode.race_mode ||
        qa03_old_guarded != g_widescreen_scene_state.race_mode) {
        std::fprintf(stderr,
            "QA03_MODE_LATCH nmi=%04X menu=%02X active=%02X legacy=%u guarded=%u\\n",
            qa03_nmi, unsigned(g_ram[0x009F]), unsigned(g_ram[0x0313]),
            unsigned(qa03_legacy_mode.race_mode),
            unsigned(g_widescreen_scene_state.race_mode));
    }"""
assert s.count(old)==1
s=s.replace(old,new,1)
old="""    if (stats && !g_run_capture_previous_active && run_active) {
        (void)begin_run_record_capture(stats->frame);"""
new="""    if (stats && !g_run_capture_previous_active && run_active) {
        std::fprintf(stderr,
            "QA03_RACE_EDGE frame=%llu nmi=%04X legacy=%u guarded=%u ready=%d\\n",
            static_cast<unsigned long long>(stats->frame), qa03_nmi,
            unsigned(qa03_legacy_mode.race_mode),
            unsigned(g_widescreen_scene_state.race_mode),
            multiplayer_participant_session_ready()?1:0);
        (void)begin_run_record_capture(stats->frame);"""
assert s.count(old)==1
p.write_text(s.replace(old,new,1))
PY
INPUT="$GITHUB_WORKSPACE/tests/input/two-player-joined-records-acceptance.input"
# First process keeps the proven Dragster input. Second process explicitly
# navigates three rows down on the stock track menu to Switcher (course:04).
# The verified ordinary 2P setup reaches 0x91 after tour Confirm; joined
# route is shifted by 240 frames. Allow 60 frames between direction edges.
python3 - "$INPUT" "$OUT/qa03-second.input" <<'PY'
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
cmake -S "$ROOT" -B "$ROOT/build" -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_ROOT="$FRAMEWORK" -DSNESRECOMP_SDL_BACKEND=SDL3 -DSNESRECOMP_SDL3_FETCH=ON -DSNESRECOMP_SDL3_SOURCE_DIR="$GITHUB_WORKSPACE/.tools/src/sdl3/SDL3-3.4.10"
cmake --build "$ROOT/build" -j"$(nproc)"
WORK="$HOME/qa03"
PREF="$WORK/prefs/gamesbyian/UR-Recomp"
mkdir -p "$PREF" "$WORK/multiplayer-runs"
printf 'UR-PROFILE-CATALOG/1\njoin.alpha|0|MIKE\njoin.bravo|1|ANDREW\n' >"$PREF/profiles-v1.txt"
printf 'seen-v1\n' >"$PREF/onboarding-v1.seen"
printf 'UR-HOST-STATE/6\nprofile=\npause_on_focus_loss=0\nvibration_enabled=1\n' >"$WORK/host-state.txt"
printf 'turbo on\nwait 48000\nquit\n' >"$OUT/qa03-cold.script"
run_phase() {
    local phase="$1" phase_input="$INPUT"
    if [ "$phase" = second ]; then phase_input="$OUT/qa03-second.input"; fi
    env -u UR_MULTIPLAYER_MATCH_ACCEPTANCE -u UR_LOCAL_TOURNAMENT_NATIVE_ACCEPTANCE \
        SDL_AUDIODRIVER=dummy XDG_DATA_HOME="$WORK/prefs" \
        UR_HOST_STATE_PATH="$WORK/host-state.txt" \
        UR_MULTIPLAYER_MATCH_CAPTURE_DIRECTORY="$WORK/multiplayer-runs" \
        UR_LOCAL_MULTIPLAYER_JOIN_ACCEPTANCE=capture \
        UR_LOCAL_TOURNAMENT_PANEL_ACCEPTANCE=legs_continue \
        UR_QA03_COLD_PHASE="$phase" UR_PRODUCT_DIAGNOSTICS=1 \
        SNESRECOMP_INPUT_FILE="$phase_input" timeout 480s xvfb-run -a \
        "$ROOT/build/UniracersSNESRecomp" \
        "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc" \
        --script "$OUT/qa03-cold.script" >"$OUT/$phase.log" 2>&1 || {
            tail -n 80 "$OUT/$phase.log"; return 1;
        }
    grep -E 'UR_LOCAL_TOURNAMENT|UR_MULTIPLAYER_MATCH|QA03_COLD_|QA03_MODE_LATCH|QA03_RACE_EDGE' "$OUT/$phase.log" | tail -n 160
}
run_phase first
grep -q 'QA03_COLD_FIRST_RESULT' "$OUT/first.log"
grep -q 'UR_LOCAL_TOURNAMENT ARMED fixture=0' "$OUT/first.log"
test "$(grep -c 'UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED' "$OUT/first.log")" -eq 1
python3 - "$WORK" "$OUT" <<'PY'
import pathlib,hashlib,json,sys
root,out=map(pathlib.Path,sys.argv[1:])
files=list(root.rglob('fixture-*.urfixture'))
assert len(files)==1 and files[0].name=='fixture-0.urfixture', files
pairs=list(root.rglob('*.urrun.urmatch'))
assert len(pairs)==1,pairs
paths=files+pairs+[pathlib.Path(str(pairs[0]).removesuffix('.urmatch'))]
assert all(p.is_file() for p in paths)
(out/'first-hashes.json').write_text(json.dumps({str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},indent=2))
PY
run_phase second
grep -q 'QA03_COLD_RESTORED_FIRST_RECEIPT' "$OUT/second.log"
grep -q 'UR_LOCAL_TOURNAMENT ARMED fixture=1' "$OUT/second.log"
grep -q 'UR_LOCAL_TOURNAMENT CAPTURE_TAGGED' "$OUT/second.log"
grep -q 'UR_MULTIPLAYER_MATCH CAPTURED .* course=course:04 ' "$OUT/second.log"
grep -q 'QA03_COLD_SECOND_RESULT' "$OUT/second.log"
test "$(grep -c 'UR_LOCAL_TOURNAMENT FIXTURE_COMMITTED' "$OUT/second.log")" -eq 1
python3 - "$WORK" "$OUT" <<'PY'
import pathlib,hashlib,json,sys
root,out=map(pathlib.Path,sys.argv[1:])
before=json.loads((out/'first-hashes.json').read_text())
for name,digest in before.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name
receipts=sorted(root.rglob('fixture-*.urfixture'))
assert [p.name for p in receipts]==['fixture-0.urfixture','fixture-1.urfixture'],receipts
assert receipts[0].parent==receipts[1].parent
assert receipts[0].read_bytes()!=receipts[1].read_bytes()
pairs=list(root.rglob('*.urrun.urmatch'))
assert len(pairs)==2,pairs
paths=receipts+pairs+[pathlib.Path(str(p).removesuffix('.urmatch')) for p in pairs]
assert all(p.is_file() for p in paths)
(out/'second-hashes.json').write_text(json.dumps({str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},indent=2))
print('QA03_COLD_TWO_GUEST_FIXTURES_PASS receipts=2 pairs=2 old_bytes_unchanged=1 gate_credit=0')
PY
