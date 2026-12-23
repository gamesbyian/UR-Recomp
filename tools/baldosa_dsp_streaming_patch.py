"""Source-pinned DSP streaming KON/BRR repair.

The incremental decoder and shadow transforms are derived from the actual
bounded source comparisons 50583843925, 50589152239, 50593917063 and
50599740642. No full waveform, guest or release acceptance is implied.
Apply after signed-mixer/poll transforms, and after persistent/rollback
execution-state transforms for the host version change.
"""
import argparse
from pathlib import Path
from baldosa_dsp_signed_mix_patch import once, git_blob

class p:
    once = staticmethod(once)
    git_blob = staticmethod(git_blob)

def patch_dsp(patched, header, shadow, shadow_h):
    if git_blob(header.encode()) != "5088a31fdb237ecc6b30d7c3131efa5be6d96876":
        raise ValueError("DSP header source pin mismatch")
    candidate_header=p.once(header,"  bool pitchModulation;\n","  bool pitchModulation;\n  uint8_t konDelay; // former padding\n")
    candidate_header=p.once(candidate_header,"  uint8_t srcn;\n","  uint8_t srcn;\n  uint8_t brrByte; // 0 = legacy block representation; 1,3,5,7 = stream\n")
    candidate_header=p.once(candidate_header,"  uint8_t previousFlags; // from last sample\n","  uint8_t previousFlags; // from last sample\n  uint8_t brrPos; // physical 12-sample ring position\n")
    candidate=p.once(patched,"    dsp->channel[i].pitchModulation = false;",
    "    dsp->channel[i].pitchModulation = false;\n    dsp->channel[i].konDelay = dsp->channel[i].brrByte = dsp->channel[i].brrPos = 0;")
    # Reuse native gain stage implementation, not reference code in candidate.
    start=patched.index("  bool releasing = dsp->channel[ch].adsrState == 4;")
    end=patched.index("  // set outputs",start)
    gain=patched[start:end]
    stream=r'''
/* Streaming representation: first 12 samples are the physical
 * ring; first seven are mirrored into slots 12..18 for native interpolation.
 * Old states use the untouched block path until the next accepted KON. */
static void ur_stream_decode(Dsp *dsp,int ch,uint8_t header) {
  DspChannel *v=&dsp->channel[ch];
  int shift=header>>4, filter=(header>>2)&3;
  for(int i=0;i<4;i++) {
    unsigned b=dsp->apu_ram[(uint16_t)(v->decodeOffset+v->brrByte+i/2)];
    int s=(i&1)?(b&15):(b>>4);
    if(s>=8)s-=16;
    if(shift<=12)s=(s*(1<<shift))>>1;
    else s &= ~0x7ff;
    int pos=(v->brrPos+i)%12;
    int old=v->decodeBuffer[(pos+11)%12], older=v->decodeBuffer[(pos+10)%12];
    switch(filter) {
      case 1:s+=old+(-old>>4);break;
      case 2:s+=2*old+((3*-old)>>5)-older+(older>>4);break;
      case 3:s+=2*old+((13*-old)>>6)-older+((3*older)>>4);break;
    }
    s=s<-32768?-32768:s>32767?32767:s;
    s=(int16_t)((s&0x7fff)<<1)>>1;
    v->decodeBuffer[pos]=s;
    if(pos<7)v->decodeBuffer[pos+12]=s;
  }
  v->brrPos=(v->brrPos+4)%12;
  v->brrByte+=2;
  if(v->brrByte==9){
    v->decodeOffset+=9;
    if(header&1){
      uint16_t pointer=dsp->dirPage+4*v->srcn+2;
      v->decodeOffset=dsp->apu_ram[pointer]|(dsp->apu_ram[(uint16_t)(pointer+1)]<<8);
      dsp->ram[0x7c]|=1<<ch;
    }
    v->brrByte=1;
  }
}
static void ur_stream_cycle(Dsp *dsp,int ch) {
  DspChannel *v=&dsp->channel[ch];
  int pitch=v->pitch;
  if(ch>0&&v->pitchModulation)
    pitch+=((dsp->channel[ch-1].sampleOut>>4)*pitch)>>10;
  uint8_t header=v->brrByte?dsp->apu_ram[v->decodeOffset]:0;
  if(v->konDelay){
    if(v->konDelay==5){
      uint16_t pointer=dsp->dirPage+4*v->srcn;
      v->decodeOffset=dsp->apu_ram[pointer]|(dsp->apu_ram[(uint16_t)(pointer+1)]<<8);
      if(!v->brrByte)memset(v->decodeBuffer,0,sizeof(v->decodeBuffer));
      v->brrByte=1;v->brrPos=0;header=0;
    }
    v->gain=0;pitch=0;
    v->pitchCounter=(--v->konDelay&3)?0x4000:0;
  }
  int index=(v->pitchCounter>>12)+(v->brrByte?v->brrPos:0);
  int16_t sample=v->useNoise?dsp->noiseSample:dsp_getSample(dsp,ch,index,(v->pitchCounter>>4)&255);
  sample=(sample*v->gain)>>11;
  dsp->ram[(ch<<4)|8]=v->gain>>4;
  if(dsp->reset||(header&3)==1){v->adsrState=4;v->gain=0;}
  bool accepted=dsp->evenCycle&&v->keyOn;
  if(dsp->evenCycle&&v->keyOff)v->adsrState=4;
  if(accepted){v->keyOn=false;v->konDelay=5;v->adsrState=0;}
  if(!v->konDelay){
''' + gain + r'''
  }
  if(v->brrByte&&v->pitchCounter>=0x4000)ur_stream_decode(dsp,ch,header);
  if(v->brrByte){
    int next=(v->pitchCounter&0x3fff)+pitch;
    v->pitchCounter=next>0x7fff?0x7fff:next;
  }
  if(accepted)dsp->ram[0x7c]&=(uint8_t)~(1u<<ch);
  dsp->ram[(ch<<4)|9]=sample>>7;
  v->sampleOut=sample;
}
'''
    candidate=p.once(candidate,"static void dsp_cycleChannel(Dsp* dsp, int ch) {\n",stream+"\nstatic void dsp_cycleChannel(Dsp* dsp, int ch) {\n  if(dsp->channel[ch].brrByte || dsp->channel[ch].konDelay || (dsp->evenCycle && dsp->channel[ch].keyOn)) { ur_stream_cycle(dsp,ch); return; }\n")
    
    candidate=p.once(candidate,"void dsp_saveload(Dsp *dsp, SaveLoadInfo *sli) {\n  sli->func(sli, &dsp->ram, sizeof(Dsp) - offsetof(Dsp, ram));\n}",
    """extern uint32_t snes_saveload_get_version(void);
void dsp_saveload(Dsp *dsp, SaveLoadInfo *sli) {
  sli->func(sli, &dsp->ram, sizeof(Dsp) - offsetof(Dsp, ram));
  if (snes_saveload_get_version() < 11) {
    for (int ch=0; ch<8; ++ch) {
      dsp->channel[ch].konDelay=0;
      dsp->channel[ch].brrByte=0;
      dsp->channel[ch].brrPos=0;
    }
  }
}""")
    # Adapt the real shadow consumers and retain incremental BRR forensics.
    if p.git_blob(shadow.encode())!="8830db085ce115dcbd842ec0535110e4992273f7":
        raise ValueError("DSP shadow source pin mismatch")
    shadow_h=p.once(shadow_h,"  int enabled;","  int enabled;\n  float stream_voice[8]; // transient pre-envelope-update dry voice")
    decl=r'''
void dsp_shadow_capture_voice(DspShadow* sh, Dsp* dsp, int ch,
                              int sampleNum, int offset, int sample);
void dsp_shadow_verify_brr_range(const uint8_t* aram, uint16_t blockStart,
    uint8_t header, int first, int count, int oldSeed, int olderSeed,
    const int16_t* canonOut);
'''
    shadow_h=p.once(shadow_h,"void dsp_shadow_free(DspShadow* sh);","void dsp_shadow_free(DspShadow* sh);\n"+decl)
    shadow=p.once(shadow,"    float s;\n    if (c->useNoise)", """    if (c->brrByte || c->konDelay) {
      float voice = sh->stream_voice[ch];
      dryL += voice * ((float)c->volumeL / 64.0f);
      dryR += voice * ((float)c->volumeR / 64.0f);
      continue;
    }
    float s;
    if (c->useNoise)""")
    shadow=p.once(shadow,"    if (c->useNoise || c->gain == 0) continue;",
        "    if (c->brrByte || c->konDelay || c->useNoise || c->gain == 0) continue;")
    capture=r'''
/* Streaming V3 emits before envelope and V4 decode/advance. Capture the
 * actual interpolation window while it exists; no serialized shadow state. */
void dsp_shadow_capture_voice(DspShadow* sh, Dsp* dsp, int ch,
                              int sampleNum, int offset, int sample) {
  DspChannel* c=&dsp->channel[ch];
  float s=(float)dsp->noiseSample;
  if (!c->useNoise) {
    const int16_t* buf=&c->decodeBuffer[sampleNum];
    s=cubic((float)buf[1],(float)buf[2],(float)buf[3],(float)buf[3],
            (float)offset/256.0f)*0.5f;
#if SNESRECOMP_DSP_FORENSICS
    if (c->gain)
      audio_trace_on_faithful_div((double)(sample-ref_gauss(c->decodeBuffer,sampleNum,offset))/32768.0);
#else
    (void)sample;
#endif
  }
  sh->stream_voice[ch]=s*((float)c->gain/2048.0f);
}
'''
    shadow=p.once(shadow,"// Faithful BRR reference",capture+"\n// Faithful BRR reference")
    # Reuse the independent existing full-scale decoder, retaining block offsets
    # and passing the header actually read by the streaming engine.
    sig="""void dsp_shadow_verify_brr(const uint8_t* aram, uint16_t blockStart,
                           int oldSeed, int olderSeed, const int16_t* canonOut16) {"""
    new_sig="""void dsp_shadow_verify_brr_range(const uint8_t* aram, uint16_t blockStart,
    uint8_t header, int first, int count, int oldSeed, int olderSeed,
    const int16_t* canonOut) {"""
    assert shadow.count(sig)==2
    shadow=shadow.replace(sig,new_sig)
    shadow=p.once(shadow,"  int header = aram[blockStart];\n","")
    shadow=p.once(shadow,"  for (int i = 0; i < 16; i++) {","  for (int i = first; i < first+count; i++) {")
    shadow=p.once(shadow,"(int)canonOut16[i] * 2","(int)canonOut[i-first] * 2")
    shadow=p.once(shadow,"  (void)aram; (void)blockStart; (void)oldSeed; (void)olderSeed; (void)canonOut16;",
      "  (void)aram; (void)blockStart; (void)header; (void)first; (void)count;\n  (void)oldSeed; (void)olderSeed; (void)canonOut;")
    shadow=p.once(shadow,"// Faithful echo-FIR reference",sig+r'''
  dsp_shadow_verify_brr_range(aram,blockStart,aram[blockStart],0,16,
                             oldSeed,olderSeed,canonOut16);
}
// Faithful echo-FIR reference''')
    candidate=p.once(candidate,"  int shift=header>>4, filter=(header>>2)&3;",
    """#if SNESRECOMP_DSP_FORENSICS
  int oldSeed=v->decodeBuffer[(v->brrPos+11)%12];
  int olderSeed=v->decodeBuffer[(v->brrPos+10)%12];
#endif
  int shift=header>>4, filter=(header>>2)&3;""")
    candidate=p.once(candidate,"  v->brrPos=(v->brrPos+4)%12;",
    """#if SNESRECOMP_DSP_FORENSICS
  dsp_shadow_verify_brr_range(dsp->apu_ram,v->decodeOffset,header,
      2*(v->brrByte-1),4,oldSeed,olderSeed,&v->decodeBuffer[v->brrPos]);
#endif
  v->brrPos=(v->brrPos+4)%12;""")
    candidate=p.once(candidate,"  sample=(sample*v->gain)>>11;",
    """  if(dsp->shadow)
    dsp_shadow_capture_voice((DspShadow*)dsp->shadow,dsp,ch,index,
                             (v->pitchCounter>>4)&255,sample);
  sample=(sample*v->gain)>>11;""")
    
    candidate=p.once(candidate, "extern uint32_t snes_saveload_get_version(void);", DSP_PREFLIGHT + "\nextern uint32_t snes_saveload_get_version(void);")
    candidate_header=p.once(candidate_header, "void dsp_saveload(Dsp *dsp, SaveLoadInfo *sli);",
        "bool dsp_snapshot_preflight(const void *data, size_t size, uint32_t version);\nvoid dsp_saveload(Dsp *dsp, SaveLoadInfo *sli);")
    # Direct GAIN has rate 31. Hardware compares decay against the GAIN
    # register's upper bits (not ADSR2); preserve stage for a later ADSR switch.
    # Apply to both streaming and historical block paths (run 50765112036).
    direct = "  if(doingDirectGain) dsp->channel[ch].gain = dsp->channel[ch].gainValue;"
    fixed = """  if(doingDirectGain) {
    dsp->channel[ch].gain = dsp->channel[ch].gainValue;
    if(dsp->channel[ch].adsrState == 1 &&
       (dsp->channel[ch].gain >> 8) == (dsp->channel[ch].gainValue >> 9))
      dsp->channel[ch].adsrState = 2;
  }"""
    if candidate.count(direct) != 2:
        raise ValueError("Direct GAIN source anchor mismatch")
    candidate = candidate.replace(direct, fixed)
    # Shared envelope calculation verified in experiment 50818078877.
    # Keep the native rate counters; stage and tentative bend state progress
    # independently of the committed gain. RTLS 13 records the bend predicate.
    candidate_header=p.once(candidate_header,"  bool echoEnable;\n","  bool echoEnable;\n  uint8_t envelopeBend; // 0/1 known, 2 historical unknown\n")
    candidate=p.once(candidate,"    dsp->channel[i].gain = 0;","    dsp->channel[i].gain = 0;\n    dsp->channel[i].envelopeBend = 0;")
    candidate=p.once(candidate,"    v->gain=0;pitch=0;","    v->gain=0;v->envelopeBend=0;pitch=0;")
    candidate=p.once(candidate,"static void dsp_handleGain(Dsp* dsp, int ch, bool liveGain);","static void dsp_handleGain(Dsp* dsp, int ch);")
    for _ in range(2):
     start=candidate.index("  bool releasing = dsp->channel[ch].adsrState == 4;")
     end=candidate.index("\n  }",candidate.index("  if(doingDirectGain) {",start))+len("\n  }")
     candidate=candidate[:start]+"  dsp_handleGain(dsp,ch);"+candidate[end:]
    start=candidate.index("static void dsp_handleGain(Dsp* dsp, int ch, bool liveGain) {")
    end=candidate.index("\nint16_t dsp_getSample",start)
    candidate=candidate[:start]+r'''
static void dsp_handleGain(Dsp* dsp,int ch) {
  DspChannel *v=&dsp->channel[ch];
  int next=v->gain;
  if(v->adsrState==4){
    v->gain=next<8?0:next-8;
    return;
  }
  int reg=dsp->ram[ch*16+(v->useGain?7:6)];
  uint16_t rate=0;
  bool direct=v->useGain&&v->directGain;
  if(v->useGain){
    rate=v->adsrRates[3];
    if(direct)next=v->gainValue;
    else switch(v->gainMode){
      case 0:next-=32;break;
      case 1:next-=(next+255)/256;break;
      case 2:next+=32;break;
      case 3:next+=((v->envelopeBend==2?v->gain>=0x600:v->envelopeBend==1)?8:32);break;
    }
  }else{
    int stage=v->adsrState>2?2:v->adsrState;
    rate=v->adsrRates[stage];
    if(stage==0)next+=rate==1?1024:32;
    else next-=(next+255)/256;
  }
  bool fire=direct;
  if(!direct&&rate){
    if(++v->rateCounter>=rate){v->rateCounter=0;fire=true;}
  }
  if(v->adsrState==1 && next>=0 && next/256==reg/32)v->adsrState=2;
  v->envelopeBend=(next<0||next>=0x600)?1:0;
  if(next<0||next>0x7ff){
    if(v->adsrState==0)v->adsrState=1;
    next=next<0?0:0x7ff;
  }
  if(fire)v->gain=next;
}
'''+candidate[end:]
    candidate=p.once(candidate,"  if (snes_saveload_get_version() < 11) {","  if (snes_saveload_get_version() < 13) {\n    // Old snapshots cannot recover the preceding tentative envelope.\n    for(int ch=0;ch<8;++ch) dsp->channel[ch].envelopeBend=2;\n  }\n  if (snes_saveload_get_version() < 11) {")
    # Full grouped cycle comparisons: 50876281801 and 50886466259.
    source,header=candidate,candidate_header
    # Grouped native V3 traversal corresponds to reference phase30..29.
    # Retire the independent noise countdown; its slot holds the shared epoch.
    hdr=p.once(header,"  uint16_t noiseCounter;","  uint16_t sharedRateCounter; // 30720: historical unknown")
    s=p.once(source,"  dsp->noiseCounter = 0;\n  dsp->echoWrites","  dsp->sharedRateCounter = 0;\n  dsp->echoWrites")
    s=p.once(s,"void dsp_cycle(Dsp* dsp) {",r"""
/* Existing native period table; hardware phase offsets per SNESdev
 * DSP envelopes. Rate zero never fires. */
static bool ur_rate_fires(const Dsp *dsp,unsigned index) {
  if(!index)return false;
  unsigned offset=index>=30?0:index%3==2?1040:index%3==0?536:0;
  return ((unsigned)dsp->sharedRateCounter+offset)%rateValues[index]==0;
}
void dsp_cycle(Dsp* dsp) {
  if(dsp->sharedRateCounter>=30720)dsp->sharedRateCounter=0;
  dsp->sharedRateCounter=dsp->sharedRateCounter?dsp->sharedRateCounter-1:30719;
  dsp_handleNoise(dsp);""")
    s=p.once(s,"  dsp_handleNoise(dsp);\n  // Write into the output ring.","  // Write into the output ring.")
    s=p.once(s,"""  bool fire=direct;
  if(!direct&&rate){
    if(++v->rateCounter>=rate){v->rateCounter=0;fire=true;}
  }""","""  unsigned index;
  if(v->useGain)index=direct?31:(reg&31);
  else if(v->adsrState==0)index=(dsp->ram[ch*16+5]&15)*2+1;
  else if(v->adsrState==1)index=((dsp->ram[ch*16+5]>>4)&7)*2+16;
  else index=reg&31;
  bool fire=ur_rate_fires(dsp,index);""")
    a=s.index("static void dsp_handleNoise(Dsp* dsp) {")
    b=s.index("\nuint8_t dsp_read",a)
    s=s[:a]+r"""static void dsp_handleNoise(Dsp* dsp) {
  if(ur_rate_fires(dsp,dsp->ram[0x6c]&31)){
    unsigned n=(uint16_t)dsp->noiseSample&0x7fff;
    n=(n>>1)|(((n^(n>>1))&1)<<14);
    dsp->noiseSample=(int16_t)(n<<1)>>1;
  }
}
"""+s[b:]
    s=p.once(s,"  if (snes_saveload_get_version() < 13) {","  if (snes_saveload_get_version() < 14) dsp->sharedRateCounter=30720;\n  if (snes_saveload_get_version() < 13) {")
    s=p.once(s,"  const uint8_t *p=(const uint8_t*)data+offsetof(Dsp,channel)-offsetof(Dsp,ram);",r"""  if(version>=14){
    uint16_t epoch;
    memcpy(&epoch,(const uint8_t*)data+offsetof(Dsp,sharedRateCounter)-offsetof(Dsp,ram),sizeof(epoch));
    if(epoch>30720)return false;
  }
  const uint8_t *p=(const uint8_t*)data+offsetof(Dsp,channel)-offsetof(Dsp,ram);""")
    assert "noiseCounter" not in s
    return s,hdr,shadow,shadow_h

