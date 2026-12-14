#!/usr/bin/env bash
set -euo pipefail
cd "$GITHUB_WORKSPACE"
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init snesrecomp
G="$TMP/baldosa/snesrecomp"
test "$(git -C "$G" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
test "$(git hash-object "$G/runner/src/apu_frame_clock.h")" = f00c233438db217c18779e0e0c2024d304aa4871
test "$(git hash-object "$G/runner/src/common_rtl.c")" = f47a42b5df4293a9936b7b68726bfe0861a9dd7d
test "$(git hash-object third_party/src/snes9x-libretro/apu/apu.cpp)" = 3d0efb5aa92b4fce4c9f8e288cbd841a04d60ade
python3 -m unittest discover -s tests/unit -p 'test_baldosa_spc*rate_patch.py'
python3 -m unittest discover -s tests/unit -p test_baldosa_spc_frame_clock_patch.py
for variant in pinned rate rate_frame; do
  case "$variant" in
    rate) python3 tools/baldosa_spc_reference_rate_patch.py --game "$TMP/baldosa";;
    rate_frame) python3 tools/baldosa_spc_frame_clock_patch.py --game "$TMP/baldosa";;
  esac
  D="$TMP/$variant"; mkdir "$D"
  cp "$G/runner/src/apu_frame_clock.h" "$D/"
  python3 - "$G/runner/src/common_rtl.c" "$D/driver.c" <<'PY'
import sys,re
from pathlib import Path
s=Path(sys.argv[1]).read_text()
def func(signature):
    assert s.count(signature)==1,signature
    start=s.index(signature)
    left=s.index("{",start)
    depth=1
    for i in range(left+1,len(s)):
        if s[i]=="{": depth+=1
        elif s[i]=="}": depth-=1
        if depth==0:return s[start:i+1]
    raise AssertionError(signature)
