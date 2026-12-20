#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git init -q "$work/snesrecomp"
git -C "$work/snesrecomp" remote add origin https://github.com/baldosa/snesrecomp.git
git -C "$work/snesrecomp" fetch --depth=1 origin 075fbe4c8e0d97b0013be541795c39cb644a9709
git -C "$work/snesrecomp" checkout -q --detach FETCH_HEAD
test "$(git -C "$work/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 - "$work/snesrecomp/runner/src/snes" "$UR_EXPERIMENT_OUTPUT_DIR" <<'PY'
import hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
sys.path.insert(0,"tools")
import baldosa_dsp_signed_mix_patch as p
import baldosa_dsp_streaming_patch as s
native=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2])
def read(path):return path.read_bytes().replace(b"\r\n",b"\n").decode()
patched=p.patch_kon_koff_poll(p.patch_kon_output(p.patch_endx(p.patch(read(native/"dsp.c")))))
candidate,hdr,shadow,shadow_h=s.patch_dsp(patched,read(native/"dsp.h"),read(native/"dsp_shadow.c"),read(native/"dsp_shadow.h"))
common=read(native.parent/"common_rtl.c")
snes=read(native/"snes.c")
# Deliberately use the pinned common loader and exact title preflight snippet.
# This tests source anchors and isolated native preflight, not a whole title build.
title=Path("tools/baldosa_persistent_execution_patch.py").read_text()
assert "static bool GameSnapshotPreflight" in title
common,snes,title=s.patch_host(common+"\n/* RTL_RB_CLOCK_MAGIC test marker; full rollback transform not applied */\n",snes,title)
assert "hdr[1]>=11 && !RtlDspSnapshotPreflight(data,size)" in common
assert common.index("hdr[1]>=11 && !RtlDspSnapshotPreflight(data,size)") < common.index("  MemorySli memory = {",common.index("bool RtlLoadSnapshotFromMemory"))
assert "stored_version==10" in title
version=snes[snes.index("static uint32_t s_saveload_version = 11;"):snes.index("void snes_saveload(Snes *snes")]
# Compile the actual guard against the actual pinned Cpu/Apu/Dsp headers.
h=r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include "cpu.h"
#include "apu.h"
#include "dsp.c"
typedef uint32_t uint32;
typedef uint8_t uint8;
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
'''+version+s.HOST_PREFLIGHT+r'''
int main(void){
  const size_t offset=8+sizeof(Cpu)-offsetof(Cpu,a)+offsetof(Apu,pad)+6-offsetof(Apu,ram);
  const size_t n=offset+sizeof(Dsp)-offsetof(Dsp,ram);
  uint8_t* bytes=calloc(n+1,1); assert(bytes);
  Dsp d={0}; static uint8_t ram[65536]; d.apu_ram=ram; dsp_reset(&d);
  uint8_t *guest=bytes+1; /* deliberately unaligned */
  #define COPY() memcpy(guest+offset,&d.ram,sizeof(Dsp)-offsetof(Dsp,ram))
  COPY(); assert(RtlDspSnapshotPreflight(guest,n));
  assert(!RtlDspSnapshotPreflight(guest,n-1));
  assert(!RtlDspSnapshotPreflight(guest,offset-1));
  assert(!RtlDspSnapshotPreflight(NULL,n));
  unsigned accepted=0,rejected=0;
  for(int ch=0;ch<8;ch++){
    DspChannel *v=&d.channel[ch];
    for(int byte=0;byte<10;byte++)for(int pos=0;pos<13;pos++)for(int delay=0;delay<7;delay++){
      v->brrByte=byte;v->brrPos=pos;v->konDelay=delay;v->pitchCounter=0x7fff;
      memset(v->decodeBuffer,0,sizeof(v->decodeBuffer)); COPY();
      bool valid=delay<=5 && (byte==0 ? pos==0&&(delay==0||delay==5)
         : byte<=7&&(byte&1)&&(pos==0||pos==4||pos==8));
      assert(RtlDspSnapshotPreflight(guest,n)==valid);
      if(valid)accepted++;else rejected++;
    }
    v->brrByte=1;v->brrPos=0;v->konDelay=0;v->pitchCounter=0x8000;COPY();
    assert(!RtlDspSnapshotPreflight(guest,n));rejected++;
    v->pitchCounter=0;v->decodeBuffer[12]=1;COPY();
    assert(!RtlDspSnapshotPreflight(guest,n));rejected++;
    memset(v,0,sizeof(*v));
  }
  assert(snes_saveload_get_version()==11);
  snes_saveload_set_version(10);assert(snes_saveload_get_version()==10);
  snes_saveload_set_version(0);assert(snes_saveload_get_version()==11);
  printf("guest DSP offset=%zu blob=%zu accepted=%u rejected=%u, unaligned/truncated/null and version controls passed\n",offset,sizeof(Dsp)-offsetof(Dsp,ram),accepted,rejected);
  free(bytes);
}
'''
with tempfile.TemporaryDirectory() as t:
 root=Path(t)
 for name,data in (("dsp.c",candidate),("dsp.h",hdr),("dsp_shadow.c",shadow),("dsp_shadow.h",shadow_h),("test.c",h)):
  (root/name).write_text(data)
 exe=root/"test"
 subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections","-I",str(native),str(root/"test.c"),"-Wl,--gc-sections","-o",str(exe)],check=True)
 result=subprocess.check_output([str(exe)],text=True).strip();print(result)
 (out/"report.json").write_text(json.dumps({"source_sha":os.environ["UR_EXPERIMENT_SOURCE_SHA"],"control":result,"candidate_sha256":hashlib.sha256(candidate.encode()).hexdigest(),"scope":"Actual native ABI types and new preflight, pinned loader anchor and version transform; no full host/rollback or Windows execution."},indent=2)+"\n")
PY
