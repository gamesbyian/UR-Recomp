
#include <stddef.h>
#define W(c) do { if (!(c)) { fprintf(stderr,"HOST_STREAM_FAIL line=%d %s\n",__LINE__,#c); exit(97); } } while(0)
static void witness_seed_timers(void) {
  Apu *a=g_snes->apu;
  for(int i=0;i<3;i++){
    a->timer[i].cycles=(i==0?7:i==1?61:3);
    a->timer[i].enabled=true; a->timer[i].target=1;
    a->timer[i].divider=0; a->timer[i].counter=i+2;
  }
}
static void witness_write(const char *path,const void *bytes,size_t size) {
  FILE *f=fopen(path,"wb"); W(f); W(fwrite(bytes,1,size,f)==size); W(!fclose(f));
}
static void *witness_read(const char *path,size_t *size) {
  FILE *f=fopen(path,"rb"); W(f); W(!fseek(f,0,SEEK_END));
  long n=ftell(f); W(n>0); W(!fseek(f,0,SEEK_SET));
  void *b=malloc(n); W(b); W(fread(b,1,n,f)==(size_t)n); W(!fclose(f));
  *size=n; return b;
}
#if defined(UR_LEGACY12) || defined(UR_LEGACY13) || defined(UR_STREAM_WITNESS)
static void witness_seed_bend(void) {
  Dsp *d=g_snes->apu->dsp;
  dsp_reset(d); dsp_write(d,0x6c,0x20); dsp_write(d,0x3d,1);
  dsp_write(d,0,64); dsp_write(d,1,64);
  dsp_write(d,0x0c,127); dsp_write(d,0x1c,127);
  dsp_write(d,5,0); dsp_write(d,7,224);
  DspChannel *v=&d->channel[0];
  v->gain=1520; v->adsrState=2; v->brrByte=1; v->brrPos=0;
  v->decodeOffset=0x2000; d->apu_ram[0x2000]=0x70;
}
#endif
#ifdef UR_STREAM_WITNESS
static uint8 *witness_save(size_t *size) {
  *size=RtlSaveSnapshotToMemory(NULL,0); W(*size>0);
  uint8 *b=malloc(*size); W(b); W(RtlSaveSnapshotToMemory(b,*size)==*size); return b;
}
static size_t witness_dsp_offset(void) {
  return sizeof(uint32)*2+sizeof(Cpu)-offsetof(Cpu,a)+offsetof(Apu,pad)+6-offsetof(Apu,ram)+offsetof(Dsp,channel)-offsetof(Dsp,ram);
}
static size_t witness_timer_offset(void) {
  return sizeof(uint32)*2+sizeof(Cpu)-offsetof(Cpu,a)+offsetof(Apu,timer)-offsetof(Apu,ram);
}
static void witness_phase(const void *payload) {
  const uint8 *p=(const uint8*)payload+witness_timer_offset();
  Apu *a=g_snes->apu;
  for(int i=0;i<3;i++){
    Timer old; memcpy(&old,p+i*sizeof(Timer),sizeof old);
    W(old.cycles==(i==0?7:i==1?61:3));
    W(a->timer[i].cycles==(old.cycles+1)%(i==2?16:128));
    W(a->timer[i].enabled==old.enabled && a->timer[i].target==old.target);
    W(a->timer[i].divider==old.divider && a->timer[i].counter==old.counter);
  }
}
static void witness_unknown(void) {
  Dsp *d=g_snes->apu->dsp;
  for(int i=0;i<8;++i) W(d->channel[i].envelopeBend==2);
  W(d->sharedRateCounter==30720);
}
static void witness_migrated(void) {
  witness_unknown();
  Dsp *d=g_snes->apu->dsp;
  for (int i=0;i<8;++i) W(!d->channel[i].konDelay && !d->channel[i].brrByte && !d->channel[i].brrPos);
}
enum { TICKS=64, CORE_BYTES=offsetof(Dsp,sampleBuffer)-offsetof(Dsp,ram) };
typedef struct WitnessTicks { uint8 state[TICKS][CORE_BYTES]; int16_t pcm[TICKS][2]; uint8 aram[65536]; uint8 timer_state[521][3*sizeof(Timer)]; } WitnessTicks;
static void witness_ticks(WitnessTicks *w) {
  Dsp *d=g_snes->apu->dsp;
  for(int i=0;i<TICKS;++i){
    dsp_trimSamples(d,0); dsp_cycle(d);
    W(dsp_available(d)==1); dsp_peek(d,0,&w->pcm[i][0],&w->pcm[i][1]);
    memcpy(w->state[i],&d->ram,CORE_BYTES);
  }
  memcpy(w->aram,d->apu_ram,sizeof w->aram);
  Apu *a=g_snes->apu;
  for(int i=0;i<521;i++){
    apu_cycle(a);
    memcpy(w->timer_state[i],a->timer,sizeof a->timer);
  }
  W(memcmp(w->timer_state[0],w->timer_state[520],sizeof w->timer_state[0]));
}
static void witness_bend_ticks(WitnessTicks *w) {
  Dsp *d=g_snes->apu->dsp;
  W(d->channel[0].gain==1520 && d->channel[0].envelopeBend==1);
  dsp_write(d,7,255); dsp_cycle(d);
  W(d->channel[0].gain==1528);
  W(d->sharedRateCounter==30719);
  witness_ticks(w);
  int audible=0;
  for(int i=0;i<TICKS;++i) audible|=w->pcm[i][0]!=0 || w->pcm[i][1]!=0;
  W(audible);
}
static void witness_equal(const WitnessTicks *a,const WitnessTicks *b) {
  W(!memcmp(a->state,b->state,sizeof a->state));
  W(!memcmp(a->pcm,b->pcm,sizeof a->pcm));
  W(!memcmp(a->aram,b->aram,sizeof a->aram));
  W(!memcmp(a->timer_state,b->timer_state,sizeof a->timer_state));
}
static void witness_reject(const uint8 *bad,size_t n,const char *path) {
  size_t size,after_size; uint8 *before=witness_save(&size);
  uint64_t gen=RtlStateGeneration();
  W(!RtlLoadSnapshotFromMemory(bad,n)); W(gen==RtlStateGeneration());
  witness_write(path,bad,n); W(!RtlLoadSnapshot(path)); W(gen==RtlStateGeneration());
  uint8 *after=witness_save(&after_size);
  W(size==after_size && !memcmp(before,after,size)); free(before); free(after);
}
#endif
void RtlWitnessStreamingHost(void) {
  const char *old=getenv("UR_WITNESS_OLD"),*current=getenv("UR_WITNESS_NEW"),*badpath=getenv("UR_WITNESS_BAD");
  const char *old11=getenv("UR_WITNESS_OLD11"),*old12=getenv("UR_WITNESS_OLD12"),*old13=getenv("UR_WITNESS_OLD13");
  if (!old || !old11 || !old12 || !old13 || !current || !badpath) return;
#ifndef UR_STREAM_WITNESS
  witness_seed_timers();
#ifdef UR_LEGACY11
  Dsp *d=g_snes->apu->dsp;
  d->channel[0].keyOn=true; d->channel[0].keyOff=false;
  for(int i=0;i<4 && !d->channel[0].konDelay;++i) dsp_cycle(d);
  W(d->channel[0].konDelay==5); dsp_cycle(d); dsp_cycle(d);
  W(d->channel[0].konDelay==3 && d->channel[0].brrByte!=0);
  W(RtlSaveSnapshot(old11)); fprintf(stderr,"HOST_STREAM_ACTUAL_V11_SAVED\n"); exit(0);
#elif defined(UR_LEGACY13)
  witness_seed_bend();
  dsp_cycle(g_snes->apu->dsp);
  W(g_snes->apu->dsp->channel[0].envelopeBend==1);
  g_snes->apu->dsp->noiseCounter=17;
  W(RtlSaveSnapshot(old13)); fprintf(stderr,"HOST_EPOCH_ACTUAL_V13_SAVED\n"); exit(0);
#elif defined(UR_LEGACY12)
  witness_seed_bend();
  W(RtlSaveSnapshot(old12)); fprintf(stderr,"HOST_BEND_ACTUAL_V12_SAVED\n"); exit(0);
#else
  W(RtlSaveSnapshot(old)); fprintf(stderr,"HOST_STREAM_ACTUAL_V10_SAVED\n"); exit(0);
#endif
#else
  const char *identity=g_rtl_game_info->snapshot_guard_identity();
  W(identity && !strcmp(identity,"ur-usa-native-exec-v2"));
  size_t n,payload_size; uint8 *legacy=witness_read(old,&n);
  const void *payload=NULL; W(snes_snapshot_guard_open(legacy,n,identity,&payload,&payload_size));
  uint32 version; memcpy(&version,(const uint8*)payload+4,4); W(version==10);
  W(RtlLoadSnapshot(old)); witness_migrated(); witness_phase(payload);
  W(RtlLoadSnapshotFromMemory(legacy,n)); witness_migrated(); witness_phase(payload);
  size_t off=SNES_SNAPSHOT_GUARD_PREFIX+witness_dsp_offset();
  for(int i=0;i<8;++i){
    uint8 *v=legacy+off+i*sizeof(DspChannel);
    v[offsetof(DspChannel,konDelay)]=0xf1; v[offsetof(DspChannel,brrByte)]=0xf3; v[offsetof(DspChannel,brrPos)]=0xf5;
  }
  W(snes_snapshot_guard_finish(legacy,n,payload_size,identity)==n);
  W(RtlLoadSnapshotFromMemory(legacy,n)); witness_migrated();
  witness_write(badpath,legacy,n); W(RtlLoadSnapshot(badpath)); witness_migrated(); witness_phase(payload);
  size_t toff=SNES_SNAPSHOT_GUARD_PREFIX+witness_timer_offset();
  uint8 *legacy_bad=malloc(n); W(legacy_bad);
  for(int i=0;i<3;i++){
    memcpy(legacy_bad,legacy,n);
    legacy_bad[toff+i*sizeof(Timer)+offsetof(Timer,cycles)]=(i==2?16:128);
    W(snes_snapshot_guard_finish(legacy_bad,n,payload_size,identity)==n);
    witness_reject(legacy_bad,n,badpath);
  }
  free(legacy_bad); free(legacy);
  fprintf(stderr,"HOST_STREAM_V10_ACTUAL_FILE_MEMORY_POISON_PASS\n");
  Dsp *d=g_snes->apu->dsp;
  uint8 *v11=witness_read(old11,&n);
  W(snes_snapshot_guard_open(v11,n,identity,&payload,&payload_size));
  memcpy(&version,(const uint8*)payload+4,4); W(version==11);
  W(RtlLoadSnapshot(old11)); witness_phase(payload); witness_unknown();
  W(d->channel[0].konDelay==3 && d->channel[0].brrByte!=0);
  W(RtlLoadSnapshotFromMemory(v11,n)); witness_phase(payload); witness_unknown();
  W(d->channel[0].konDelay==3 && d->channel[0].brrByte!=0);
  uint8 *v11bad=malloc(n); W(v11bad);
  for(int i=0;i<3;i++){
    memcpy(v11bad,v11,n);
    v11bad[toff+i*sizeof(Timer)+offsetof(Timer,cycles)]=(i==2?16:128);
    W(snes_snapshot_guard_finish(v11bad,n,payload_size,identity)==n);
    witness_reject(v11bad,n,badpath);
  }
  free(v11bad); free(v11);
  fprintf(stderr,"HOST_TIMER_V11_ACTUAL_FILE_MEMORY_PASS\n");
  uint8 *v12=witness_read(old12,&n);
  W(snes_snapshot_guard_open(v12,n,identity,&payload,&payload_size));
  memcpy(&version,(const uint8*)payload+4,4); W(version==12);
  W(RtlLoadSnapshot(old12)); witness_unknown();
  W(d->channel[0].gain==1520 && d->channel[0].brrByte==1);
  for(int i=0;i<3;i++) W(g_snes->apu->timer[i].cycles==(i==0?7:i==1?61:3));
  for(int i=0;i<8;++i) v12[off+i*sizeof(DspChannel)+offsetof(DspChannel,envelopeBend)]=255;
  W(snes_snapshot_guard_finish(v12,n,payload_size,identity)==n);
  W(RtlLoadSnapshotFromMemory(v12,n)); witness_unknown();
  witness_write(badpath,v12,n); W(RtlLoadSnapshot(badpath)); witness_unknown();
  free(v12);
  fprintf(stderr,"HOST_BEND_V12_FILE_MEMORY_POISON_PASS\n");
  size_t unknown_size; uint8 *unknown=witness_save(&unknown_size);
  dsp_write(d,7,255); dsp_cycle(d); W(d->channel[0].gain==1552);
  W(RtlLoadSnapshotFromMemory(unknown,unknown_size)); witness_unknown();
  dsp_write(d,7,255); dsp_cycle(d); W(d->channel[0].gain==1552); free(unknown);
  fprintf(stderr,"HOST_BEND_V14_UNKNOWN_ROUNDTRIP_PASS\n");
  uint8 *v13=witness_read(old13,&n);
  W(snes_snapshot_guard_open(v13,n,identity,&payload,&payload_size));
  memcpy(&version,(const uint8*)payload+4,4); W(version==13);
  const size_t eoff=off+offsetof(Dsp,sharedRateCounter)-offsetof(Dsp,channel);
  W(RtlLoadSnapshot(old13));
  W(d->sharedRateCounter==30720 && d->channel[0].envelopeBend==1);
  uint16_t poison=65535; memcpy(v13+eoff,&poison,2);
  W(snes_snapshot_guard_finish(v13,n,payload_size,identity)==n);
  W(RtlLoadSnapshotFromMemory(v13,n));
  W(d->sharedRateCounter==30720 && d->channel[0].envelopeBend==1);
  witness_write(badpath,v13,n); W(RtlLoadSnapshot(badpath));
  W(d->sharedRateCounter==30720 && d->channel[0].envelopeBend==1);
  free(v13);
  fprintf(stderr,"HOST_EPOCH_V13_FILE_MEMORY_POISON_PASS\n");
  size_t un; uint8 *u=witness_save(&un);
  W(RtlSaveSnapshot(current));
  size_t ub=RtlRollbackSnapshotBound(); void *urb=malloc(ub); W(urb);
  size_t uu=RtlRollbackSaveToMemory(urb,ub); W(uu>un && uu<=ub);
  WitnessTicks *ue=malloc(sizeof *ue),*uo=malloc(sizeof *uo); W(ue && uo);
  dsp_write(d,0x6c,0x3f); witness_ticks(ue);
  uint16_t final_epoch; memcpy(&final_epoch,ue->state[TICKS-1]+offsetof(Dsp,sharedRateCounter)-offsetof(Dsp,ram),2);
  W(final_epoch==30720-TICKS);
  W(RtlLoadSnapshotFromMemory(u,un)); W(d->sharedRateCounter==30720);
  dsp_write(d,0x6c,0x3f); witness_ticks(uo); witness_equal(ue,uo);
  W(RtlLoadSnapshot(current)); W(d->sharedRateCounter==30720);
  dsp_write(d,0x6c,0x3f); witness_ticks(uo); witness_equal(ue,uo);
  uint64_t ug=RtlStateGeneration();
  W(RtlRollbackLoadFromMemory(urb,uu)); W(ug==RtlStateGeneration());
  W(d->sharedRateCounter==30720);
  dsp_write(d,0x6c,0x3f); witness_ticks(uo); witness_equal(ue,uo);
  free(u);free(urb);free(ue);free(uo);
  fprintf(stderr,"HOST_EPOCH_V14_UNKNOWN_FILE_MEMORY_ROLLBACK_PASS\n");
  witness_seed_timers(); witness_seed_bend();
  dsp_write(d,0x6c,0x3f); d->sharedRateCounter=1;
  dsp_cycle(d); W(d->sharedRateCounter==0);
  W(d->channel[0].gain==1520 && d->channel[0].envelopeBend==1);
  uint8 *mid=witness_save(&n);
  W(snes_snapshot_guard_open(mid,n,identity,&payload,&payload_size));
  memcpy(&version,(const uint8*)payload+4,4); W(version==14);
  W(RtlSaveSnapshot(current));
  size_t bound=RtlRollbackSnapshotBound(); void *rb=malloc(bound); W(rb);
  size_t used=RtlRollbackSaveToMemory(rb,bound); W(used>n && used<=bound);
  WitnessTicks *expected=malloc(sizeof *expected),*observed=malloc(sizeof *observed);
  W(expected && observed); witness_bend_ticks(expected);
  W(RtlLoadSnapshotFromMemory(mid,n)); witness_bend_ticks(observed); witness_equal(expected,observed);
  W(RtlLoadSnapshot(current)); witness_bend_ticks(observed); witness_equal(expected,observed);
  uint64_t gen=RtlStateGeneration(); DspOutputRing *ring=malloc(sizeof *ring),*ring2=malloc(sizeof *ring2);
  W(ring && ring2); dsp_output_ring_save(d,ring);
  W(RtlRollbackLoadFromMemory(rb,used)); W(gen==RtlStateGeneration());
  dsp_output_ring_save(d,ring2); W(!memcmp(ring,ring2,sizeof *ring));
  witness_bend_ticks(observed); witness_equal(expected,observed);
  fprintf(stderr,"HOST_BEND_V14_FILE_MEMORY_ROLLBACK_PASS ticks=%d\n",TICKS+1);
  uint8 *bad=malloc(n); W(bad);
  const size_t fields[]={offsetof(DspChannel,konDelay),offsetof(DspChannel,brrByte),offsetof(DspChannel,brrPos)};
  for(int i=0;i<3;++i){
    memcpy(bad,mid,n); bad[off+fields[i]]=255;
    W(snes_snapshot_guard_finish(bad,n,payload_size,identity)==n);
    witness_reject(bad,n,badpath);
  }
  for(int i=0;i<3;i++){
    memcpy(bad,mid,n);
    bad[toff+i*sizeof(Timer)+offsetof(Timer,cycles)]=(i==2?16:128);
    W(snes_snapshot_guard_finish(bad,n,payload_size,identity)==n);
    witness_reject(bad,n,badpath);
  }
  for(int i=0;i<8;i++){
    memcpy(bad,mid,n);
    bad[off+i*sizeof(DspChannel)+offsetof(DspChannel,envelopeBend)]=255;
    W(snes_snapshot_guard_finish(bad,n,payload_size,identity)==n);
    witness_reject(bad,n,badpath);
  }
  for(int i=0;i<2;++i){
    uint16_t invalid=i?65535:30721;
    memcpy(bad,mid,n); memcpy(bad+eoff,&invalid,2);
    W(snes_snapshot_guard_finish(bad,n,payload_size,identity)==n);
    witness_reject(bad,n,badpath);
  }
  fprintf(stderr,"HOST_STREAM_GUARDED_REJECT_UNCHANGED_PASS controls=44\n");
  free(mid);free(bad);free(rb);free(expected);free(observed);free(ring);free(ring2);
  exit(0);
#endif
}