b=re.search(r"uint64_t boundary = g_extended_frame_timing.*?;",s,re.S)
assert b
Path(sys.argv[2]).write_text(r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <inttypes.h>
#include "apu_frame_clock.h"
static struct {uint64_t master_cycles;} g_cpu;
static uint64_t g_apu_frame_start_master;
static uint64_t snes_frame_counter;
static bool g_extended_frame_timing;
static RtlApuFrameClock g_apu_frame_clock;
'''+func("static uint64_t rtl_apu_guest_cycle(void) {")+"\n"+
func("double RtlLastFramePeriods(void) {")+"\n"+
"static uint64_t boundary_at_finish(void) {"+b.group(0)+"return boundary;}\n"+r'''
static void reset(uint64_t master) {
  g_cpu.master_cycles=master;
  snes_frame_counter=0;
  g_apu_frame_clock=(RtlApuFrameClock){0};
  g_apu_frame_start_master=master;
}
int main(void) {
  const uint64_t F=RTL_MASTER_CYCLES_PER_FRAME;
  printf("size,%zu\n",sizeof(RtlApuFrameClock));
  g_extended_frame_timing=false;
  reset(900000);
  for (unsigned i=0;i<4096;i++) {
    snes_frame_counter=i;
    g_cpu.master_cycles=g_apu_frame_start_master+F/2;
    uint64_t mid=rtl_apu_guest_cycle();
    snes_frame_counter++;
    printf("fixed,%u,%"PRIu64",%"PRIu64"\n",i,mid,boundary_at_finish());
  }
  g_extended_frame_timing=true;
  reset(900000);
  for(unsigned i=0;i<64;i++) {
    rtl_apu_clock_begin(&g_apu_frame_clock,g_cpu.master_cycles);
    uint64_t start=rtl_apu_guest_cycle();
    g_cpu.master_cycles+=F/2;
    uint64_t mid=rtl_apu_guest_cycle();
    g_cpu.master_cycles+=F-F/2;
    uint64_t end=boundary_at_finish();
    printf("extended,%u,%"PRIu64",%"PRIu64",%"PRIu64",%.12f\n",i,start,mid,end,RtlLastFramePeriods());
  }
  unsigned char snapshot[sizeof(RtlApuFrameClock)];
  memcpy(snapshot,&g_apu_frame_clock,sizeof snapshot);
  RtlApuFrameClock saved=g_apu_frame_clock;
  uint64_t at=g_cpu.master_cycles;
  // A loader spanning multiple fields, followed by a short iteration.
  const uint64_t spans[]={3*F+121,1000,2*F-1000,F};
  uint64_t first[4];
  for(unsigned pass=0;pass<2;pass++) {
    if(pass) {
      reset(at);
      memcpy(&g_apu_frame_clock,snapshot,sizeof snapshot);
      assert(!memcmp(&g_apu_frame_clock,&saved,sizeof saved));
    }
    for(unsigned i=0;i<4;i++) {
      rtl_apu_clock_begin(&g_apu_frame_clock,g_cpu.master_cycles);
      g_cpu.master_cycles+=spans[i];
      uint64_t end=boundary_at_finish();
      if(!pass) first[i]=end;
      else assert(first[i]==end);
      printf("loader,%u,%u,%"PRIu64",%"PRIu64",%.12f\n",pass,i,spans[i],end,RtlLastFramePeriods());
    }
  }
  reset(123456789);
  rtl_apu_clock_begin(&g_apu_frame_clock,g_cpu.master_cycles);
  assert(rtl_apu_guest_cycle()==0);
  g_cpu.master_cycles+=F;
  printf("reset,%"PRIu64"\n",boundary_at_finish());
  return 0;
}
''')
PY
  cc -std=c99 -Wall -Wextra -Werror -O2 "$D/driver.c" -o "$D/clock"
  "$D/clock" >"$OUT/$variant.csv"
  sha256sum "$D/apu_frame_clock.h" "$D/driver.c" >"$OUT/$variant-source.txt"
done
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys,csv,json
o=Path(sys.argv[1]); F=357368; N=15664; D=328125
ref=lambda t:t*N//D
summary={}
for name in ('pinned','rate','rate_frame'):
    rows=list(csv.reader((o/(name+'.csv')).open()))
    fixed=[r for r in rows if r[0]=='fixed']
    ext=[r for r in rows if r[0]=='extended']
    loader=[r for r in rows if r[0]=='loader']
    assert len(fixed)==4096 and len(ext)==64 and len(loader)==8
    fixed_equal=sum(int(r[2])==ref(int(r[1])*F+F//2) and int(r[3])==ref((int(r[1])+1)*F) for r in fixed)
    if name=='pinned':
        assert fixed_equal==0 and int(ext[-1][4])==64*17088
    else:
        assert fixed_equal==4096
    if name=='rate':
        for r in ext:
            i=int(r[1]); assert list(map(int,r[2:5]))==[ref(i*F),ref(i*F+F//2),ref((i+1)*F)]
            assert float(r[5])==1.0
        t=64*F
        for r in loader[:4]:
            span=int(r[3]);t+=max(span,F);assert int(r[4])==ref(t)
    # The header's actual copy/restore is not a real guest save/load witness.
    assert [r[2:] for r in loader[:4]]==[r[2:] for r in loader[4:]]
    summary[name]={'fixed_matches':fixed_equal,'extended_end':int(ext[-1][4]),'extended_nominal_error':int(ext[-1][4])-ref(64*F),'clock_bytes':int(rows[0][1]),'loader_boundaries':[int(r[4]) for r in loader[:4]],'reset_first_field':int(rows[-1][1]),'byte_copy_replay':True}
assert summary['rate']['clock_bytes']!=summary['pinned']['clock_bytes']
assert summary['rate']['reset_first_field']==ref(F)
assert summary['rate_frame']['extended_end']==ref(64*F-32*4)
(o/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
PY