DSP_PREFLIGHT=r'''
/* Streaming bytes were padding in RTLS v10; envelopeBend in v12.
 * Their positions, and the
 * serialized region size, are part of the versioned compatibility contract. */
_Static_assert(sizeof(DspChannel)==86 && offsetof(DspChannel,konDelay)==5 &&
    offsetof(DspChannel,brrByte)==45 && offsetof(DspChannel,brrPos)==49 &&
    offsetof(DspChannel,envelopeBend)==85,
    "DSP streaming state ABI changed");
_Static_assert(sizeof(Dsp)-offsetof(Dsp,ram)==33664, "DSP snapshot ABI changed");
bool dsp_snapshot_preflight(const void *data, size_t size, uint32_t version) {
  if (!data || size < sizeof(Dsp)-offsetof(Dsp,ram)) return false;
  const uint8_t *p=(const uint8_t*)data+offsetof(Dsp,channel)-offsetof(Dsp,ram);
  for (int ch=0;ch<8;++ch) {
    DspChannel v;
    memcpy(&v,p+ch*sizeof(v),sizeof(v));
    if (version>=13 && v.envelopeBend>2) return false;
    if (v.konDelay>5) return false;
    if (!v.brrByte) {
      if (v.brrPos || (v.konDelay && v.konDelay!=5)) return false;
      continue;
    }
    if (v.brrByte>7 || !(v.brrByte&1) ||
        (v.brrPos!=0 && v.brrPos!=4 && v.brrPos!=8) ||
        v.pitchCounter>0x7fff) return false;
    for (int i=0;i<7;++i)
      if (v.decodeBuffer[i]!=v.decodeBuffer[i+12]) return false;
  }
  return true;
}
'''

