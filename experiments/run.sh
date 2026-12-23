#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
PULSE_PID=
trap 'if [ -n "$PULSE_PID" ]; then kill "$PULSE_PID" 2>/dev/null || true; wait "$PULSE_PID" 2>/dev/null || true; fi; rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev pulseaudio pulseaudio-utils libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
# Qualify the pristine DSP blob before adding the RF095 observation hooks.
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
python3 tools/baldosa_dsp_streaming_patch.py --game "$TMP/baldosa"
python3 -m unittest discover -s tests/unit -p test_baldosa_product_pause_spike.py
python3 tools/baldosa_guest_adapter_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_product_execution_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_product_pause_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
# Complete downstream product linkage using the existing shipping staging order.
python3 tools/baldosa_modern_user_data_spike.py --game "$TMP/baldosa"
python3 tools/baldosa_modern_profile_activation_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_modern_options_spike.py --game "$TMP/baldosa"
python3 tools/baldosa_sdl_controller_lifecycle_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_sdl_display_lifecycle_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_session_end_spike.py --game "$TMP/baldosa"
sha256sum "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c" > "$OUT/product-host-before-instrumentation.sha256"
sha256sum tools/baldosa_dsp_streaming_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.h" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp_shadow.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp_shadow.h" "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/snes/snes.c" "${TMP}/baldosa/src/game_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/snes/apu.c" "$TMP/baldosa/snesrecomp/runner/src/snes/apu.h" > "$OUT/streaming-source.sha256"
python3 - "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c" "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c" <<'PY'
from pathlib import Path
import sys
host,common=map(Path,sys.argv[1:])
def rep(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)
s=host.read_text()
s=rep(s,'static bool g_audio_primed;','static bool fidelity_window;\nstatic bool g_audio_primed;')
s=rep(s,'  ++g_audio_callback_count;\n  while (len != 0) {',r'''  ++g_audio_callback_count;
  int witness_len=len;
  uint32_t witness_read=g_snes->apu->dsp->sampleRead;
  uint32_t witness_queued=dsp_available(g_snes->apu->dsp);
  while (len != 0) {''')
s=rep(s,'    len -= n;\n  }\n  SDL_UnlockMutex(g_audio_mutex);',r'''    len -= n;
  }
  if (fidelity_window) {
    extern unsigned FidelityUnderflows(void);
    extern unsigned FidelityPriming(void);
    fprintf(stderr,"CALLBACK %.9f %d %u %u %u %u %u %u\n",MonotonicSeconds(),witness_len,
       witness_read,g_snes->apu->dsp->sampleRead,witness_queued,dsp_available(g_snes->apu->dsp),
       FidelityUnderflows(),FidelityPriming());
  }
  SDL_UnlockMutex(g_audio_mutex);''')
s=rep(s,'    NoteStateFrame();\n    g_audio_producer_active = false;',r'''    NoteStateFrame();
    g_audio_producer_active = false;
    if (frameCtr>=1056 && frameCtr<=1656) {
      SDL_LockMutex(g_audio_mutex);
      fprintf(stderr,"FRAME %u %.9f %u %u %u %d %d %u %u\n",frameCtr,MonotonicSeconds(),
          g_snes->apu->dsp->sampleWrite,g_snes->apu->dsp->sampleRead,
          dsp_available(g_snes->apu->dsp),paced_realtime,g_audio_device!=0,
          g_ram[0x313],g_ram[0xce]);
      if (frameCtr==1056) fidelity_window=true;
      if (frameCtr==1656) fidelity_window=false;
      SDL_UnlockMutex(g_audio_mutex);
      if (frameCtr==1056 || frameCtr==1656) {
        char path[2048];
        snprintf(path,sizeof(path),"%s/f%u.wram.bin",getenv("UR_TIMELINE_DIR"),frameCtr);
        FILE *f=fopen(path,"wb");
        if (!f || fwrite(g_ram,1,0x20000,f)!=0x20000 || fclose(f)) exit(91);
      }
    }''')
s=rep(s,'        audio_trace_on_output_underflow(available, g_frames_per_block);',r'''        extern void FidelityNoteUnderflow(void);
        FidelityNoteUnderflow();
        audio_trace_on_output_underflow(available, g_frames_per_block);''')
s=rep(s,'        runahead_debt = runahead_captured &&', '        runahead_debt = !getenv("UR_FIDELITY_OLD_PRODUCT_DEBT") && runahead_captured &&')
s=rep(s,'      bool keep_debt = game->keep_pacing_debt && game->keep_pacing_debt();',r'''      if (getenv("UR_FIDELITY_PACING_STRESS") && frameCtr>=1190 && frameCtr<=1192) SDL_Delay(8);
      if (getenv("UR_FIDELITY_LONG_STALL") && frameCtr==1400) SDL_Delay(90);
      bool keep_debt = game->keep_pacing_debt && game->keep_pacing_debt();''')
