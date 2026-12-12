"""QA-only physical legacy scanline provenance, without redraw or guest writes."""
import argparse
from pathlib import Path
DECL = r'''
static unsigned ur_raster_gen, ur_raster_number, ur_raster_lines, ur_raster_crc;
static int ur_raster_active, ur_raster_invalid;
static unsigned ur_raster_row_crc[224];
void UrQaRasterLine(const unsigned char *row, int line, int pitch, int left, int right) {
  if (!ur_raster_active || line != (int)ur_raster_lines + 1 ||
      line < 1 || line > 224 || pitch != 1024 || left != 0 || right != 256 ||
      row != g_my_pixels + (line - 1) * 1024) {
    ur_raster_invalid = 1;
    return;
  }
  ur_raster_row_crc[line - 1] = crc32_compute(row, 1024);
  ur_raster_lines++;
}
static void UrQaRasterBegin(unsigned number) {
  ur_raster_gen++;
  ur_raster_number = number;
  ur_raster_lines = 0;
  ur_raster_active = 1;
  ur_raster_invalid = 0;
  ur_raster_crc = 0;
}
static int UrQaRasterRowsMatch(void) {
  if (ur_raster_lines != 224 || ur_raster_invalid) return 0;
  for (unsigned i = 0; i < 224; i++)
    if (ur_raster_row_crc[i] != crc32_compute(g_my_pixels + i * 1024, 1024))
      return 0;
  return 1;
}
static void UrQaRasterEnd(void) {
  ur_raster_active = 0;
  if (!UrQaRasterRowsMatch()) ur_raster_invalid = 1;
  ur_raster_crc = crc32_compute(g_my_pixels, 224 * 1024);
}
static void UrQaRasterDump(const char *tag, unsigned frame, int pitch, int rc) {
  if (strncmp(tag, "qa01-frame-", 11) != 0) return;
  unsigned crc = crc32_compute(g_my_pixels, 224 * 1024);
  int valid = !rc && pitch == 1024 && g_ws_extra == 0 && g_snes_height == 224 &&
      !ur_raster_active && UrQaRasterRowsMatch() && crc == ur_raster_crc;
  fprintf(stderr, "URRASTER %s %u %u %u %u %d %08x %08x\n", tag, frame,
          ur_raster_number, ur_raster_gen, ur_raster_lines, valid, ur_raster_crc, crc);
}
'''
HOST = (
    ("static void ScriptDump(const char *tag, unsigned frame) {",
     DECL + "\nstatic void ScriptDump(const char *tag, unsigned frame) {"),
    ('  fprintf(stderr, "script f=%u dump %s %s\\n", frame, tag, rc ? "partial" : "ok");',
     '  UrQaRasterDump(tag, frame, pitch, rc);\n  fprintf(stderr, "script f=%u dump %s %s\\n", frame, tag, rc ? "partial" : "ok");'),
    ("static void CaptureSimulationFrame(unsigned number) {\n  PreparePpuFrame();",
     "static void CaptureSimulationFrame(unsigned number) {\n  UrQaRasterBegin(number);\n  PreparePpuFrame();"),
    ("  if (g_game->end_sim_frame) g_game->end_sim_frame(g_my_pixels, number);\n}",
     "  if (g_game->end_sim_frame) g_game->end_sim_frame(g_my_pixels, number);\n  UrQaRasterEnd();\n}"),
)
LEGACY = (
    ("void ppu_draw_whole_line_legacy(Ppu *ppu, int line) {",
     "extern void UrQaRasterLine(const unsigned char *, int, int, int, int);\nvoid ppu_draw_whole_line_legacy(Ppu *ppu, int line) {"),
    ("    ppu_render_pixel(ppu, x, line);\n  }\n}",
     "    ppu_render_pixel(ppu, x, line);\n  }\n  UrQaRasterLine(ppu->renderBuffer + (line - 1) * ppu->renderPitch,\n                 line, ppu->renderPitch, left, right);\n}"),
)
def transform(src, changes):
    if "UrQaRaster" in src: raise ValueError("already patched")
    for a,b in changes:
        if src.count(a)!=1: raise ValueError("missing or duplicate anchor: "+a)
        src=src.replace(a,b,1)
    return src

def main(root):
    files=[(root/"snesrecomp/runner/src/desktop/host_main.c", HOST),
           (root/"snesrecomp/runner/src/snes/ppu_legacy.c", LEGACY)]
    changes=[]
    for path,anchors in files:
        old=path.read_text()
        new=transform(old,anchors)
        for bad in (new,old.replace(anchors[0][0],"",1),
                    old.replace(anchors[0][0],anchors[0][0]*2,1)):
            try: transform(bad,anchors)
            except ValueError: pass
            else: raise AssertionError("invalid source accepted")
        changes.append((path,new))
    for path,new in changes: path.write_text(new)
    print("Physical line-write and script-dump probes; missing, duplicate, repeat controls passed")
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",type=Path,required=True)
    main(ap.parse_args().root)