HOST_PREFLIGHT=r'''
/* The guest stream begins with the RTLS header, cpu_saveload's raw range,
 * then apu_saveload's RAM range and DSP blob. These offsets are computed
 * from the very same native ABI used by the actual serializers. */
static bool RtlApuTimerSnapshotPreflight(const void *data, size_t size) {
  const size_t offset=sizeof(uint32)*2 + sizeof(Cpu)-offsetof(Cpu,a);
  if (!data || size<offset) return false;
  return apu_timer_snapshot_preflight((const uint8*)data+offset,size-offset);
}
static bool RtlDspSnapshotPreflight(const void *data, size_t size, uint32_t version) {
  const size_t offset=sizeof(uint32)*2 +
      sizeof(Cpu)-offsetof(Cpu,a) +
      offsetof(Apu,pad)+6-offsetof(Apu,ram);
  if (!data || size<offset) return false;
  return dsp_snapshot_preflight((const uint8*)data+offset,size-offset,version);
}
'''

def patch_apu(apu, header):
    """Correct the reload pulse and preserve historical next-pulse distance.

    Run 50718530368 compared actual compiled APU continuation across every
    phase, target and enable mask. The serialized byte layout is unchanged.
    """
    if git_blob(apu.encode()) != "d3b14790708d775bf89103adf332f5b3ff1b6d28":
        raise ValueError("APU timer source pin mismatch")
    if git_blob(header.encode()) != "d70f92ec75c1bfccdf2d5df8e3e665647ae51553":
        raise ValueError("APU header source pin mismatch")
    apu=once(apu,"""    if(apu->timer[i].cycles == 0) {
      apu->timer[i].cycles = i == 2 ? 16 : 128;
      if(apu->timer[i].enabled) {""","""    if(apu->timer[i].cycles == 0) {
      apu->timer[i].cycles = i == 2 ? 16 : 128;
    }
    if(--apu->timer[i].cycles == 0) {
      if(apu->timer[i].enabled) {""")
    apu=once(apu,"    apu->timer[i].cycles--;\n  }","  }")
    apu=once(apu,"  sli->func(sli, apu->ram, offsetof(Apu, pad) + 6 - offsetof(Apu, ram));",
        """  sli->func(sli, apu->ram, offsetof(Apu, pad) + 6 - offsetof(Apu, ram));
  /* Historical reload-pulse states have their next pulse in c+1 cycles.
   * Translate the phase, not the already-observed divider or counter. */
  if(snes_saveload_get_version()<12) {
    for(int i=0;i<3;i++) {
      unsigned period=i==2 ? 16 : 128;
      if(apu->timer[i].cycles<period)
        apu->timer[i].cycles=(apu->timer[i].cycles+1)%period;
    }
  }""")
    apu=once(apu,"void apu_saveload(Apu *apu, SaveLoadInfo *sli) {",
        """/* Validate timer countdown coordinates before the raw load callback. */
bool apu_timer_snapshot_preflight(const void *data, size_t size) {
  if (!data || size < offsetof(Apu,pad)+6- offsetof(Apu,ram)) return false;
  const uint8_t *p=(const uint8_t*)data+offsetof(Apu,timer)-offsetof(Apu,ram);
  for (int i=0;i<3;i++) {
    if (p[i*sizeof(Timer)+offsetof(Timer,cycles)] >= (i==2?16:128))
      return false;
  }
  return true;
}
void apu_saveload(Apu *apu, SaveLoadInfo *sli) {""")
    header=once(header,"void apu_saveload(Apu *apu, SaveLoadInfo *sli);",
        "bool apu_timer_snapshot_preflight(const void *data, size_t size);\nvoid apu_saveload(Apu *apu, SaveLoadInfo *sli);")
    return apu,header


