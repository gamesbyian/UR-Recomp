#!/usr/bin/env python3
"""Stage the existing Modern active-profile pre-SRAM callback in pinned Baldosa.

Run only AFTER baldosa_product_pause_spike.py and
baldosa_modern_user_data_spike.py.  This uses the upstream title's own
after_config callback, already invoked before the native guest reads SRAM.
No second desktop host, input loop, guest-state writes, or save formats.
"""
from __future__ import annotations

import argparse
from pathlib import Path

MARK = "UR_BALDOSA_MODERN_PROFILE_ACTIVATION"
MAIN_HOST = "static const SnesDesktopHostGame kGameHost = {\n"
MAIN_PAUSE = "    .after_run_frame     = &ur_baldosa_product_after_run_frame,\n"
NATIVE_MARK = "UR_BALDOSA_NATIVE_PRODUCT_PAUSE"
ROOT_MARK = "UR_BALDOSA_MODERN_USER_DATA_ROOT"
SAVE_MARK = "UR_BALDOSA_MODERN_POST_SAVE"
FRAMEWORK_SAVE = "  if (!g_netplay_session) RtlWriteSram();"
SOURCES = (
    "host_product_store.cpp",
    "host_profile_runtime.cpp",
    "host_profile_store.cpp",
    "host_profile_state.cpp",
    "host_profile_catalog.cpp",
    "modern_racer_identity.cpp",
    "clean_stock_sram.cpp",
)


def patch_main(source: str) -> str:
    if MARK in source:
        return source
    if NATIVE_MARK not in source:
        raise ValueError("Pinned native Modern pause seam must already be staged")
    if source.count(MAIN_HOST) != 1 or source.count(MAIN_PAUSE) != 1:
        raise ValueError("Pinned host descriptor changed; no profile wiring")
    # Modern title/root and calibrated gameplay share this existing 1x host
    # compositor. The separate experimental HD callback cannot be stacked.
    if ".draw_frame" in source:
        raise ValueError("Pinned descriptor already owns a native compositor")
    source = source.replace(
        MAIN_HOST,
        "/* " + MARK + ": existing Modern active profile, before guest SRAM. */\n"
        "extern int ur_baldosa_modern_try_activate_profile(void);\n"
        "extern int ur_baldosa_modern_run_recovery_command(void);\n"
        "extern void ur_baldosa_modern_profile_before_run_frame(void);\n"
        "extern void ur_baldosa_modern_root_after_config(void);\n"
        "extern int ur_baldosa_modern_root_window_base_width(int);\n"
        "extern void ur_baldosa_modern_root_prepare_frame(\n"
        "    int, int, int*, int*);\n"
        "extern int ur_baldosa_modern_world_viewport(\n"
        "    int, int, int, int, int*, int*, int*, int*);\n"
        "static void ur_baldosa_modern_root_viewport(\n"
        "    int iw, int ih, int dw, int dh, SnesDisplayViewport* out) {\n"
        "    if (!out || dw < 1 || dh < 1) return;\n"
        "    if (ur_baldosa_modern_world_viewport(iw, ih, dw, dh,\n"
        "            &out->x, &out->y, &out->width, &out->height)) return;\n"
        "    if (iw != 342 || ih != 224) return;\n"
        "    /* 342 source pixels at stock 7:6 PAR = 16:9, not 342:224 stretch. */\n"
        "    int vw = (int)((long long)dh * 342 * 7 / (224 * 6));\n"
        "    if (vw > dw) vw = dw;\n"
        "    int vh = (int)((long long)vw * 224 * 6 / (342 * 7));\n"
        "    if (vh > dh) vh = dh;\n"
        "    out->x = (dw - vw) / 2; out->y = (dh - vh) / 2;\n"
        "    out->width = vw; out->height = vh;\n"
        "}\n"
        "extern int ur_baldosa_modern_root_draw_frame(\n"
        "    uint8_t*, size_t, const uint8_t*, int, int, double);\n"
        "static void ur_baldosa_modern_profile_after_config(void) {\n"
        # One-shot recovery runs in the original Windows game binary,
        # before any guest SRAM read or simulation, with no second frontend.
        "    int recovery_code = ur_baldosa_modern_run_recovery_command();\n"
        "    if (recovery_code) exit(recovery_code);\n"
        "    if (!ur_baldosa_modern_try_activate_profile()) {\n"
        "        fprintf(stderr, \"UR-STARTUP-SAVE-ROOT: selected Modern profile rejected\\n\");\n"
        "        exit(7);\n"
        "    }\n"
        "    ur_baldosa_modern_root_after_config();\n"
        "}\n" + MAIN_HOST,
        1)
    # Title main.c already includes stdio? Include both here for exit/fprintf,
    # using one guarded hook marker rather than changing the host runtime.
    source = "#include <stdio.h>\n#include <stdlib.h>\n" + source
    return source.replace(
        MAIN_PAUSE,
        "    .after_config        = &ur_baldosa_modern_profile_after_config,\n"
        "    .before_run_frame    = &ur_baldosa_modern_profile_before_run_frame,\n"
        "    .draw_frame          = &ur_baldosa_modern_root_draw_frame,\n"
        "    .native_widescreen   = 1,\n"
        "    .window_base_width  = &ur_baldosa_modern_root_window_base_width,\n"
        "    .prepare_frame       = &ur_baldosa_modern_root_prepare_frame,\n"
        "    .compute_viewport    = &ur_baldosa_modern_root_viewport,\n"
        + MAIN_PAUSE, 1)


