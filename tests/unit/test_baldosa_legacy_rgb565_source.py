"""Compile the exact old and patched renderer pixel functions and the vendored
reference's RGB565 macros, brightness table and additive math implementation.
No copyrighted reference code is copied to runtime or committed test fixtures.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from baldosa_legacy_rgb565_patch import patch, git_blob, HELPER

def checked(path, expected):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if git_blob(data) != expected:
        raise ValueError(f"reference pin changed: {path.name}")
    return data.decode()

def fn(source, name):
    start = source.index("static void ppu_render_pixel(Ppu *ppu, int x, int y) {")
    end = source.index("\nstatic int ppu_resolve_pixel(", start)
    return source[start:end].replace("ppu_render_pixel(", name+"(", 1)

STUB = """
#include <cassert>
#include <cstdio>
#include <cstring>
using uint8 = unsigned char;
using uint16 = unsigned short;
#define alwaysinline inline
#define PIXEL_FORMAT RGB565
#include "pixform.h"
struct Ppu {
  unsigned br=15, mode=1, clip=0, prevent=0, enable=0;
  bool forced=false, window=false, sub=false, half=false, subtract=false, pseudo=false, direct=false;
  int main=0, second=0, mainc=0, subc=0, fixed=0;
  int renderPitch=4, extraLeftRight=0;
  uint8 renderBuffer[4]={};
};
#define PPU_brightness(p) ((p)->br)
#define PPU_forcedBlank(p) ((p)->forced)
#define PPU_clipMode(p) ((p)->clip)
#define PPU_preventMathMode(p) ((p)->prevent)
#define PPU_mathEnabled(p) ((p)->enable)
#define PPU_addSubscreen(p) ((p)->sub)
#define PPU_halfColor(p) ((p)->half)
#define PPU_subtractColor(p) ((p)->subtract)
#define PPU_pseudoHires(p) ((p)->pseudo)
#define PPU_directColor(p) ((p)->direct)
#define PPU_mode(p) ((p)->mode)
#define PPU_fixedColorR(p) ((p)->fixed & 31)
#define PPU_fixedColorG(p) (((p)->fixed >> 5) & 31)
#define PPU_fixedColorB(p) (((p)->fixed >> 10) & 31)
static bool ppu_window_contains(Ppu *p, int, int) { return p->window; }
static int ppu_resolve_pixel(Ppu *p, int, int, bool sub, int *r, int *g, int *b) {
  unsigned c = sub ? p->subc : p->mainc;
  *r = c & 31; *g = (c >> 5) & 31; *b = (c >> 10) & 31;
  return sub ? p->second : p->main;
}
uint8 brightness_cap[64];
struct { const uint8 *XB; } IPPU;
struct { unsigned Brightness; } PPU;
struct { bool ClipColors; uint16 FixedColour; } GFX;
"""
TEST = r"""
static unsigned ref_pack(unsigned c, unsigned br) {
  return BUILD_PIXEL(mul_brightness[br][c&31],mul_brightness[br][(c>>5)&31],
                     mul_brightness[br][(c>>10)&31]);
}
static unsigned decode(unsigned p) {
  unsigned r=p>>11, g=(p>>5)&63, b=p&31;
  return ((r*8+r/4)<<16)|((g*4+g/16)<<8)|(b*8+b/4);
}
static unsigned output(const Ppu &p) {
  assert(p.renderBuffer[3]==0);
  return (p.renderBuffer[2]<<16)|(p.renderBuffer[1]<<8)|p.renderBuffer[0];
}
static void check(Ppu p, unsigned expected) {
  candidate(&p,0,1);
  assert(output(p)==expected);
}
static void unchanged(Ppu p) {
  Ppu q=p;
  original(&p,0,1); candidate(&q,0,1);
  assert(!memcmp(p.renderBuffer,q.renderBuffer,4));
}
int main() {
  unsigned positives=0, negatives=0, divergences=0, half_divergences=0;
  for (unsigned br=0;br<16;br++) {
    PPU.Brightness=br; reference_cap();
    for (unsigned x=0;x<32;x++) for (unsigned y=0;y<32;y++) {
      Ppu p;
      p.br=br;
      p.mainc=x|(((x+y)&31)<<5)|((31-y)<<10);
      p.fixed=y|(((31-x)&31)<<5)|(((x+2*y)&31)<<10);
      p.subc=p.fixed ^ 0x7fff;
      unsigned a=ref_pack(p.mainc,br), b=ref_pack(p.fixed,br), c=ref_pack(p.subc,br);
      check(p,decode(a)); positives++;
      Ppu old=p; original(&old,0,1);
      divergences += output(old)!=decode(a);
      p.enable=1;
      check(p,decode(COLOR_ADD_BRIGHTNESS::fn(a,b))); positives++;
      p.sub=true;
      check(p,decode(COLOR_ADD_BRIGHTNESS::fn(a,c))); positives++;
      p.second=5;
      check(p,decode(COLOR_ADD_BRIGHTNESS::fn(a,b))); positives++;
      p.clip=3;
      check(p,decode(COLOR_ADD_BRIGHTNESS::fn(0,b))); positives++;
      p.prevent=3;
      check(p,0); positives++;
      p.clip=0; p.prevent=0; p.second=0;
      p.half=true;
      GFX.FixedColour=b; GFX.ClipColors=false;
      p.sub=false;
      unsigned fixed_half=MATHF1_2<COLOR_ADD>::Calc(a,c,0);
      check(p,decode(fixed_half)); positives++;
      Ppu prior=p; original(&prior,0,1);
      half_divergences += output(prior)!=decode(fixed_half);
      p.sub=true;
      check(p,decode(MATHS1_2<COLOR_ADD_BRIGHTNESS>::Calc(a,c,0x20))); positives++;
      p.second=5;
      check(p,decode(MATHS1_2<COLOR_ADD_BRIGHTNESS>::Calc(a,c,0))); positives++;
      p.second=0; p.clip=3; GFX.ClipColors=true;
      check(p,decode(MATHS1_2<COLOR_ADD_BRIGHTNESS>::Calc(0,c,0x20))); positives++;
      p.sub=false;
      check(p,decode(MATHF1_2<COLOR_ADD>::Calc(0,c,0))); positives++;
      p.clip=1; p.window=false;
      check(p,decode(MATHF1_2<COLOR_ADD>::Calc(0,c,0))); positives++;
      p.window=true;
      GFX.ClipColors=false;
      check(p,decode(fixed_half)); positives++;
      p.clip=2;
      GFX.ClipColors=true;
      check(p,decode(MATHF1_2<COLOR_ADD>::Calc(0,c,0))); positives++;
      p.clip=0; p.prevent=3;
      check(p,decode(a)); positives++;
      p.prevent=0; p.enable=0;
      check(p,decode(a)); positives++;
      p.enable=1; p.sub=true; p.window=false;
      for (int k=0;k<6;k++) {
        Ppu q=p;
        switch(k) {
          case 0: q.forced=true; break;
          case 1: q.subtract=true; break;
          case 2: q.pseudo=true; break;
          case 3: q.mode=5; break;
          case 4: q.mode=6; break;
          case 5: q.direct=true; break;
        }
        unchanged(q); negatives++;
      }
    }
  }
  assert(divergences>0 && half_divergences>0);
  printf("%u old half-path negative controls\n",half_divergences);
  printf("%u source-oracle cases; %u unchanged exclusion cases; %u old-path negatives\n",
         positives,negatives,divergences);
}
"""
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("native",type=Path)
    parser.add_argument("reference",type=Path)
    args=parser.parse_args()
    raw=args.native.read_bytes().replace(b"\r\n",b"\n").decode()
    modified=patch(raw)
    for bad in (raw+"\n",modified):
        try:
            patch(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("drift or double application accepted")
    globals_=checked(args.reference/"globals.cpp","104c0c28945a625daabc237323ac15f949f074f6")
    gfx=checked(args.reference/"gfx.h","af9ea81639c18b0831244bec12a50daa4669b899")
    ppu=checked(args.reference/"ppu.cpp","52eb63469a41d9f71068eb9535166c9494ceb74f")
    checked(args.reference/"pixform.h","bfb05fa34f310497d4d0bac8d1a71c3bb88a7bd4")
    tile=checked(args.reference/"tileimpl.h","8b06235456065eb69122327c56bf51c413442b34")
    blend=tile[tile.index("template<class Op>\n\tstruct REGMATH"):tile.index("typedef MATHS1_2<COLOR_ADD_BRIGHTNESS>")]
    blend="\n".join(line for line in blend.splitlines() if "typedef " not in line)+"\n"
    i=globals_.index("uint8 mul_brightness[16][32] =")
    table=globals_[i:globals_.index("};",i)+2]
    math=gfx[gfx.index("struct COLOR_ADD\n"):gfx.index("struct COLOR_SUB\n")]
    i=ppu.index("void S9xFixColourBrightness (void)")
    cap=ppu[i:ppu.index("for (int i = 0; i < 256; i++)",i)].replace("S9xFixColourBrightness (void)","reference_cap()")+"}\n"
    with tempfile.TemporaryDirectory() as td:
        src=Path(td)/"test.cpp"; exe=Path(td)/"test"
        src.write_text(STUB+table+math+cap+blend+HELPER+fn(raw,"original")+fn(modified,"candidate")+TEST)
        subprocess.run(["c++","-std=c++17","-O2","-fsanitize=undefined","-fno-sanitize-recover=all","-I",str(args.reference.resolve()),str(src),"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
if __name__=="__main__":
    main()
