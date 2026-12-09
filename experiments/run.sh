#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
# Independently repair rollback of the existing clock; no beam timing treatment.
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
test "$(git hash-object "$TMP/baldosa/snesrecomp/runner/src/apu_frame_clock.h")" = f00c233438db217c18779e0e0c2024d304aa4871
test "$(git hash-object "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c")" = f47a42b5df4293a9936b7b68726bfe0861a9dd7d
python3 - "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
def once(a,b):
    global s
    assert s.count(a)==1, a
    s=s.replace(a,b,1)
# Keep the v6 persisted execution-state structure and RTLS layout unchanged.
# Only the process-local rollback envelope needs an additional exact clock.
once("size_t RtlRollbackSnapshotBound(void) {", """typedef struct RtlRollbackClockTail {
  uint64_t magic;
  RtlApuFrameClock clock;
} RtlRollbackClockTail;
#define RTL_RB_CLOCK_MAGIC 0x5552415055434c4bull
size_t RtlRollbackSnapshotBound(void) {""")
once("exec + sizeof(RtlRollbackResidue);","exec + sizeof(RtlRollbackResidue) + sizeof(RtlRollbackClockTail);")
once("  RtlRollbackResidue residue;\n\n  if (!data || !g_snes)","  RtlRollbackResidue residue;\n  RtlRollbackClockTail tail = {0};\n\n  if (!data || !g_snes)")
once("capacity < used + sizeof(exec_len) + sizeof(residue)","capacity < used + sizeof(exec_len) + sizeof(residue) + sizeof(tail)")
once("capacity - used - sizeof(exec_len) - sizeof(residue)","capacity - used - sizeof(exec_len) - sizeof(residue) - sizeof(tail)")
once("  rtl_rb_residue_capture(&residue);\n  RtlApuUnlock();","  rtl_rb_residue_capture(&residue);\n  tail.magic = RTL_RB_CLOCK_MAGIC;\n  tail.clock = g_apu_frame_clock;\n  RtlApuUnlock();\n  memcpy((uint8 *)data + used, &tail, sizeof(tail));\n  used += sizeof(tail);")
once("  RtlRollbackResidue residue;\n  DspOutputRing ring;","  RtlRollbackResidue residue;\n  RtlRollbackClockTail tail;\n  DspOutputRing ring;")
once("size <= sizeof(residue) + sizeof(exec_len)","size <= sizeof(residue) + sizeof(exec_len) + sizeof(tail)")
once("  guest -= sizeof(exec_len);\n  memcpy(&exec_len", "  guest -= sizeof(tail);\n  memcpy(&tail, (const uint8 *)data + guest, sizeof(tail));\n  if (tail.magic != RTL_RB_CLOCK_MAGIC) return false;\n  guest -= sizeof(exec_len);\n  memcpy(&exec_len")
# Env switch for negative control, not intended for production.
once("  if (ok)\n    rtl_rb_residue_apply(&residue);","  if (ok) {\n    rtl_rb_residue_apply(&residue);\n    if (!getenv(\"UR_RB_CLOCK_NEGATIVE\")) g_apu_frame_clock = tail.clock;\n  }")
once("bool RtlRunFrame(uint32 inputs) {","static void ur_rb_clock_probe(uint32 inputs);\nbool RtlRunFrame(uint32 inputs) {")
once("  snes_rb_probe_after_frame(inputs);\n#endif\n\n  return false;","  snes_rb_probe_after_frame(inputs);\n#endif\n  ur_rb_clock_probe(inputs);\n\n  return false;")
s += r'''
/* Experiment only. Execute real runtime save, two subsequent frames,
 * restore, and replay. Test the actual clock and port scheduler, not a
 * model of the save format. Exit before returning to the UI after the probe. */
static void ur_rb_clock_probe(uint32 inputs) {
  static bool entered;
  if (entered || snes_frame_counter != 600 || !getenv("UR_RB_CLOCK_PROBE")) return;
  entered = true;
  if (!g_extended_frame_timing) { fprintf(stderr,"RB_CLOCK_NOT_EXTENDED\n"); exit(43); }
  size_t bound = RtlRollbackSnapshotBound();
  uint8 *data = malloc(bound);
  if (!data) exit(44);
  size_t size = RtlRollbackSaveToMemory(data, bound);
  if (!size) { fprintf(stderr,"RB_CLOCK_SAVE_FAILED\n"); exit(44); }
  RtlApuFrameClock before = g_apu_frame_clock;
  ApuPortSched ports_before = {0}, ports_restored = {0}, ports_after = {0}, ports_replay = {0};
  RtlApuLock();
  apu_port_sched_save(g_snes->apu, &ports_before);
  RtlApuUnlock();
  RtlRunFrame(inputs); RtlRunFrame(inputs);
  RtlApuFrameClock after = g_apu_frame_clock;
  RtlApuLock();
  apu_port_sched_save(g_snes->apu, &ports_after);
  RtlApuUnlock();
  if (after.next_guest == before.next_guest) { fprintf(stderr,"RB_CLOCK_NO_ADVANCE\n"); exit(45); }
  /* Corrupt only the new tail magic: reject before touching live state. */
  size_t at = size - sizeof(RtlRollbackResidue) - sizeof(RtlRollbackClockTail);
  data[at] ^= 1;
  if (RtlRollbackLoadFromMemory(data, size) ||
      memcmp(&after, &g_apu_frame_clock, sizeof(after))) {
    fprintf(stderr,"RB_CLOCK_CORRUPT_ACCEPTED\n"); exit(46);
  }
  data[at] ^= 1;
  if (!RtlRollbackLoadFromMemory(data, size)) { fprintf(stderr,"RB_CLOCK_LOAD_FAILED\n"); exit(47); }
  RtlApuLock();
  apu_port_sched_save(g_snes->apu, &ports_restored);
  RtlApuUnlock();
  fprintf(stderr,"RB_CLOCK before=%llu discarded=%llu restored=%llu port_before=%llu port_restored=%llu\n",
    (unsigned long long)before.next_guest,(unsigned long long)after.next_guest,
    (unsigned long long)g_apu_frame_clock.next_guest,(unsigned long long)ports_before.clock,
    (unsigned long long)ports_restored.clock);
  if (memcmp(&before, &g_apu_frame_clock, sizeof(before))) {
    fprintf(stderr,"RB_CLOCK_RESTORE_MISMATCH\n"); exit(42);
  }
  if (memcmp(&ports_before, &ports_restored, sizeof(ports_before))) {
    fprintf(stderr,"RB_CLOCK_PORT_RESTORE_MISMATCH\n"); exit(48);
  }
  RtlRunFrame(inputs); RtlRunFrame(inputs);
  RtlApuLock();
  apu_port_sched_save(g_snes->apu, &ports_replay);
  RtlApuUnlock();
  fprintf(stderr,"RB_CLOCK replay=%llu expected=%llu\n",
    (unsigned long long)g_apu_frame_clock.next_guest,(unsigned long long)after.next_guest);
  if (memcmp(&after, &g_apu_frame_clock, sizeof(after)) ||
      memcmp(&ports_after, &ports_replay, sizeof(ports_after))) {
    fprintf(stderr,"RB_CLOCK_REPLAY_MISMATCH\n"); exit(49);
  }
  free(data);
  fprintf(stderr,"RB_CLOCK_RESTORE_REPLAY_PASS\n");
  exit(0);
}
'''
p.write_text(s)
PY
sha256sum "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c" > "$OUT/clock-source.sha256"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
printf '[Sound]\nEnableAudio = 0\n' > "$TMP/config.ini"
printf 'wait 700\nquit\n' > "$TMP/probe.script"
for mode in control repair; do
  mkdir -p "$TMP/$mode"
  rc=0
  (
    cd "$TMP/$mode"
    export SDL_AUDIODRIVER=dummy SNESRECOMP_FRAMEDUMP_PIXELS=0 UR_RB_CLOCK_PROBE=1
    if [ "$mode" = control ]; then export UR_RB_CLOCK_NEGATIVE=1; fi
    timeout 120s xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/config.ini" --script "$TMP/probe.script" "$ROM"
  ) > "$OUT/$mode.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$mode.exit"
done
sha256sum "$NATIVE" > "$OUT/native.sha256"
test "$(cat "$OUT/control.exit")" -eq 42
grep -Fx RB_CLOCK_RESTORE_MISMATCH "$OUT/control.log"
test "$(cat "$OUT/repair.exit")" -eq 0
grep -Fx RB_CLOCK_RESTORE_REPLAY_PASS "$OUT/repair.log"