def patch_framework_save(source: str) -> str:
    """Link typed publication only after the pinned real SRAM write succeeds.

    Pin the exact original shutdown statement. A framework change cannot
    silently move publication to a speculative frame or unsuccessful write.
    """
    if SAVE_MARK in source:
        return source
    if source.count(FRAMEWORK_SAVE) != 1:
        raise ValueError("Pinned framework SRAM shutdown boundary changed")
    declaration = (
        "/* " + SAVE_MARK + ": lock spans native write and typed publication. */\n"
        "extern int ur_baldosa_modern_profile_before_native_save(void);\n"
        "extern int ur_baldosa_modern_profile_finish_native_save(int);\n"
    )
    replacement = (
        "  if (!g_netplay_session) {\n"
        "    int save_admission = ur_baldosa_modern_profile_before_native_save();\n"
        "    if (save_admission == 1) {\n"
        "      int native_saved = RtlWriteSram();\n"
        # Opt-in deterministic power-loss boundary. Production never asks
        # for it; no synthetic SRAM, guest results or second save writer.
        "      const char* qa_crash = getenv(\"UR_BALDOSA_QA_CRASH_AFTER_NATIVE_SRAM_WRITE\");\n"
        "      const char* qa_profile = getenv(\"UR_BALDOSA_MODERN_PROFILE_SELECT\");\n"
        "      const char* qa_mode = getenv(\"UR_EXECUTION_MODE\");\n"
        "      if (native_saved && qa_crash && strcmp(qa_crash, \"1\") == 0 &&\n"
        "          qa_profile && strcmp(qa_profile, \"1\") == 0 &&\n"
        "          qa_mode && strcmp(qa_mode, \"modern\") == 0) {\n"
        '        fprintf(stderr, "UR_BALDOSA_NATIVE_PROFILE QA_CRASH_AFTER_RAW_WRITE exit=86 typed_checkpoint=0\\n");' "\n"
        "        fflush(stderr);\n"
        "        _Exit(86);\n"
        "      }\n"
        "      int finish = ur_baldosa_modern_profile_finish_native_save(native_saved);\n"
        "      if (finish == 2) {\n"
        '        fprintf(stderr, "UR-BALDOSA-SWITCH-FAILED: Current racer save completed; requested next racer could not be selected. Keep the current save and retry profile selection after a fresh launch.\\n");' "\n"
        "        fflush(stderr);\n"
        "        exit(9);\n"
        "      }\n"
        "      if (!finish) {\n"
        '        fprintf(stderr, "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT rejected\\n");' "\n"
        '        fprintf(stderr, "UR-BALDOSA-SAVE-FAILED: Native save could not complete. Preserve the entire user-data folder; do not delete or overwrite the racer.\\n");' "\n"
        "        fflush(stderr);\n"
        "        exit(8);\n"
        "      }\n"
        "    } else if (save_admission != 2) {\n"
        '      fprintf(stderr, "UR_BALDOSA_NATIVE_PROFILE native_save_preflight_failed\\n");' "\n"
        '      fprintf(stderr, "UR-BALDOSA-SAVE-FAILED: Native save was refused before writing. Another game may own newer progress; preserve both racers.\\n");' "\n"
        "      fflush(stderr);\n"
        "      exit(8);\n"
        "    }\n"
        "  }"
    )
    return (declaration + source.replace(FRAMEWORK_SAVE, replacement, 1) +
            "\n/* Live ranked SRAM is local-only, like the existing shutdown write. */\n"
            "int ur_baldosa_native_live_rank_save_allowed(void) {\n"
            "  return !g_netplay_session;\n"
            "}\n")


