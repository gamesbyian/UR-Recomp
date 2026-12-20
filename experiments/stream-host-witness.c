
#include <stddef.h>
#define W(c) do { if (!(c)) { fprintf(stderr,"HOST_STREAM_FAIL line=%d %s\n",__LINE__,#c); exit(97); } } while(0)
static void witness_write(const char *path,const void *bytes,size_t size) {
  FILE *f=fopen(path,"wb"); W(f); W(fwrite(bytes,1,size,f)==size); W(!fclose(f));
}
static void *witness_read(const char *path,size_t *size) {
  FILE *f=fopen(path,"rb"); W(f); W(!fseek(f,0,SEEK_END));
  long n=ftell(f); W(n>0); W(!fseek(f,0,SEEK_SET));
  void *b=malloc(n); W(b); W(fread(b,1,n,f)==(size_t)n); W(!fclose(f));
  *size=n; return b;
}
#ifdef UR_STREAM_WITNESS
static uint8 *witness_save(size_t *size) {
  *size=RtlSaveSnapshotToMemory(NULL,0); W(*size>0);
  uint8 *b=malloc(*size); W(b); W(RtlSaveSnapshotToMemory(b,*size)==*size); return b;
}
static size_t witness_dsp_offset(void) {
  return sizeof(uint32)*2+sizeof(Cpu)-offsetof(Cpu,a)+offsetof(Apu,pad)+6-offsetof(Apu,ram)+offsetof(Dsp,channel)-offsetof(Dsp,ram);
}
static void witness_migrated(void) {
  Dsp *d=g_snes->apu->dsp;
  for (int i=0;i<8;++i) W(!d->channel[i].konDelay && !d->channel[i].brrByte && !d->channel[i].brrPos);
}
enum { TICKS=64, CORE_BYTES=offsetof(Dsp,sampleBuffer)-offsetof(Dsp,ram) };
typedef struct WitnessTicks { uint8 state[TICKS][CORE_BYTES]; int16_t pcm[TICKS][2]; uint8 aram[65536]; } WitnessTicks;
static void witness_ticks(WitnessTicks *w) {
  Dsp *d=g_snes->apu->dsp;
  for(int i=0;i<TICKS;++i){
    dsp_trimSamples(d,0); dsp_cycle(d);
    W(dsp_available(d)==1); dsp_peek(d,0,&w->pcm[i][0],&w->pcm[i][1]);
    memcpy(w->state[i],&d->ram,CORE_BYTES);
  }
  memcpy(w->aram,d->apu_ram,sizeof w->aram);
}
static void witness_equal(const WitnessTicks *a,const WitnessTicks *b) {
  W(!memcmp(a->state,b->state,sizeof a->state));
  W(!memcmp(a->pcm,b->pcm,sizeof a->pcm));
  W(!memcmp(a->aram,b->aram,sizeof a->aram));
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
  if (!old || !current || !badpath) return;
#ifndef UR_STREAM_WITNESS
  W(RtlSaveSnapshot(old)); fprintf(stderr,"HOST_STREAM_ACTUAL_V10_SAVED\n"); exit(0);
#else
  const char *identity=g_rtl_game_info->snapshot_guard_identity();
  W(identity && !strcmp(identity,"ur-usa-native-exec-v2"));
  size_t n,payload_size; uint8 *legacy=witness_read(old,&n);
  const void *payload=NULL; W(snes_snapshot_guard_open(legacy,n,identity,&payload,&payload_size));
  uint32 version; memcpy(&version,(const uint8*)payload+4,4); W(version==10);
  W(RtlLoadSnapshot(old)); witness_migrated();
  W(RtlLoadSnapshotFromMemory(legacy,n)); witness_migrated();
  size_t off=SNES_SNAPSHOT_GUARD_PREFIX+witness_dsp_offset();
  for(int i=0;i<8;++i){
    uint8 *v=legacy+off+i*sizeof(DspChannel);
    v[offsetof(DspChannel,konDelay)]=0xf1; v[offsetof(DspChannel,brrByte)]=0xf3; v[offsetof(DspChannel,brrPos)]=0xf5;
  }
  W(snes_snapshot_guard_finish(legacy,n,payload_size,identity)==n);
  W(RtlLoadSnapshotFromMemory(legacy,n)); witness_migrated();
  witness_write(badpath,legacy,n); W(RtlLoadSnapshot(badpath)); witness_migrated(); free(legacy);
  fprintf(stderr,"HOST_STREAM_V10_ACTUAL_FILE_MEMORY_POISON_PASS\n");
  Dsp *d=g_snes->apu->dsp;
  d->channel[0].keyOn=true; d->channel[0].keyOff=false;
  for(int i=0;i<4 && !d->channel[0].konDelay;++i) dsp_cycle(d);
  W(d->channel[0].konDelay==5); dsp_cycle(d); dsp_cycle(d);
  W(d->channel[0].konDelay==3 && d->channel[0].brrByte!=0);
  uint8 *mid=witness_save(&n);
  W(snes_snapshot_guard_open(mid,n,identity,&payload,&payload_size));
  memcpy(&version,(const uint8*)payload+4,4); W(version==11);
  W(RtlSaveSnapshot(current));
  size_t bound=RtlRollbackSnapshotBound(); void *rb=malloc(bound); W(rb);
  size_t used=RtlRollbackSaveToMemory(rb,bound); W(used>n && used<=bound);
  WitnessTicks *expected=malloc(sizeof *expected),*observed=malloc(sizeof *observed);
  W(expected && observed); witness_ticks(expected);
  W(RtlLoadSnapshotFromMemory(mid,n)); W(d->channel[0].konDelay==3); witness_ticks(observed); witness_equal(expected,observed);
  W(RtlLoadSnapshot(current)); W(d->channel[0].konDelay==3); witness_ticks(observed); witness_equal(expected,observed);
  uint64_t gen=RtlStateGeneration(); DspOutputRing *ring=malloc(sizeof *ring),*ring2=malloc(sizeof *ring2);
  W(ring && ring2); dsp_output_ring_save(d,ring);
  W(RtlRollbackLoadFromMemory(rb,used)); W(gen==RtlStateGeneration());
  dsp_output_ring_save(d,ring2); W(!memcmp(ring,ring2,sizeof *ring));
  W(d->channel[0].konDelay==3); witness_ticks(observed); witness_equal(expected,observed);
  fprintf(stderr,"HOST_STREAM_V11_FILE_MEMORY_ROLLBACK_PASS ticks=%d\n",TICKS);
  uint8 *bad=malloc(n); W(bad);
  const size_t fields[]={offsetof(DspChannel,konDelay),offsetof(DspChannel,brrByte),offsetof(DspChannel,brrPos)};
  for(int i=0;i<3;++i){
    memcpy(bad,mid,n); bad[off+fields[i]]=255;
    W(snes_snapshot_guard_finish(bad,n,payload_size,identity)==n);
    witness_reject(bad,n,badpath);
  }
  fprintf(stderr,"HOST_STREAM_GUARDED_REJECT_UNCHANGED_PASS controls=6\n");
  free(mid);free(bad);free(rb);free(expected);free(observed);free(ring);free(ring2);
  exit(0);
#endif
}
