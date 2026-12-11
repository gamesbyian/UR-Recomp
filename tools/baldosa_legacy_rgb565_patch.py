"""Scoped legacy low-resolution RGB565 presentation, pinned native source.

Match the selected Snes9x reference's host presentation arithmetic only.
Keep forced blank, subtractive, direct colour and hires untouched.
No hardware-accuracy or event-acceptance claim.
"""
import argparse
import hashlib
from pathlib import Path

PIN = "3959f52df12b9d687e201ed8f16dedaad05f95e6"
DECL = "static void ppu_render_pixel(Ppu *ppu, int x, int y);"
MARK = "    if (mathEnabled) {"
HELPER = """
static unsigned ur_rgb565_channel(unsigned a, unsigned b, unsigned brightness,
                                  bool math) {
  unsigned v = (a * brightness + 7u) / 15u;
  if (math) {
    v += (b * brightness + 7u) / 15u;
    unsigned cap = (31u * brightness + 7u) / 15u;
    if (v > cap) v = cap;
  }
  return v;
}
static unsigned ur_rgb565_half(unsigned a, unsigned b, unsigned brightness,
                               bool green) {
  a = (a * brightness + 7u) / 15u;
  b = (b * brightness + 7u) / 15u;
  if (green) {
    a = (a << 1) | (a >> 4);
    b = (b << 1) | (b >> 4);
  }
  unsigned v = (a + b) >> 1;
  return green ? ((v << 2) | (v >> 4)) : ((v << 3) | (v >> 2));
}
static unsigned ur_rgb565_expand5(unsigned v) { return (v << 3) | (v >> 2); }
static unsigned ur_rgb565_expand_green(unsigned v) {
  unsigned g = (v << 1) | (v >> 4);
  return (g << 2) | (g >> 4);
}
"""
TREAT = """
    /* Native low-resolution presentation: match the pinned RGB565 oracle
     * for scoped additive colour math, including packed half-add. */
    if (!PPU_subtractColor(ppu) && !PPU_pseudoHires(ppu) &&
        !PPU_directColor(ppu) && PPU_mode(ppu) != 5 && PPU_mode(ppu) != 6) {
      bool sub = PPU_addSubscreen(ppu) && secondLayer != 5;
      unsigned br = PPU_brightness(ppu);
      /* The pinned reference disables half-add when main colour is clipped
       * or a selected subscreen resolves to backdrop (fixed-colour fallback). */
      bool clipped = PPU_clipMode(ppu) == 3 ||
          (PPU_clipMode(ppu) == 2 && colorWindowState) ||
          (PPU_clipMode(ppu) == 1 && !colorWindowState);
      if (mathEnabled && PPU_halfColor(ppu) && !clipped &&
          (sub || !PPU_addSubscreen(ppu))) {
        uint8 *out = &ppu->renderBuffer[(y - 1) * ppu->renderPitch + (x + ppu->extraLeftRight) * 4];
        out[0] = ur_rgb565_half(b, sub ? b2 : PPU_fixedColorB(ppu), br, false);
        out[1] = ur_rgb565_half(g, sub ? g2 : PPU_fixedColorG(ppu), br, true);
        out[2] = ur_rgb565_half(r, sub ? r2 : PPU_fixedColorR(ppu), br, false);
        out[3] = 0;
        return;
      }
      unsigned red = ur_rgb565_channel(r, sub ? r2 : PPU_fixedColorR(ppu), br, mathEnabled);
      unsigned green = ur_rgb565_channel(g, sub ? g2 : PPU_fixedColorG(ppu), br, mathEnabled);
      unsigned blue = ur_rgb565_channel(b, sub ? b2 : PPU_fixedColorB(ppu), br, mathEnabled);
      uint8 *out = &ppu->renderBuffer[(y - 1) * ppu->renderPitch + (x + ppu->extraLeftRight) * 4];
      out[0] = ur_rgb565_expand5(blue);
      out[1] = ur_rgb565_expand_green(green);
      out[2] = ur_rgb565_expand5(red);
      out[3] = 0;
      return;
    }
"""
def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()

def patch(source):
    if git_blob(source.encode()) != PIN:
        raise ValueError("legacy renderer pin changed; requalification required")
    if source.count(DECL) != 1 or source.count(MARK) != 1:
        raise ValueError("legacy renderer anchor drift")
    return source.replace(DECL, HELPER + "\n" + DECL, 1).replace(MARK, TREAT + MARK, 1)

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    args = p.parse_args()
    data = args.source.read_bytes().replace(b"\r\n", b"\n")
    args.source.write_bytes(patch(data.decode()).encode())