s=rep(s,'      snes_host_clock_simulation_done(&video_clock, MonotonicSeconds(), keep_debt,\n                                      RtlLastFramePeriods());',r'''      double witness_before=MonotonicSeconds();
      double witness_deadline=video_clock.next_simulation;
      snes_host_clock_simulation_done(&video_clock, witness_before, keep_debt,
                                      RtlLastFramePeriods());
      if (frameCtr>=1056 && frameCtr<=1656)
        fprintf(stderr,"PACING %u %.9f %.9f %.9f %.9f %d %.9f\n",
          frameCtr,guest_start,witness_before,witness_deadline,video_clock.next_simulation,
          keep_debt,(double)RtlLastFramePeriods());''')
host.write_text(s)
s=common.read_text()
s=rep(s,'static void rtl_render_native(Dsp *dsp, int16 *out, int frames) {',r'''static unsigned fidelity_underflows, fidelity_priming;
unsigned FidelityUnderflows(void) { return fidelity_underflows; }
unsigned FidelityPriming(void) { return fidelity_priming; }
void FidelityNoteUnderflow(void) { ++fidelity_underflows; }
static void rtl_render_native(Dsp *dsp, int16 *out, int frames) {''')
s=rep(s,'      audio_trace_on_output_priming(available);','      ++fidelity_priming;\n      audio_trace_on_output_priming(available);')
s=rep(s,'    audio_trace_on_output_underflow(available, (uint32_t)(frames - usable));','    ++fidelity_underflows;\n    audio_trace_on_output_underflow(available, (uint32_t)(frames - usable));')
common.write_text(s)
PY
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
sha256sum "$NATIVE" > "$OUT/binary.sha256"
python3 - "$TMP" <<'PY'
import sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'tools'))
import probe_original_event_complete as p
d=Path(sys.argv[1])
subprocess.run([sys.executable,'tools/extract_smv_input.py',str(p.movie.ARCHIVE),'--input-out',str(d/'movie.input'),'--sram-out',str(d/'seed.srm'),'--sram-size','8192','--json-out',str(d/'movie-meta.json')],check=True)
(d/'long.script').write_text(p.stock_crawler_script(2)+'wait 800\nquit\n')
PY
cp "$TMP/long.script" "$OUT/route.script"
sha256sum "$TMP/seed.srm" > "$OUT/seed.sha256"
# Use a private, ephemeral, clocked null sink, not SDL's integer-delay dummy driver.
export PULSE_SERVER="unix:$TMP/pulse.sock"
export PULSE_SINK=fidelity
pulseaudio -n --daemonize=no --use-pid-file=no --exit-idle-time=-1 --log-target=stderr \
  --load="module-native-protocol-unix socket=$TMP/pulse.sock auth-anonymous=1" \
  --load="module-null-sink sink_name=fidelity rate=48000 channels=2" > "$OUT/pulse-server.log" 2>&1 &
PULSE_PID=$!
for attempt in $(seq 1 30); do
  if pactl info > "$OUT/pulse-info.txt" 2>&1; then break; fi
  kill -0 "$PULSE_PID"
  sleep 1
