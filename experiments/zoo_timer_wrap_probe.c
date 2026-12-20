/* Direct actual apu_cycle/CPU timer-read witness. Only unrelated SPC,
 * DSP and observation callbacks are stubbed; production timer code is linked
 * from the exact pinned baseline or candidate source, not copied here. */
#include "apu.h"
#include <assert.h>
#include <stdio.h>

uint64_t g_apu_timer0_total_ticks;
int spc_runOpcode(Spc *s) { (void)s; return 1; }
void dsp_cycle(Dsp *d) { (void)d; }
uint8_t dsp_read(Dsp *d, uint8_t a) { (void)d; (void)a; return 0; }
void audio_trace_on_cpu_port_apply(uint8_t p,uint8_t v) {(void)p;(void)v;}
void audio_trace_on_spc_port_read(uint8_t p,uint8_t v) {(void)p;(void)v;}
void ur_ch_native_io(int k,int a,int v,int pc,int c,int sub,int t) {
  (void)k;(void)a;(void)v;(void)pc;(void)c;(void)sub;(void)t;
}

int main(int argc, char **argv) {
  Apu a = {0};
  Spc s = {0};
  a.spc = &s;
  a.cpuCyclesLeft = 1;
  if (argc == 2 && !strcmp(argv[1],"baseline")) {
    a.timer[2].enabled = true;
    a.timer[2].target = 1;
    apu_cycle(&a);
    assert(a.cycles == 1 && a.timer[2].counter == 1);
    puts("TIMER_BASELINE_PREMATURE_PULSE cycle=1 expected=16");
    return 0;
  }
  const unsigned periods[3] = {128,128,16};
  const unsigned targets[4] = {1,20,230,0};
  unsigned cases = 0;
  for (unsigned test=0;test<4;test++) {
    memset(&a,0,sizeof(a));
    a.spc = &s; a.cpuCyclesLeft = 1;
    unsigned phase[3]={0}, divider[3]={0}, counter[3]={0};
    for(unsigned i=0;i<3;i++) {
      a.timer[i].enabled=true;
      a.timer[i].target=targets[test];
    }
    for(unsigned c=1;c<=65536;c++) {
      apu_cycle(&a);
      assert(a.cycles==c && a.portClock==c);
      for(unsigned i=0;i<3;i++) {
        if (++phase[i] == periods[i]) {
          phase[i]=0;
          divider[i]=(divider[i]+1)&255;
          if(divider[i]==targets[test]) {
            divider[i]=0; counter[i]=(counter[i]+1)&15;
          }
        }
        assert(a.timer[i].cycles == (periods[i]-phase[i])%periods[i]);
        assert(a.timer[i].divider == divider[i]);
        assert(a.timer[i].counter == counter[i]);
        if(c%257==0 || c%periods[i]==0) {
          assert(apu_cpuRead(&a,0xfd+i)==counter[i]);
          assert(a.timer[i].counter==0);
          counter[i]=0;
        }
        cases++;
      }
    }
  }
  printf("TIMER_CANDIDATE_WRAP_PASS per_cycle_timer_checks=%u\n",cases);
  return 0;
}
