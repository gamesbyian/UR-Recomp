#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
git clone --quiet --no-checkout https://github.com/baldosa/snesrecomp.git "$TMP/native"
git -C "$TMP/native" checkout --quiet --detach 075fbe4c8e0d97b0013be541795c39cb644a9709
test "$(git -C "$TMP/native" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
S="$TMP/native/runner/src/snes"
python3 - "$S" <<'PY'
import hashlib,pathlib,sys
p=pathlib.Path(sys.argv[1])/"apu.c"
raw=p.read_bytes()
assert hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()=="d3b14790708d775bf89103adf332f5b3ff1b6d28"
s=raw.decode()
def once(a,b):
    global s
    assert s.count(a)==1,a
    s=s.replace(a,b,1)
once("""    if(apu->timer[i].cycles == 0) {
      apu->timer[i].cycles = i == 2 ? 16 : 128;
      if(apu->timer[i].enabled) {""","""    if(apu->timer[i].cycles == 0) {
      apu->timer[i].cycles = i == 2 ? 16 : 128;
    }
    if(--apu->timer[i].cycles == 0) {
      if(apu->timer[i].enabled) {""")
once("    apu->timer[i].cycles--;\n  }","  }")
once("  sli->func(sli, apu->ram, offsetof(Apu, pad) + 6 - offsetof(Apu, ram));",
"""  sli->func(sli, apu->ram, offsetof(Apu, pad) + 6 - offsetof(Apu, ram));
  /* Old reload-pulse states have their next pulse in c+1 cycles.
   * Translate phase, not accumulated divider/counter. */
  if(snes_saveload_get_version()<12) {
    for(int i=0;i<3;i++) {
      unsigned period=i==2 ? 16 : 128;
      if(apu->timer[i].cycles<period)
        apu->timer[i].cycles=(apu->timer[i].cycles+1)%period;
    }
  }""")
