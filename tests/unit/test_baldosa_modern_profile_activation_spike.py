#!/usr/bin/env python3
"""Guard the upstream callback and existing profile components before staging."""
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baldosa_modern_profile_activation_spike as probe


class BaldosaModernProfileActivationStage(unittest.TestCase):
    def test_source_obj_palette_respects_display_brightness(self):
        staged = probe.patch_source_obj_read(probe.SOURCE_OBJ_ANCHOR)
        callback = staged[staged.index("int ur_baldosa_source_obj_palette("):
                          staged.index(probe.SOURCE_OBJ_ANCHOR)]
        # Compile the actual staged callback against synthetic PPU state.
        # No ROM or captured game data is needed.
        harness = r"""
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
static struct { unsigned inidisp; uint16_t cgram[256]; } ppu, *g_ppu;
""" + callback + r"""
int main(void) {
  uint16_t out[16];
  assert(!ur_baldosa_source_obj_palette(out));
  g_ppu = &ppu;
  assert(!ur_baldosa_source_obj_palette(0));
  unsigned cases = 0;
  for (unsigned d = 0; d < 256; ++d) {
    ppu.inidisp = d;
    for (unsigned c = 0; c < 32; ++c) {
      for (unsigned i = 0; i < 16; ++i) {
        ppu.cgram[176+i] = 0x8000u | c | (((c+i)%32u)<<5) | (((c+2*i)%32u)<<10);
        out[i] = 0xffffu;
      }
      unsigned br = d & 15u;
      int admit = !(d & 128u) && br != 0;
      assert(ur_baldosa_source_obj_palette(out) == admit);
      for (unsigned i = 0; i < 16; ++i) {
        if (!admit) { assert(out[i] == 0xffffu); continue; }
        for (unsigned sh = 0; sh < 15; sh += 5) {
          unsigned src = (ppu.cgram[176+i] >> sh) & 31u;
          /* Independent nearest-integer rounding; denominator 15 is odd. */
          unsigned want = (2u * src * br + 15u) / 30u;
          assert(((out[i] >> sh) & 31u) == want);
        }
        assert(!(out[i] & 0x8000u));
        if (br == 15u) assert(out[i] == (ppu.cgram[176+i] & 0x7fffu));
      }
      ++cases;
    }
  }
  printf("palette callback: %u synthetic display/colour cases passed\\n", cases);
  return 0;
}
"""
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "palette.cpp"
            exe = Path(d) / "palette.exe"
            source.write_text(harness, encoding="utf-8")
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra",
                            "-Werror", str(source), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_descriptor_callback_is_owned_by_existing_upstream_host(self):
        main = (
            '#include "host_main.h"\n'
            "/* " + probe.NATIVE_MARK + " */\n"
            + probe.MAIN_HOST + "    .build_version = SNES_GAME_VERSION,\n"
            + probe.MAIN_PAUSE + "};\n"
        )
        patched = probe.patch_main(main)
        self.assertEqual(probe.patch_main(patched), patched)
        self.assertIn("ur_baldosa_modern_profile_after_config", patched)
        self.assertIn(".after_config", patched)
        self.assertIn(".before_run_frame", patched)
        self.assertIn("ur_baldosa_modern_profile_before_run_frame", patched)
        self.assertIn(".draw_frame          = &ur_baldosa_modern_root_draw_frame", patched)
        self.assertIn("ur_baldosa_modern_root_after_config();", patched)
        with self.assertRaisesRegex(ValueError, "compositor"):
            probe.patch_main(main.replace(
                probe.MAIN_PAUSE,
                "    .draw_frame = &another_native_compositor,\n" +
                probe.MAIN_PAUSE))
        self.assertIn("exit(7);", patched)
        self.assertIn(probe.MAIN_PAUSE, patched)
        with self.assertRaisesRegex(ValueError, "pause seam"):
            probe.patch_main(main.replace(probe.NATIVE_MARK, ""))

    def test_wide_frozen_viewport_uses_same_calibration_as_live(self):
        # Compile the exact staged callback and actual product callback with
        # the shared output-composition implementation, not a reimplementation.
        root = Path(__file__).resolve().parents[2]
        source = (root / "tools/baldosa_native_modern_root.cpp").read_text()
        begin = source.index('extern "C" int ur_baldosa_modern_world_viewport(')
        end = source.index("// Diagnostic source-raster capture", begin)
        main = ("/* " + probe.NATIVE_MARK + " */\n" +
                probe.MAIN_HOST + probe.MAIN_PAUSE + "};\n")
        staged = probe.patch_main(main)
        begin_stage = staged.index("static void ur_baldosa_modern_root_viewport(")
        end_stage = staged.index("extern int ur_baldosa_modern_root_draw_frame(", begin_stage)
        body = ('#include "widescreen_output_composition.hpp"\n'
                '#include <cassert>\n'
                '#include <cstdio>\n#include <cstdlib>\n'
                'static bool g_world_wide_prepared = false;\n'
                'struct SnesDisplayViewport { int x,y,width,height; };\n'
                + source[begin:end] + staged[begin_stage:end_stage] + r"""
int main() {
  for (auto size : {SnesDisplayViewport{0,0,1920,1080},
                    SnesDisplayViewport{0,0,1000,700},
                    SnesDisplayViewport{0,0,2560,1080},
                    SnesDisplayViewport{0,0,1231,777}}) {
    g_world_wide_prepared = true;
    SnesDisplayViewport live{}, frozen{};
    ur_baldosa_modern_root_viewport(342,224,size.width,size.height,&live);
    ur_baldosa_modern_root_viewport(684,448,size.width,size.height,&frozen);
    assert(live.width > 0 && live.height > 0);
    assert(live.x == frozen.x && live.y == frozen.y &&
           live.width == frozen.width && live.height == frozen.height);
    g_world_wide_prepared = false;
    frozen = {9,8,7,6};
    ur_baldosa_modern_root_viewport(684,448,size.width,size.height,&frozen);
    assert(frozen.x == 9 && frozen.y == 8 && frozen.width == 7 && frozen.height == 6);
    g_world_wide_prepared = true;
    ur_baldosa_modern_root_viewport(512,448,size.width,size.height,&frozen);
    assert(frozen.x == 9 && frozen.y == 8 && frozen.width == 7 && frozen.height == 6);
  }
}
""")
        with tempfile.TemporaryDirectory() as d:
            harness = Path(d) / "viewport.cpp"
            exe = Path(d) / "viewport.exe"
            harness.write_text("#include <initializer_list>\n" + body, encoding="utf-8")
            product = root / "native/product"
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra",
                            "-Werror", "-I", str(product), str(harness),
                            str(product / "widescreen_output_composition.cpp"),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_cmake_reuses_existing_modern_components_and_is_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            game = root / "baldosa"
            source = game / "src/main.c"
            cmake = game / "CMakeLists.txt"
            framework = game / "snesrecomp/runner/src/desktop/host_main.c"
            framework.parent.mkdir(parents=True)
            source.parent.mkdir(parents=True)
            body = ("/* " + probe.NATIVE_MARK + " */\n"
                    + probe.MAIN_HOST + probe.MAIN_PAUSE + "};\n")
            source.write_text(body)
            cmake.write_text("# " + probe.NATIVE_MARK + "\n")
            original_shutdown = ("static void shutdown(void) {\n"
                                 + probe.FRAMEWORK_SAVE + "\n}\n")
            framework.write_text(original_shutdown)
            common = framework.parent.parent / "common_rtl.c"
            common.write_text(probe.SOURCE_OBJ_ANCHOR + "\n}\n")
            with self.assertRaises(ValueError):
                probe.plan(game, root)
            self.assertEqual(source.read_text(), body)
            self.assertEqual(cmake.read_text(), "# " + probe.NATIVE_MARK + "\n")

            product = root / "native/product"
            product.mkdir(parents=True)
            bridge = root / "tools/baldosa_modern_profile_activation.cpp"
            bridge.parent.mkdir(parents=True)
            bridge.write_text("/* synthetic unit bridge */\n")
            (root / "tools/baldosa_native_modern_root.cpp").write_text(
                "/* synthetic shared Modern root consumer */\n")
            (root / "tools/baldosa_modern_profile_native_fixture.cpp").write_text(
                "/* synthetic fixture */\n")
            for name in (*probe.SOURCES,
                         "baldosa_native_records_summary.cpp",
                         "completed_run_store.cpp",
                         "completed_run_record.cpp",
                         "completed_run_ghost.cpp",
                         "completed_run_ghost_trace.cpp",
                         "baldosa_native_run_record_admission.cpp",
                         "baldosa_native_multiplayer_records_summary.cpp",
                         "multiplayer_match_catalog.cpp",
                         "multiplayer_match_summary.cpp",
                         "multiplayer_match_record.cpp",
                         "local_multiplayer_match_binding.cpp",
                         "local_tournament_session_store.cpp",
                         "local_tournament_fixture_launch_store.cpp",
                         "local_tournament_result_link_store.cpp",
                         "local_tournament_session_coordinator.cpp"):
                (product / name).write_text("/* synthetic product */\n")
            pending = probe.plan(game, root)
            self.assertEqual(len(pending), 4)
            staged_source = pending[3][2]
            self.assertIn("ur_baldosa_source_obj_read", staged_source)
            self.assertIn("g_snes->cart->romSize != 2097152", staged_source)
            self.assertIn("bank >= 0x40", staged_source)
            self.assertIn("count > 0x10000u - (unsigned)addr", staged_source)
            self.assertIn("memcpy(dst, g_rom + off, count)", staged_source)
            self.assertNotIn("RomPtr(", staged_source)
            self.assertEqual(probe.patch_source_obj_read(staged_source), staged_source)
            with self.assertRaisesRegex(ValueError, "read boundary"):
                probe.patch_source_obj_read("changed upstream")
            self.assertNotIn("baldosa_native_modern_root.cpp", pending[1][2])
            self.assertIn("host_profile_store.cpp", pending[1][2])
            self.assertIn("host_profile_catalog.cpp", pending[1][2])
            self.assertIn("host_product_store.cpp", pending[1][2])
            self.assertIn("baldosa_native_run_record_admission.cpp", pending[1][2])
            self.assertIn("baldosa_native_multiplayer_records_summary.cpp", pending[1][2])
            self.assertIn("multiplayer_match_record.cpp", pending[1][2])
            game_target = pending[1][2].split("add_executable(", 1)[0]
            self.assertEqual(game_target.count("local_tournament_session_store.cpp"), 1)
            self.assertEqual(game_target.count("local_tournament_fixture_launch_store.cpp"), 1)
            self.assertEqual(game_target.count("local_tournament_result_link_store.cpp"), 1)
            self.assertEqual(game_target.count("local_tournament_session_coordinator.cpp"), 1)
            # The host must fail closed if a required coordinator source is absent.
            missing = product / "local_tournament_result_link_store.cpp"
            missing.unlink()
            with self.assertRaisesRegex(ValueError, "Missing established Modern product component"):
                probe.plan(game, root)
            self.assertEqual(cmake.read_text(), "# " + probe.NATIVE_MARK + "\n")
            missing.write_text("/* synthetic product */\n")
            self.assertIn("after_config", pending[0][2])
            self.assertIn("ur-baldosa-modern-profile-fixture", pending[1][2])
            staged_host = pending[2][2]
            self.assertEqual(staged_host.count("RtlWriteSram()"), 1)
            self.assertIn("ur_baldosa_modern_profile_before_native_save()", staged_host)
            self.assertIn("ur_baldosa_modern_profile_finish_native_save(native_saved)", staged_host)
            # The real original RtlWriteSram must complete before a QA-only
            # fatal boundary, and the typed CAS must not have run yet.
            self.assertEqual(
                staged_host.count("UR_BALDOSA_QA_CRASH_AFTER_NATIVE_SRAM_WRITE"), 1)
            self.assertIn("_Exit(86);", staged_host)
            # Native save refusal must be visible to a player/launcher;
            # startup code 7 is reserved for before-first-frame recovery.
            self.assertEqual(staged_host.count("exit(8);"), 2)
            self.assertEqual(staged_host.count("exit(9);"), 1)
            self.assertIn("UR-BALDOSA-SWITCH-FAILED: Current racer save completed", staged_host)
            self.assertIn("if (finish == 2)", staged_host)
            self.assertIn("UR-BALDOSA-SAVE-FAILED", staged_host)
            self.assertIn("Native save was refused before writing.", staged_host)
            self.assertIn("Native save could not complete.", staged_host)
            self.assertLess(
                staged_host.index("UR_BALDOSA_NATIVE_PROFILE CHECKPOINT rejected"),
                staged_host.index("exit(8);"))
            self.assertIn('strcmp(qa_profile, "1") == 0', staged_host)
            self.assertIn('strcmp(qa_mode, "modern") == 0', staged_host)
            self.assertIn('strcmp(qa_crash, "1") == 0', staged_host)
            self.assertLess(
                staged_host.index("int native_saved = RtlWriteSram();"),
                staged_host.index("QA_CRASH_AFTER_RAW_WRITE"))
            self.assertLess(
                staged_host.index("QA_CRASH_AFTER_RAW_WRITE"),
                staged_host.index("ur_baldosa_modern_profile_finish_native_save(native_saved)"))
            self.assertEqual(probe.patch_framework_save(staged_host), staged_host)

            self.assertIn("int native_saved = RtlWriteSram();", staged_host)
            self.assertIn("int save_admission = ur_baldosa_modern_profile_before_native_save();", staged_host)
            self.assertIn("if (save_admission == 1)", staged_host)
            self.assertIn("} else if (save_admission != 2)", staged_host)
            self.assertLess(staged_host.index("ur_baldosa_modern_profile_before_native_save()"),
                            staged_host.index("RtlWriteSram();"))
            bridge = (Path(__file__).resolve().parents[2] /
                      "tools/baldosa_modern_profile_activation.cpp").read_text()
            header = (Path(__file__).resolve().parents[2] /
                      "native/product/baldosa_native_existing_profile_next_boot.hpp").read_text()
            for marker in (
                "g_owned_next_boot_profile_id",
                "requested_profile, false, true",  # dry-run X/A UI request
                "finish_baldosa_sram_intent_under_lock(request)",
                "profile_guard.reset();",
                "catalog_guard.reset();",
                "selector_guard.reset();",
                "NEXT_BOOT_COMMITTED",
                "NEXT_BOOT_COMMIT_FAILED",
                "QA_POSTSAVE_NEXT_BOOT_GATE",
            ):
                self.assertIn(marker, bridge)
            self.assertIn("bool validate_only = false", header)
            self.assertIn("if (validate_only)", header)
            self.assertNotIn("OWN_NEXT_BOOT_CLEAN_QUIT", staged_host)
            self.assertLess(staged_host.index("RtlWriteSram();"), staged_host.index("ur_baldosa_modern_profile_finish_native_save(native_saved)"))
            self.assertEqual(probe.patch_framework_save(staged_host), staged_host)
            self.assertEqual(framework.read_text(), original_shutdown)
            with self.assertRaisesRegex(ValueError, "shutdown boundary"):
                probe.patch_framework_save(original_shutdown.replace(
                    probe.FRAMEWORK_SAVE, "  RtlWriteSram();"))
            with self.assertRaisesRegex(ValueError, "shutdown boundary"):
                probe.patch_framework_save(original_shutdown + probe.FRAMEWORK_SAVE)
            with self.assertRaisesRegex(ValueError, "must already be staged"):
                probe.patch_cmake("add_library(other INTERFACE)\n", root)


if __name__ == "__main__":
    unittest.main()
