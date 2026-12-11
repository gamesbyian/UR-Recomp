#!/usr/bin/env python3
"""Experimental Snes9x RGB565 presentation model for the native standard renderer.
Not a hardware colour-math claim. Do not ship without an independent hardware
or equivalent source-of-truth qualification, and cross-course renderer checks.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile

HELPER = r"""
static unsigned ur5(unsigned c, unsigned brightness) {
  return (c * brightness + 7u) / 15u;
}
static unsigned ur6(unsigned c) { return (c << 1) | (c >> 4); }
static unsigned ure5(unsigned c) { return (c << 3) | (c >> 2); }
static unsigned ure6(unsigned c) { return (c << 2) | (c >> 4); }
static unsigned ur_ref_pixel(unsigned colour, unsigned other, unsigned mask,
                             unsigned brightness, int math, int half, int sub) {
  unsigned out = 0;
  for (unsigned c = 0; c < 3; ++c) {
    unsigned a = ur5((colour >> (5*c)) & mask, brightness);
    unsigned b = ur5((other >> (5*c)) & 31u, brightness);
    unsigned q = a, cap = ur5(31, brightness);
    if (math) {
      if (half && c == 1 && !sub) {
        q = (ur6(a) + ur6(b)) / 2u;
        out |= ure6(q) << 8;
        continue;
      }
      if (sub) q = a >= b ? a-b : 0;
      else q = a+b;
      if (half) q /= 2u;
      else if (q > cap) q = cap;
    }
    out |= (c == 1 ? ure6(ur6(q)) : ure5(q)) << (16-8*c);
  }
  return out;
}
"""
OLD_DIRECT = """dst[0] = ppu->brightnessMult[color & clip_color_mask] << 16 |
            ppu->brightnessMult[(color >> 5) & clip_color_mask] << 8 |
            ppu->brightnessMult[(color >> 10) & clip_color_mask];"""
NEW_DIRECT = """dst[0] = ur_ref_pixel(color, 0, clip_color_mask, PPU_brightness(ppu), 0, 0, 0);"""
START = """          uint32 color = PpuPixelColor(ppu,pixel,i), color2;
          uint32 r = color & clip_color_mask;"""
END = """          dst[0] = color_map[b] | color_map[g] << 8 | color_map[r] << 16;"""
NEW_MATH = """          uint32 color = PpuPixelColor(ppu,pixel,i), color2 = fixed_color;
          int math = (math_enabled_cur & (1 << main_layer)) != 0;
          int half = PPU_halfColor(ppu) != 0;
          if (math && (math_enabled_cur & 0x100)) {
            if ((ppu->bgBuffers[1].data[i] & 0xff) != 0)
              color2 = PpuPixelColor(ppu,ppu->bgBuffers[1].data[i],i);
            else half = 0;
          }
          dst[0] = ur_ref_pixel(color, color2, clip_color_mask, PPU_brightness(ppu),
                               math, half, (math_enabled_cur & 0x200) != 0);"""
INSERT = "static bool PpuHdWindowCondition("
# Put helper before the standard renderer via a stable earlier declaration.
ANCHOR = "static void PpuClearOverlayRenderLine("
def patch(source):
    for needle in (OLD_DIRECT, START, END, ANCHOR):
        if source.count(needle) != 1:
            raise ValueError("unknown pinned renderer anchor: " + needle[:60])
    left = source.index(START)
    right = source.index(END, left) + len(END)
    source = source[:left] + NEW_MATH + source[right:]
    source = source.replace(OLD_DIRECT, NEW_DIRECT, 1)
    source = source.replace(ANCHOR, HELPER + "\n" + ANCHOR, 1)
    return source

def selftest():
    # Independent packed RGB565 arithmetic for non-subtractive paths:
    # round five-bit components, BUILD_PIXEL, then original half-add masks.
    test = r"""