def patch_host(common, snes, game):
    # Must follow the pinned rollback and title execution transforms.
    if "RTL_RB_CLOCK_MAGIC" not in common or "GameSnapshotPreflight" not in game:
        raise ValueError("apply rollback and persistent execution patches first")
    if common.count("snes_saveload_set_version(hdr[1]);")!=2 or common.count("snes_saveload_set_version(RTL_SAV_VERSION);")!=3:
        raise ValueError("RTLS version flow drift")
    common=once(common,"#define RTL_SAV_VERSION 10u /* RDNMI pending latch; v9 added Super FX state. */",
        "#define RTL_SAV_VERSION 14u /* DSP shared rate epoch; v13 tentative bend predicate. */")
    # Unguarded v10+ disk saves also require the memory loader preflight
    # before any guest byte is changed.
    common=once(common,"  if (guarded || (g_rtl_game_info &&",
        """  uint32 probe_header[2]={0,0};
  if (probed==sizeof(probe_header)) memcpy(probe_header,probe,sizeof(probe_header));
  bool phase_version=probe_header[0]==RTL_SAV_MAGIC && probe_header[1]>=10;
  if (guarded || phase_version || (g_rtl_game_info &&""")
    common=once(common,"bool RtlLoadSnapshotFromMemory(const void *data, size_t size) {",
        HOST_PREFLIGHT+"\nbool RtlLoadSnapshotFromMemory(const void *data, size_t size) {")
    common=once(common,"  if (g_rtl_game_info && g_rtl_game_info->snapshot_preflight &&\n      !g_rtl_game_info->snapshot_preflight(data,size)) return false;",
        "  if (hdr[1]>=10 && !RtlApuTimerSnapshotPreflight(data,size)) return false;\n"
        "  if (hdr[1]>=11 && !RtlDspSnapshotPreflight(data,size,hdr[1])) return false;\n"
        "  if (g_rtl_game_info && g_rtl_game_info->snapshot_preflight &&\n      !g_rtl_game_info->snapshot_preflight(data,size)) return false;")
    snes=once(snes,"s_saveload_version = 10;","s_saveload_version = 14;")
    snes=once(snes,"version ? version : 10;","version ? version : 14;")
    # v10-v13 guarded snapshots have the identical byte layout. Preserve
    # version-specific migrations; historical bend and rate epoch may be unknown.
    game=once(game,"if (stored_version!=version) return false;",
        "if (stored_version!=version && !(version==14 && stored_version>=10 && stored_version<=13)) return false;")
    common=patch_rollback_audio_delivery(common)
    return common,snes,game