def patch_cmake(source: str, root: Path) -> str:
    if MARK in source:
        return source
    if NATIVE_MARK not in source:
        raise ValueError("Pinned Modern native CMake hook must already be staged")
    bridge = (root / "tools/baldosa_modern_profile_activation.cpp").resolve()
    product = (root / "native/product").resolve()
    # Reuse the existing canonical .urrun decoder/store for the native
    # read-only Records archive. No second codec, rankings or guest results.
    records_sources = (
        product / "baldosa_native_records_summary.cpp",
        product / "completed_run_store.cpp",
        product / "completed_run_record.cpp",
        product / "completed_run_ghost.cpp",
        product / "completed_run_ghost_trace.cpp",
        product / "baldosa_native_run_record_admission.cpp",
        # One established checksum/course-bound 2P catalog and W/L/D
        # aggregator, consumed read-only by the same native Records modal.
        product / "baldosa_native_multiplayer_records_summary.cpp",
        product / "multiplayer_match_catalog.cpp",
        product / "multiplayer_match_summary.cpp",
        product / "multiplayer_match_record.cpp",
        product / "local_multiplayer_match_binding.cpp",
        # Native tournament host must reuse the existing durable receipt authority.
        product / "local_tournament_session_store.cpp",
        product / "local_tournament_fixture_launch_store.cpp",
        product / "local_tournament_result_link_store.cpp",
        product / "local_tournament_session_coordinator.cpp",
    )
    selected = [bridge, *(product / s for s in SOURCES), *records_sources]
    for path in selected:
        if not path.is_file():
            raise ValueError(f"Missing established Modern product component: {path}")
    args = " ".join(f'"{p.as_posix()}"' for p in selected)
    fixture = (root / "tools/baldosa_modern_profile_native_fixture.cpp").resolve()
    if not fixture.is_file():
        raise ValueError(f"Missing real Modern profile fixture builder: {fixture}")
    fixture_args = " ".join(f'"{p.as_posix()}"' for p in (
        fixture,
        product / "output_resolution_policy.cpp",
        product / "host_product_state.cpp",
        product / "completed_run_record.cpp",  # QA-only historical archive seed
        product / "completed_run_store.cpp",
        product / "multiplayer_match_record.cpp",
        product / "local_multiplayer_match_binding.cpp",
        *(product / s for s in SOURCES),
    ))
    return source.rstrip() + (
        "\n\n# " + MARK + ": typed read-only Modern state and profile SRAM root\n"
        "target_sources(UniracersSNESRecomp PRIVATE " + args + ")\n"
        # Native tournament instance/attempt IDs use OS entropy.
        "if(WIN32)\n  target_link_libraries(UniracersSNESRecomp PRIVATE bcrypt)\nendif()\n"
        # Test-only executable, not part of the shipping game target. Uses
        # the SAME Modern product codecs as the real Windows frontend.
        "add_executable(ur-baldosa-modern-profile-fixture " + fixture_args + ")\n"
        f'target_include_directories(ur-baldosa-modern-profile-fixture PRIVATE "{product.as_posix()}" "{(root / "native/title").resolve().as_posix()}")\n'
        # The supplied Windows clang pack can link a runnable title while a
        # separate C++17 fixture resolves its STL runtime through DLLs that
        # are absent on a clean CI runner (Windows exit 0xC0000135).
        # Static-link the QA fixture's runtime; DO NOT change the game.
        "if(WIN32)\n"
        "  target_link_options(ur-baldosa-modern-profile-fixture PRIVATE -static)\n"
        "endif()\n"
    )


