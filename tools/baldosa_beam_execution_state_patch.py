#!/usr/bin/env python3
"""Pinned beam-driver execution-position hooks, private rollback only."""
import argparse
import hashlib
from pathlib import Path

def git_blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("expected one pinned anchor: " + old[:80])
    return text.replace(old, new, 1)

OLD = """  /* Hardware's V=0 init also performs each channel's first transfer before
   * any visible pixel. */
  dma_primeHdmaFirstLine(g_snes->dma);"""
NEW = """  /* V=0 HBlank performs the first consuming transfer before visible line 1.
   * Keep the HBlank after line 224: the pinned reference transfers at V<=224. */
  dma_doHdma(g_snes->dma);"""

def patch_hdma_first_slot(src):
    if src.count(OLD) != 1 or src.count("    dma_doHdma(g_snes->dma);") != 1:
        raise ValueError("unexpected beam source")
    return src.replace(OLD, NEW, 1)


def patch_vblank_replay(src):
    return replace_once(src,
        "  ppu_rasterRenderBegin(g_ppu);\n  dma_initHdma(g_snes->dma);",
        """  ppu_rasterRenderBegin(g_ppu);
  /* Replay the preceding vblank before the first consuming HDMA slot.
   * Leave line zero's own journal entries in the existing line loop. */
  ppu_rasterApplyLine(g_ppu, 261);
  uint8_t vblank_hdmaen;
  if (ppu_rasterTakeHdmaen(&vblank_hdmaen))
    dma_startDma(g_snes->dma, vblank_hdmaen, true);
  dma_initHdma(g_snes->dma);""")


def patch(game):
    paths = [game / "snesrecomp/runner/src/beam_frame_driver.c",
             game / "snesrecomp/runner/src/beam_frame_driver.h", game / "src/game_rtl.c"]
    pins = ["769bd864cf08ed1d1b652b6d5d548b87b256a236",
            "af05cdeec81391760ab7931d2260c80045004f37",
            "1b004262376dd9908d77a3e020cbea9a251d3a28"]
    data = [p.read_bytes().replace(b"\r\n", b"\n") for p in paths]
    for p, raw, pin in zip(paths, data, pins):
        if git_blob(raw) != pin:
            raise ValueError("source pin mismatch: " + str(p))
    c, h, g = [raw.decode() for raw in data]
    c = patch_vblank_replay(patch_hdma_first_slot(c))
    c = replace_once(c, '#include <stdint.h>', '#include <stdint.h>\n#include <stddef.h>')
    c += r'''
/* Explicit private snapshot bytes. No ABI padding, pointer, or persistent RTLS
 * format change. Validate the complete payload before touching live state. */
size_t snes_beam_frame_driver_exec_bound(void) { return 5u; }

size_t snes_beam_frame_driver_exec_save(void *out, size_t capacity) {
  if (!out || capacity < 5u) return 0;
  uint8_t *b = out;
  b[0] = 1u;
  b[1] = (uint8_t)s_resume_pc;
  b[2] = (uint8_t)(s_resume_pc >> 8);
  b[3] = (uint8_t)(s_resume_pc >> 16);
  b[4] = s_wai_halted ? 1u : 0u;
  return 5u;
}

int snes_beam_frame_driver_exec_load(const void *in, size_t size) {
  if (!in || size != 5u) return 0;
  const uint8_t *b = in;
  if (b[0] != 1u || b[4] > 1u) return 0;
  uint32_t pc = (uint32_t)b[1] | ((uint32_t)b[2] << 8) | ((uint32_t)b[3] << 16);
  if (!pc && b[4]) return 0;
  s_resume_pc = pc;
  s_wai_halted = b[4] != 0;
  return 1;
}
'''
    h = replace_once(h, '#define SNESRECOMP_BEAM_FRAME_DRIVER_H', '#define SNESRECOMP_BEAM_FRAME_DRIVER_H\n#include <stddef.h>')
    h = replace_once(h, 'void snes_beam_frame_driver_reset(void);',
        '''void snes_beam_frame_driver_reset(void);
size_t snes_beam_frame_driver_exec_bound(void);
size_t snes_beam_frame_driver_exec_save(void *out, size_t capacity);
int snes_beam_frame_driver_exec_load(const void *in, size_t size);''')
    g = replace_once(g, '    .session_reset = &GameSessionReset,',
        '''    .session_reset = &GameSessionReset,
    .hardware_reset = &snes_beam_frame_driver_reset,
    .exec_state_bound = &snes_beam_frame_driver_exec_bound,
    .exec_state_save = &snes_beam_frame_driver_exec_save,
    .exec_state_load = &snes_beam_frame_driver_exec_load,''')
    for p, contents in zip(paths, (c, h, g)):
        p.write_bytes(contents.encode())

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", required=True, type=Path)
    patch(parser.parse_args().game)