def patch_rollback_audio_delivery(common):
    """Keep the live consumer queue and delivery phase across a rollback.

    Run 51052913647 reproduced a complete duplicate of every authoritative
    frame at either unlocked edge of the old capture/load/restore sequence.
    The frozen DSP serialization includes the ring. Preserve it inside the
    memory loader's existing critical section, even on a failed guest read.
    Persistent loads retain their existing queue and delivery reset contract.
    """
    common=once(common,"bool RtlLoadSnapshotFromMemory(const void *data, size_t size) {",
        "static bool rtl_load_snapshot_from_memory(const void *data, size_t size, bool rollback) {")
    common=once(common,"  RtlApuLock();\n  snes_saveload_set_version(hdr[1]);\n  snes_saveload(g_snes, &memory.base);",
        """  DspOutputRing live_ring;
  RtlApuLock();
  if (rollback) dsp_output_ring_save(g_snes->apu->dsp, &live_ring);
  snes_saveload_set_version(hdr[1]);
  snes_saveload(g_snes, &memory.base);""")
    common=once(common,"  if (!memory.error) rtl_reset_audio_delivery();\n  RtlApuUnlock();",
        """  if (rollback) {
    dsp_output_ring_restore(g_snes->apu->dsp, &live_ring);
  } else if (!memory.error) {
    rtl_reset_audio_delivery();
  }
  RtlApuUnlock();""")
    common=once(common,"/* ── Rollback snapshots",
        """bool RtlLoadSnapshotFromMemory(const void *data, size_t size) {
  return rtl_load_snapshot_from_memory(data, size, false);
}

/* ── Rollback snapshots""")
    common=once(common,"  RtlRollbackClockTail tail;\n  DspOutputRing ring;",
        "  RtlRollbackClockTail tail;")
    common=once(common,"""  /* The audio output ring belongs to the live consumer, not to the tick we
   * are rewinding to. Lift it out around the guest blob. */
  RtlApuLock();
  dsp_output_ring_save(g_snes->apu->dsp, &ring);
  RtlApuUnlock();

""","")
    common=once(common,"    ok = RtlLoadSnapshotFromMemory(data, guest);",
        "    ok = rtl_load_snapshot_from_memory(data, guest, true);")
    common=once(common,"  RtlApuLock();\n  dsp_output_ring_restore(g_snes->apu->dsp, &ring);",
        "  RtlApuLock();")
    return common