SOURCE_OBJ_MARK = "UR_BALDOSA_SOURCE_OBJ_READ"
SOURCE_OBJ_ANCHOR = "static const uint8 *SimpleHdma_GetPtr(uint32 p) {"

def patch_source_obj_read(source: str) -> str:
    if SOURCE_OBJ_MARK in source:
        return source
    if source.count(SOURCE_OBJ_ANCHOR) != 1:
        raise ValueError("Pinned loaded-cartridge read boundary changed")
    # Canonical USA LoROM is exactly 2 MiB; do not mirror invalid addresses,
    # access guest bus side effects, or acquire any new ROM/file ownership.
    callback = r'''
/* UR_BALDOSA_SOURCE_OBJ_READ: immutable loaded USA cartridge presentation. */
int ur_baldosa_source_obj_read(uint8_t bank, uint16_t addr,
                               uint8_t *dst, size_t count) {
  if (!dst || !g_rom || !g_snes || !g_snes->cart ||
      g_snes->cart->romSize != 2097152 || bank >= 0x40 ||
      addr < 0x8000 || count > 0x10000u - (unsigned)addr)
    return 0;
  size_t off = (size_t)bank * 0x8000u + (addr & 0x7fffu);
  if (off > 2097152u || count > 2097152u - off) return 0;
  memcpy(dst, g_rom + off, count);
  return 1;
}

/* Read the actual presentation PPU, not the CPU-visible CGRAM port. */
int ur_baldosa_source_obj_palette(uint16_t *dst) {
  if (!dst || !g_ppu) return 0;
  const unsigned display = g_ppu->inidisp;
  const unsigned brightness = display & 15u;
  if ((display & 128u) || !brightness) return 0;
  /* The field is already brightness-scaled. Apply the legacy RGB565
   * renderer's rounded five-bit brightness before host alpha blending.
   * At full brightness this is exactly the existing palette. */
  for (unsigned i = 0; i < 16; ++i) {
    const unsigned color = g_ppu->cgram[0xb0u + i] & 0x7fffu;
    const unsigned r = ((color & 31u) * brightness + 7u) / 15u;
    const unsigned g = (((color >> 5) & 31u) * brightness + 7u) / 15u;
    const unsigned b = (((color >> 10) & 31u) * brightness + 7u) / 15u;
    dst[i] = (uint16_t)(r | (g << 5) | (b << 10));
  }
  return 1;
}

'''
    return source.replace(SOURCE_OBJ_ANCHOR, callback + SOURCE_OBJ_ANCHOR, 1)


def plan(game: Path, root: Path):
    files = (
        (game / "src/main.c", patch_main),
        (game / "CMakeLists.txt", lambda s: patch_cmake(s, root)),
        (game / "snesrecomp/runner/src/desktop/host_main.c",
         patch_framework_save),
        (game / "snesrecomp/runner/src/common_rtl.c", patch_source_obj_read),
    )
    pending = []
    for path, transform in files:
        before = path.read_text(encoding="utf-8")
        pending.append((path, before, transform(before)))
    return pending


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", type=Path, required=True)
    ap.add_argument("--ur-root", type=Path, required=True)
    args = ap.parse_args()
    for path, before, after in plan(args.game.resolve(), args.ur_root.resolve()):
        if after != before:
            path.write_text(after, encoding="utf-8")
        print(f"{path}: {'already staged' if after == before else 'staged'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
