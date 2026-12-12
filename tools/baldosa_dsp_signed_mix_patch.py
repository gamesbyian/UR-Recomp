"""Correct canonical signed DSP mixer terms in the pinned Baldosa runner.

Source qualification: Actions 49020214883, exact d13139823f625a1f19706bdb4c193c6ffa246e58.
The optional enhanced float shadow remains opt-in and unchanged; this is
canonical integer mixing only, not an audio parity or course acceptance claim.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

PIN="17304fd566d23d60ff69a2072eaed9f109f1a1a1"
HELPER=r'''
/* Each signed mixer product is narrowed before the final saturating addition,
 * as in the pinned SPC_DSP echo_output and echo feedback. The only possible
 * positive overflow for signed16 x signed8 is +32768. Avoid implementation-
 * defined signed narrowing and negative right shift in this helper. */
static int ur_dsp_signed_term(int sample, int volume) {
  int p=sample*volume;
  int scaled=p<0 ? -((-p+127)/128) : p/128;
  return scaled>32767 ? scaled-65536 : scaled;
}
'''
OLD_MASTER='''  totalL = (totalL * dsp->masterVolumeL) >> 7;
  totalR = (totalR * dsp->masterVolumeR) >> 7;
  totalL = totalL < -0x8000 ? -0x8000 : (totalL > 0x7fff ? 0x7fff : totalL); // clamp 16-bit
  totalR = totalR < -0x8000 ? -0x8000 : (totalR > 0x7fff ? 0x7fff : totalR); // clamp 16-bit'''
NEW_MASTER='''  totalL = ur_dsp_signed_term(totalL, dsp->masterVolumeL);
  totalR = ur_dsp_signed_term(totalR, dsp->masterVolumeR);'''
def once(s,a,b):
    if s.count(a)!=1: raise ValueError("pinned anchor changed: "+a)
    return s.replace(a,b,1)
def git_blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
def patch(s):
    if git_blob(s.encode())!=PIN: raise ValueError(f"DSP source pin mismatch: expected {PIN}, got {git_blob(s.encode())}")
    s=once(s,"void dsp_cycle(Dsp* dsp) {",HELPER+"\nvoid dsp_cycle(Dsp* dsp) {")
    s=once(s,OLD_MASTER,NEW_MASTER)
    for ch in "LR":
        s=once(s,f"((sum{ch} * dsp->echoVolume{ch}) >> 7)",
               f"ur_dsp_signed_term(sum{ch}, dsp->echoVolume{ch})")
        s=once(s,f"(sum{ch} * dsp->feedbackVolume) >> 7",
               f"ur_dsp_signed_term(sum{ch}, dsp->feedbackVolume)")
    return s

HARNESS=r'''
#include <assert.h>
#include "dsp.h"
static void echo_case(int endpoint, int writes, int candidate) {
  static uint8_t ram[65536];
  Dsp d={0};
  memset(ram,0,sizeof(ram));
  d.apu_ram=ram;
  d.echoWrites=writes;
  d.echoDelay=d.echoRemain=1;
  d.echoVolumeL=d.echoVolumeR=d.feedbackVolume=-128;
  d.firBufferL[1]=d.firBufferR[1]=-16384;
  d.firBufferL[2]=d.firBufferR[2]=endpoint ? -16384 : 0;
  d.firValues[0]=d.firValues[1]=64;
  int l=0,r=0;
  dsp_handleEcho(&d,&l,&r);
  int want=endpoint ? (candidate ? -32768:32767) : 16384;
  assert(l==want && r==want);
  uint16_t expected=writes ? (uint16_t)(want & ~1):0;
  assert((unsigned)(ram[0]+(ram[1]<<8))==expected);
  assert((unsigned)(ram[2]+(ram[3]<<8))==expected);
  assert(d.firBufferIndex==1 && d.echoRemain==1 && d.echoBufferIndex==0);
}
int main(void) {
  Dsp d={0};
  unsigned mismatches=0;
  for(int sample=-32768;sample<=32767;sample++)
    for(int volume=-128;volume<=127;volume++) {
      d.masterVolumeL=d.masterVolumeR=volume;
      int l=sample,r=sample;
      dry(&d,&l,&r);
      int p=sample*volume;
      int scaled=p<0 ? -((-p+127)/128) : p/128;
      int oracle=scaled==32768 ? -32768:scaled;
      assert(l==r);
      if(l!=oracle) {
        mismatches++;
        assert(sample==-32768 && volume==-128 && l==32767);
      }
    }
  assert(mismatches==(CANDIDATE ? 0u:1u));
  echo_case(1,1,CANDIDATE); echo_case(1,0,CANDIDATE);
  echo_case(0,1,CANDIDATE); echo_case(0,0,CANDIDATE);
  printf("candidate=%d signed dry combinations=16777216 mismatches=%u; actual echo function output, feedback RAM, disabled-write and index controls passed\n",CANDIDATE,mismatches);
}
'''
def qualify(source,header_dir,candidate):
    start=source.index("static void dsp_handleEcho(Dsp* dsp, int* outputL, int* outputR) {")
    end=source.index("\nstatic void dsp_cycleChannel(Dsp* dsp, int ch) {",start)
    echo=source[start:end]
    dry=NEW_MASTER if candidate else OLD_MASTER
    assert dry in source
    c="#include <stdint.h>\n#include <stdbool.h>\n#include \"dsp.h\"\n"
    if candidate: c+=HELPER
    c+=echo+"\nstatic void dry(Dsp*dsp,int*l,int*r) {\nint totalL=*l,totalR=*r;\n"+dry+"\n*l=totalL;*r=totalR;\n}\n"
    c+=HARNESS
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        (p/"control.c").write_text(c)
        subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror",
                        "-I",str(header_dir),f"-DCANDIDATE={int(candidate)}",
                        str(p/"control.c"),"-o",str(p/"control")],check=True)
        subprocess.run([str(p/"control")],check=True)

def main(args):
    path=args.game/"snesrecomp/runner/src/snes/dsp.c"
    old=path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    new=patch(old)
    for bad in (new,old+"\n",old.replace(OLD_MASTER,"")):
        try: patch(bad)
        except ValueError: pass
        else: raise AssertionError("wrong source accepted")
    ref=args.reference/"apu/bapu/dsp/SPC_DSP.cpp"
    text=ref.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    if git_blob(text.encode())!="495f4a6dce5c30fbbfd44e22d597df9b6704e702":
        raise ValueError("pinned SPC_DSP source drift")
    for anchor in ("(int16_t) ((m.t_main_out [ch] * (int8_t) REG(mvoll + ch * 0x10)) >> 7)",
                   "(int16_t) ((m.t_echo_in [ch] * (int8_t) REG(evoll + ch * 0x10)) >> 7)",
                   "(int16_t) ((m.t_echo_in [0] * (int8_t) REG(efb)) >> 7)",
                   "(int16_t) ((m.t_echo_in [1] * (int8_t) REG(efb)) >> 7)"):
        if text.count(anchor)!=1: raise ValueError("reference anchor drift")
    if args.qualify:
        qualify(old,path.parent,False)
        qualify(new,path.parent,True)
    if args.apply:
        path.write_bytes(new.encode("utf-8"))
    print("Canonical signed DSP term correction verified; optional shadow unchanged.")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--game",type=Path,required=True)
    p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--qualify",action="store_true")
    args=p.parse_args()
    if not (args.apply or args.qualify): p.error("select --apply or --qualify")
    main(args)