def patch_runahead_output(dsp, header, runahead):
    """Keep speculative DSP progression, but never publish its host PCM.

    Zoo run 51006930388 reproduced future audio consumption under the native
    APU mutex before cursor rewind. The DSP producer is the guest thread;
    scope suppression to that thread and runahead only, not netplay replay.
    No guest fields, save ABI, or authoritative ring operations change.
    """
    if git_blob(runahead.encode()) != "e00739bb99b6e412496e39587e6bddfdf64835d6":
        raise ValueError("runahead source pin mismatch")
    dsp=once(dsp,"void dsp_cycle(Dsp* dsp) {",r"""/* Host-only producer policy, not part of the DSP snapshot. */
static _Thread_local bool ur_dsp_runahead_output_suppressed;
void dsp_set_runahead_output_suppressed(bool suppress) {
  ur_dsp_runahead_output_suppressed = suppress;
}
void dsp_cycle(Dsp* dsp) {""")
    dsp=once(dsp,"  int dropped = fill >= DSP_SAMPLE_RING;\n  if (!dropped) {",
        "  bool suppress = ur_dsp_runahead_output_suppressed;\n"
        "  int dropped = !suppress && fill >= DSP_SAMPLE_RING;\n"
        "  if (!suppress && !dropped) {")
    dsp=once(dsp,"  audio_trace_on_sample((int16_t)totalL, (int16_t)totalR, dropped,",
        "  if (!suppress)\n    audio_trace_on_sample((int16_t)totalL, (int16_t)totalR, dropped,")
    header=once(header,"void dsp_cycle(Dsp* dsp);",
        "void dsp_cycle(Dsp* dsp);\nvoid dsp_set_runahead_output_suppressed(bool suppress);")
    runahead=once(runahead,'#include "snes/snes.h"',
        '#include "snes/snes.h"\n#include "snes/dsp.h"')
    runahead=once(runahead,"    RtlSetSpeculativeFrame(true);",
        "    dsp_set_runahead_output_suppressed(true);\n    RtlSetSpeculativeFrame(true);")
    runahead=once(runahead,"    RtlSetSpeculativeFrame(false);",
        "    RtlSetSpeculativeFrame(false);\n    dsp_set_runahead_output_suppressed(false);")
    runahead=once(runahead,"    /* Audio produced by speculation is thrown away; frame 0 already produced",
        "    /* Speculative DSP cycles do not publish audio; frame 0 already produced")
    return dsp,header,runahead