p.with_name("apu_phase_candidate.c").write_text(s)
PY
cat > "$TMP/probe.c" <<'C'
#include "apu.h"
#include <assert.h>
#include <stdio.h>
#include <stddef.h>
#include <stdint.h>
uint64_t g_apu_timer0_total_ticks;
static uint32_t version=12;
uint32_t snes_saveload_get_version(void) {return version;}
int spc_runOpcode(Spc *s) {(void)s;return 1;}
void spc_reset(Spc *s) {(void)s;}
void dsp_reset(Dsp *d) {(void)d;}
void dsp_cycle(Dsp *d) {(void)d;}
uint8_t dsp_read(Dsp *d,uint8_t a) {(void)d;(void)a;return 0;}
void dsp_write(Dsp *d,uint8_t a,uint8_t v) {(void)d;(void)a;(void)v;}
void dsp_saveload(Dsp *d,SaveLoadInfo *s) {(void)d;(void)s;}
void spc_saveload(Spc *d,SaveLoadInfo *s) {(void)d;(void)s;}
void audio_trace_on_cpu_port_apply(uint8_t p,uint8_t v) {(void)p;(void)v;}
void audio_trace_on_spc_port_read(uint8_t p,uint8_t v) {(void)p;(void)v;}
void audio_trace_on_spc_port_write(uint8_t p,uint8_t v) {(void)p;(void)v;}
typedef struct {
  SaveLoadInfo base;
  unsigned char bytes[offsetof(Apu,pad)+6-offsetof(Apu,ram)];
  int read;
  size_t count;
} Stream;
static void transfer(SaveLoadInfo *s,void *data,size_t n) {
  Stream *f=(Stream *)s;
  assert(n==sizeof(f->bytes)&&f->count==0);
  if(f->read)memcpy(data,f->bytes,n);else memcpy(f->bytes,data,n);
  f->count=n;
}
static void stream(Apu *a,Stream *s,int load,unsigned v) {
  s->base.func=transfer;s->read=load;s->count=0;version=v;
  apu_saveload(a,&s->base);
  assert(s->count==sizeof(s->bytes));version=12;
}
static unsigned period(unsigned i) {return i==2?16:128;}
static uint64_t hash=UINT64_C(14695981039346656037);
static void feed(unsigned x) {hash=(hash^x)*UINT64_C(1099511628211);}
static void snapshot(Apu *a) {
  Stream s={0};Apu copy={0};
  stream(a,&s,0,12);stream(&copy,&s,1,12);
  assert(!memcmp(copy.timer,a->timer,sizeof(a->timer)));
  assert(copy.cycles==a->cycles&&copy.cpuCyclesLeft==a->cpuCyclesLeft);
}
int main(int argc,char **argv) {
  int candidate=argc==2&&!strcmp(argv[1],"candidate");
  Apu a={0};Spc s={0};a.spc=&s;apu_reset(&a);
  a.timer[2].enabled=true;a.timer[2].target=1;
  apu_cycle(&a);
  assert(a.timer[2].counter==(candidate?0:1));
  if(candidate) {
    for(unsigned i=1;i<16;i++)apu_cycle(&a);
    assert(a.timer[2].counter==1);
  }
  const unsigned targets[]={0,1,20,230};
  unsigned checks=0,loads=0;
  for(unsigned k=0;k<4;k++)for(unsigned phase=0;phase<128;phase++)
  for(unsigned mask=0;mask<8;mask++) {
    Apu old={0};Stream f={0};
    old.cpuCyclesLeft=1;old.cycles=phase+256;
    for(unsigned i=0;i<3;i++) {
      old.timer[i].cycles=phase%period(i);
      old.timer[i].enabled=(mask>>i)&1;
      old.timer[i].target=targets[k];
      old.timer[i].divider=(phase*3+i*7)&255;
      old.timer[i].counter=(phase+i)&15;
    }
    stream(&old,&f,0,12);
    memset(&a,0,sizeof(a));a.spc=&s;
    stream(&a,&f,1,11);loads++;
    for(unsigned i=0;i<3;i++) {
      assert(a.timer[i].divider==old.timer[i].divider);
      assert(a.timer[i].counter==old.timer[i].counter);
      assert(a.timer[i].cycles==(old.timer[i].cycles+(candidate?1:0))%period(i));
    }
    for(unsigned c=0;c<521;c++) {
      if(c==23)apu_cpuWrite(&a,0xf1,mask^5);
      if(c==61)apu_cpuWrite(&a,0xf1,mask);
      if(c==137)apu_cpuWrite(&a,0xfa+(phase%3),targets[(k+1)%4]);
      if(c==211)apu_cpuWrite(&a,0xf1,7);
      if(c==381)apu_cpuWrite(&a,0xf1,0);
      apu_cycle(&a);
      for(unsigned i=0;i<3;i++) {
        feed((a.timer[i].cycles+period(i)-(candidate?1:0))%period(i));
        feed(a.timer[i].divider);feed(a.timer[i].counter);
        feed(a.timer[i].target);feed(a.timer[i].enabled);
        if(c%31==0)feed(apu_cpuRead(&a,0xfd+i));
        checks++;
      }
      if(c==19||c==255||c==520)snapshot(&a);
    }
  }
  printf("legacy_loads=%u dynamic_timer_checks=%u state_roundtrips=%u normalized_state_hash=%016llx\n",loads,checks,3*loads,(unsigned long long)hash);
  return 0;
}
C
for side in baseline candidate; do
  src="$S/apu.c"
  if [ "$side" = candidate ]; then src="$S/apu_phase_candidate.c"; fi
  cc -std=c11 -O2 -ffunction-sections -fdata-sections -I"$S" -I"$S/.." "$TMP/probe.c" "$src" -Wl,--gc-sections -o "$TMP/$side"
  "$TMP/$side" "$side" > "$OUT/$side.txt"
done
cmp "$OUT/baseline.txt" "$OUT/candidate.txt"
sha256sum "$S/apu.c" "$S/apu_phase_candidate.c" "$TMP/probe.c" > "$OUT/source.sha256"
cat "$OUT/candidate.txt"