done
pactl info > "$OUT/pulse-info.txt"
pactl list short sinks > "$OUT/pulse-sinks.txt"
grep -w fidelity "$OUT/pulse-sinks.txt"
run() {
  local name="$1" depth="$2" freq="$3" debt="$4" stress="$5" enabled="$6"
  local -a pacing_env=()
  if [ "$debt" = 0 ]; then pacing_env+=(UR_FIDELITY_OLD_PRODUCT_DEBT=1); fi
  if [ "$name" = authentic48 ]; then pacing_env+=(UR_EXECUTION_MODE=authentic); fi
  if [ "$stress" = 1 ]; then pacing_env+=(UR_FIDELITY_PACING_STRESS=1); fi
  if [ "$stress" = 2 ]; then pacing_env+=(UR_FIDELITY_LONG_STALL=1); fi
  mkdir -p "$TMP/$name/saves" "$OUT/$name"
  cp "$TMP/seed.srm" "$TMP/$name/saves/save.srm"
  printf '[General]\nDisableFrameDelay = 0\n[Sound]\nEnableAudio = %s\nAudioFreq = %s\nAudioSamples = 512\n' "$enabled" "$freq" > "$TMP/$name/config.ini"
  local rc=0
  (cd "$TMP/$name"; env "${pacing_env[@]}" SDL_AUDIODRIVER=pulseaudio SNESRECOMP_RUNAHEAD="$depth" SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" UR_TIMELINE_DIR="$OUT/$name" SNESRECOMP_FRAME_TIMING="$OUT/$name/frame-timing.csv" SNESRECOMP_HOST_PROFILE_START_FRAME=1056 timeout 240s xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/$name/config.ini" --script "$TMP/long.script" "$ROM") > "$OUT/$name/host.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$name/exit.txt"
  test "$rc" = 0
}
run stress_default48 1 48000 0 1 1
run stress_bounded48 1 48000 1 1 1
run long_bounded48 1 48000 1 2 1
run ordinary48 0 48000 1 0 1
run muted48 1 48000 1 0 0
run authentic48 0 48000 1 1 1
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys,re,json,hashlib
p=Path(sys.argv[1])
report={}
for name in ('stress_default48','stress_bounded48','long_bounded48','ordinary48','muted48','authentic48'):
    d=p/name
    log=(d/'host.log').read_text()
    assert int((d/'exit.txt').read_text())==0 and '[brk]' not in log and 'rollback load FAILED' not in log
    frames=[(int(x[0]),float(x[1]),*map(int,x[2:])) for x in re.findall(r'^FRAME (\d+) ([\d.]+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)$',log,re.M)]
    cb=[(float(x[0]),*map(int,x[1:])) for x in re.findall(r'^CALLBACK ([\d.]+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)$',log,re.M)]
    assert [f[0] for f in frames]==list(range(1056,1657)),name
    muted=name=='muted48'
    assert all(f[5:]==(1,int(not muted),1,1) for f in frames),name
    if muted:
        assert not cb,name
    else:
        assert 'audio=pulseaudio' in log and 'audio device opened: freq=48000' in log,name
        assert len(cb)>100 and cb[-1][0]>cb[0][0],name
        assert all(f[2]-f[3]==f[4] for f in frames),name
        assert all(c[3]-c[2]==c[4]-c[5] for c in cb),name
        assert all(a[3]==b[2] for a,b in zip(cb,cb[1:])),name
        assert sum(c[3]-c[2] for c in cb)==frames[-1][3]-frames[0][3],name
        assert all(c[1]%4==0 for c in cb)
    pace=[(int(x[0]),*map(float,x[1:])) for x in re.findall(r'^PACING (\d+) ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) (\d+) ([\d.]+)$',log,re.M)]
    assert [x[0] for x in pace]==list(range(1056,1657)),name
    assert all(x[2]>=x[1] for x in pace),name
    # Deadline may remain in the past if pacing debt is deliberately retained.
    assert (d/'frame-timing.csv').stat().st_size>1000,name
    import csv
    profiles=list(csv.DictReader((d/'frame-timing.csv').open()))
    assert profiles and {'frame','guest_ms','raster_ms','acquire_ms','compose_ms','present_ms','wait_ms'} <= profiles[0].keys(),name
    assert sum(1056<=int(row['frame'])<=1656 for row in profiles)>=550,name
    if not muted:
        assert all(f[2]-prev[2] in (534,535) for prev,f in zip(frames,frames[1:])),name
    for _,start,done,before,after,keep,periods in pace:
        # Exact host clock contract, including rebase for excessive debt.
        hz=60.098811862
        expected=before+periods/hz if keep or done<=before+periods/hz else done+1/hz
        # Allow title-specific simulation rate; retain raw tuples for review.
        assert abs(expected-after)<0.0001,(name,before,after,expected)
    if name in ('long_bounded48','stress_bounded48'):
        assert any(x[5] for x in pace),name
        assert all(x[2]-x[3]<=(x[6]+1)/60.098811862+0.0001 for x in pace if x[5]),name
        if name=='long_bounded48':
            assert any(x[5] for x in pace if 1401<=x[0]<=1410),name
    elif name=='authentic48':
        assert any(x[5] for x in pace),name
        assert all(0<=x[2]-x[3]<3/60.098811862+0.0001 for x in pace if x[5]),name
    else:
        assert not any(x[5] for x in pace),name
    if name.startswith('long_'):
        stall=next(x for x in pace if x[0]==1400)
        assert stall[2]-stall[1]>=0.09 and not stall[5],(name,stall)
        assert abs(stall[4]-stall[2]-1/60.098811862)<0.0001,(name,stall)
    elapsed=frames[-1][1]-frames[0][1]
    producer=(frames[-1][2]-frames[0][2])%2**32
    retired=(frames[-1][3]-frames[0][3])%2**32
    wrams=[(d/f'f{f}.wram.bin').read_bytes() for f in (1056,1656)]
    assert all(len(w)==131072 for w in wrams)
    report[name]=dict(seconds=elapsed,frame_rate=600/elapsed,native_published=producer,native_retired=retired,
      ring_start=frames[0][4],ring_end=frames[-1][4],ring_min=min(f[4] for f in frames),ring_max=max(f[4] for f in frames),
      callback_count=len(cb),output_pairs=sum(c[1]//4 for c in cb),callback_observed_rate=sum(c[1]//4 for c in cb[1:])/(cb[-1][0]-cb[0][0]) if cb else None,
      underflow_events_after_first_callback=cb[-1][6]-cb[0][6] if cb else None,priming_events_after_first_callback=cb[-1][7]-cb[0][7] if cb else None,
      wrams=[hashlib.sha256(w).hexdigest() for w in wrams],
      deadline_late_frames=sum(x[2]>x[3] for x in pace),
      deadline_resets=sum(x[4]-x[3]>0.018 for x in pace),
      bounded_debt_frames=sum(bool(x[5]) for x in pace),
      max_deadline_lag_ms=max((x[2]-x[3])*1000 for x in pace),
      max_guest_to_pacing_ms=max((x[2]-x[1])*1000 for x in pace))
assert len({tuple(v['wrams']) for v in report.values()})==1
(p/'paced-delivery-review.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
# Null-sink clocking is independent of SDL dummy delay quantization, but is not physical playback.
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