def patch_spc_div(source):
    """Correct DIV YA,X, including overflow and zero divisor.

    Exhaustive actual-opcode evidence: run 51251690996. All 16,777,216
    input tuples match the pinned reference after this arithmetic change.
    Bounded Zoo reachability run 51267191080 found no affected operands;
    no claim of a measured gameplay or PCM improvement. No cycle or ABI change.
    """
    if git_blob(source.encode()) != "3013d7b9a31dbfa1886aeb30f523c046a44b7dd7":
        raise ValueError("SPC DIV source pin mismatch")
    return once(source,'''    case 0x9e: { // div imp
      // TODO: proper division algorithm
      uint16_t value = spc->a | (spc->y << 8);
      int result = 0xffff;
      int mod = spc->a;
      if(spc->x != 0) {
        result = value / spc->x;
        mod = value % spc->x;
      }
      spc->v = result > 0xff;
      spc->h = (spc->x & 0xf) <= (spc->y & 0xf);
      spc->a = result;
      spc->y = mod;
      spc_setZN(spc, spc->a);
      break;
    }
''','''    case 0x9e: { // div imp
      uint16_t dividend = spc->a | (spc->y << 8);
      unsigned divisor = spc->x;
      unsigned high = spc->y;
      spc->v = high >= divisor;
      spc->h = (high & 15) >= (divisor & 15);
      if (high < 2 * divisor) {
        spc->a = dividend / divisor;
        spc->y = dividend % divisor;
      } else {
        unsigned adjusted = dividend - 512 * divisor;
        spc->a = 255 - adjusted / (256 - divisor);
        spc->y = divisor + adjusted % (256 - divisor);
      }
      spc_setZN(spc, spc->a);
      break;
    }
''')