#include <assert.h>
#include <stdio.h>
static unsigned ref5(unsigned c, unsigned b) { return (2*c*b+15)/30; }
static unsigned packed(unsigned a, unsigned b, unsigned c) {
  return (a<<11)|(b<<6)|((b&16)<<1)|c;
}
static unsigned unpack(unsigned p) {
  unsigned r=p>>11,g=(p>>5)&63,b=p&31;
  return ((r*8+r/4)<<16)|((g*4+g/16)<<8)|(b*8+b/4);
}
int main(void) {
  unsigned positives=0, negatives=0;
  for(unsigned br=0;br<16;br++) for(unsigned x=0;x<32;x++) for(unsigned y=0;y<32;y++) {
    unsigned a=ref5(x,br), b=ref5(y,br), cap=ref5(31,br);
    unsigned c1=packed(a,a,a),c2=packed(b,b,b);
    unsigned input=x|(x<<5)|(x<<10), other=y|(y<<5)|(y<<10);
    unsigned sum=a+b; if(sum>cap) sum=cap;
    unsigned half=((c1&0xf7de)+(c2&0xf7de))/2+(c1&c2&0x0821);
    assert(ur_ref_pixel(input,other,31,br,0,0,0)==unpack(c1));
    assert(ur_ref_pixel(input,other,31,br,1,0,0)==unpack(packed(sum,sum,sum)));
    assert(ur_ref_pixel(input,other,31,br,1,1,0)==unpack(half));
    assert(ur_ref_pixel(input,other,0,br,0,0,0)==0);
    positives+=4;
    unsigned old=((x<<3)|(x>>2))*br/15;
    if(old!=ure5(a)) {assert((ur_ref_pixel(input,other,31,br,0,0,0)&255)!=old);negatives++;}
  }
  assert(negatives>0);
  printf("%u positive packed-colour cases, %u old-order negative controls passed\n",positives,negatives);
}
"""
    with tempfile.TemporaryDirectory() as td:
        src=Path(td)/"test.c";exe=Path(td)/"test"
        src.write_text(HELPER+test)
        subprocess.run(["cc","-std=c11","-O2","-fsanitize=undefined","-fno-sanitize-recover=all",str(src),"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    try:
        patch("unexpected source")
    except ValueError:
        pass
    else:
        raise AssertionError("unrecognized source accepted")


# Restrict this presentation treatment to the actual legacy low-resolution,
# non-subtractive path. Preserve all other original branches verbatim.
LEGACY_START = "    if (mathEnabled) {"
LEGACY_INSERT = "static void ppu_render_pixel(Ppu *ppu, int x, int y);"
LEGACY_END = "  pixelBuffer[3] = 0;"
LEGACY_TREAT = r"""
    if (!PPU_subtractColor(ppu) && !PPU_pseudoHires(ppu) &&
        PPU_mode(ppu) != 5 && PPU_mode(ppu) != 6) {
      unsigned color = (unsigned)r | ((unsigned)g << 5) | ((unsigned)b << 10);
      bool subscreen = PPU_addSubscreen(ppu) && secondLayer != 5;
      unsigned other = subscreen ?
        ((unsigned)r2 | ((unsigned)g2 << 5) | ((unsigned)b2 << 10)) :
        (PPU_fixedColorR(ppu) | (PPU_fixedColorG(ppu) << 5) | (PPU_fixedColorB(ppu) << 10));
      bool half = PPU_halfColor(ppu) && (secondLayer != 5 || !PPU_addSubscreen(ppu));
      unsigned pixel = ur_ref_pixel(color, other, 31, PPU_brightness(ppu), mathEnabled, half, 0);
      uint8 *out = &ppu->renderBuffer[(y - 1) * ppu->renderPitch + (x + ppu->extraLeftRight) * 4];
      out[0] = pixel; out[1] = pixel >> 8; out[2] = pixel >> 16; out[3] = 0;
      if (x == 0 && y == 1) {
        static unsigned count;
        if (++count <= 10000)
          fprintf(stderr, "UR_LEGACY_RGB565 seq=%u mode=%u brightness=%u main=%d second=%d a=%04x b=%04x math=%d half=%d rgb=%06x\n",
                  count, (unsigned)PPU_mode(ppu), (unsigned)PPU_brightness(ppu),
                  mainLayer, secondLayer, color, other, mathEnabled, half, pixel);
      }
      return;
    }
"""
def patch_legacy(source):
    for needle in (LEGACY_START, LEGACY_INSERT, LEGACY_END):
        if source.count(needle) != 1:
            raise ValueError("unexpected legacy anchor: " + needle)
    return source.replace(LEGACY_INSERT, "#include <stdio.h>\n" + HELPER + "\n" + LEGACY_INSERT, 1).replace(LEGACY_START, LEGACY_TREAT + LEGACY_START, 1)

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--ppu",type=Path)
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--legacy",type=Path)
    args=p.parse_args()
    if args.selftest: selftest()
    if args.legacy:
        args.legacy.write_text(patch_legacy(args.legacy.read_text()))
    if args.ppu:
        before=args.ppu.read_text()
        args.ppu.write_text(patch(before))