def patch_spc(source):
    """Preserve direct-page word RMW bus order (low read/write, high read/write).

    The high byte can be MMIO affected by the low write, notably $F2/$F3.
    Keep the existing aggregate instruction duration and state layout.
    """
    candidate = patch_spc_div(source)
    for delta in ("- 1", "+ 1"):
        candidate = once(candidate, f"""      uint16_t value = spc_readWord(spc, low, high) {delta};
      spc->z = value == 0;
      spc->n = value & 0x8000;
      spc_writeWord(spc, low, high, value);""", f"""      int adjusted = (int)spc_read(spc, low) {delta};
      spc_write(spc, low, (uint8_t)adjusted);
      uint16_t value = (uint16_t)((spc_read(spc, high) << 8) + adjusted);
      spc_write(spc, high, value >> 8);
      spc->z = value == 0;
      spc->n = value & 0x8000;""")
    # ADDW starts with carry clear. Only SUBW adds the complement carry.
    # At a low-12-bit sum of $fff, the old +1 falsely set H.
    candidate = once(candidate, """      int result = ya + value;
      spc->v = (ya & 0x8000) == (value & 0x8000) && (value & 0x8000) != (result & 0x8000);
      spc->h = ((ya & 0xfff) + (value & 0xfff) + 1) > 0xfff;""",
        """      int result = ya + value;
      spc->v = (ya & 0x8000) == (value & 0x8000) && (value & 0x8000) != (result & 0x8000);
      spc->h = ((ya & 0xfff) + (value & 0xfff)) > 0xfff;""")
    return candidate


def read(path):
    return path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def apply(game):
    native=game/"snesrecomp/runner/src/snes"
    dsp_paths=[native/name for name in ("dsp.c","dsp.h","dsp_shadow.c","dsp_shadow.h")]
    host_paths=[native.parent/"common_rtl.c",native/"snes.c",game/"src/game_rtl.c"]
    apu_paths=[native/name for name in ("apu.c","apu.h")]
    spc_path=native/"spc.c"
    spc=patch_spc(read(spc_path))
    # Resolve all pinned transformations before writing any files.
    dsp=patch_dsp(*(read(path) for path in dsp_paths))
    runahead_path=native.parent/"snes_runahead.c"
    d,h,ra=patch_runahead_output(dsp[0],dsp[1],read(runahead_path))
    dsp=(d,h,*dsp[2:])
    apu=patch_apu(*(read(path) for path in apu_paths))
    host=patch_host(*(read(path) for path in host_paths))
    for path,content in zip(dsp_paths+apu_paths+host_paths+[runahead_path],dsp+apu+host+(ra,)):
        path.write_bytes(content.encode("utf-8"))
    spc_path.write_bytes(spc.encode("utf-8"))
    print("Applied streaming KON/BRR, shadow, timer wrap, SPC DIV/word RMW, envelope progression, shared rate epoch and RTLS v14 transforms.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game",type=Path,required=True)
    apply(parser.parse_args().game)
