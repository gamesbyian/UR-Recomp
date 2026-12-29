#!/usr/bin/env python3
"""The SDL3 display-lifecycle seam is narrow, guarded and idempotent."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baldosa_sdl_display_lifecycle_spike as seam
import run_baldosa_display_lifecycle_acceptance as runner
import run_baldosa_default_window_scale_acceptance as scale_runner

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / seam.POLICY

HOST_STUB = "\n".join((
    "static double DisplayRefresh(void) { return 60; }",
    seam.VSYNC + "  return 1;\n}",
    "/* " + seam.OPTIONS_MARK + " */",
    "static void ApplyLiveSettings(const Config *before) {",
    seam.LAUNCHER + "}",
    seam.HELPERS_ANCHOR + "  switch (event->type) {",
    seam.DEFAULT_BRANCH + "  }\n}",
    "int snesrecomp_desktop_product_apply_display(int fullscreen, int vsync) {",
    "#if SNESRECOMP_SDL3",
    seam.OPTIONS_SDL3 + "#endif\n}",
    "int main(void) {",
    seam.CREATED,
    seam.DEFAULT_SCALE + "      g_current_window_scale * WindowBaseWidth(g_snes_width);",
    "  if (!g_renderer_funcs.Initialize(window)) {}",
    seam.RENDERER_READY,
    "  while (running) {",
    seam.TICK_ANCHOR + "  }\n}",
    seam.PRODUCT_KEY + "  int j = FindCmdForSdlKey(keyCode, (SDL_Keymod)keyMod);\n}",
    "void ChangeWindowScale(int scale_step) {",
    seam.SCALE_STEP + "}",
    "static void LauncherSeed(RecompLauncherCSettings *ls) {",
    seam.LAUNCHER_SEED + "}",
    "static void LauncherCommit(const RecompLauncherCSettings *ls) {",
    seam.LAUNCHER_COMMIT + "}",
    "static void RunInGameLauncher(void) {",
    seam.LAUNCHER_RETURN + "}",
    "static void Shutdown(void) {",
    seam.EXIT_SAVE + "  if (g_volume_changed || g_fullscreen_changed) {}\n}",
    "static void HandleCommand(uint32 j, bool pressed) {",
    "    case kKeys_Fullscreen:",
    seam.HOTKEY + "}",
    seam.DRAWABLE_BEGIN,
    seam.BEGIN_DRAW + "  }\n}",
    "static void SdlRenderer_EndDraw(void) {",
    seam.DRAWABLE_END + "}",
))


REFRESH_DESKTOP = ("UR_DISPLAY exclusive_refresh choice=desktop desktop_hz=60.000 "
                   "guest_hz=60.0988 chosen_hz=60.000 candidates=3")


def acceptance_log(*, skip_rescue=False, fail=None, result="pass",
                   refresh=REFRESH_DESKTOP) -> str:
    lines = [refresh, "UR_DISPLAY fullscreen_mode=exclusive display=1 mode=1920x1080@60.000"] * 2
    for step in runner.TRANSITION_STEPS:
        ok = 0 if step == fail else 1
        lines.append(f"UR_DISPLAY_ACCEPT step={step} pass={ok} fullscreen=0")
    if skip_rescue:
        lines.append("UR_DISPLAY_ACCEPT step=offscreen_rescue not_exercised=1")
    else:
        lines.append("UR_DISPLAY_ACCEPT step=offscreen_rescue pass=1 fullscreen=0")
    lines.append("UR_DISPLAY_ACCEPT step=window_scale_step_persisted pass=1 fullscreen=0")
    lines.append("UR_DISPLAY_OUTPUT_ACCEPT requested=1280x720 native=1920x1080 alternate=1")
    for step in runner.OUTPUT_STEPS:
        lines.append(f"UR_DISPLAY_ACCEPT step={step} pass=1 fullscreen=1")
    lines.append(f"UR_DISPLAY_LIFECYCLE_ACCEPTANCE result={result} reconciles=1")
    return "\n".join(lines) + "\n"


class BaldosaSdlDisplayLifecycleSpikeTests(unittest.TestCase):
    def staged(self) -> str:
        return seam.patch_host_main(HOST_STUB, POLICY)

    def test_seam_is_idempotent_and_marks_every_site(self):
        staged = self.staged()
        self.assertEqual(seam.patch_host_main(staged, POLICY), staged)
        self.assertGreaterEqual(staged.count(seam.MARK), 7)
        self.assertIn(f'#include "{POLICY.as_posix()}"', staged)

    def test_every_sdl3_fullscreen_transition_decides_the_mode_first(self):
        staged = self.staged()
        options = staged[staged.index("snesrecomp_desktop_product_apply_display(int"):]
        self.assertLess(options.index("UrApplyFullscreenMode(g_config.fullscreen)"),
                        options.index("SDL_SetWindowFullscreen(g_window, want != 0)"))
        launcher = staged[staged.index("static void ApplyLiveSettings"):]
        self.assertLess(launcher.index("UrApplyFullscreenMode(g_config.fullscreen);"),
                        launcher.index("SDL_SetWindowFullscreen(g_window, want);"))
        hotkey = staged[staged.index("case kKeys_Fullscreen:"):]
        # Alt+Enter is windowed<->borderless: always clear an exclusive mode.
        self.assertLess(hotkey.index("UrApplyFullscreenMode(1);"),
                        hotkey.index("SDL_SetWindowFullscreen(g_window, g_win_flags"))
        created = staged[staged.index(seam.CREATED):]
        self.assertIn("if (g_config.fullscreen == 2 && !UrApplyFullscreenMode(2))", created)

    def test_boot_output_restores_after_window_placement(self):
        staged = self.staged()
        main = staged[staged.index("int main(void) {"):]
        self.assertLess(main.index("UrRestoreWindowPlacement();"),
                        main.index("UrRestoreBootOutputResolution();"))
        restore = staged[staged.index("static void UrRestoreBootOutputResolution(void) {"):]
        restore = restore[:restore.index("\n}")]
        self.assertIn("g_ur_boot_output_w = g_ur_boot_output_h = 0;", restore)
        self.assertIn("snesrecomp_desktop_product_apply_output_resolution(w, h)", restore)
        self.assertIn("if (result < 0)", restore)

    def test_only_an_explicit_window_size_step_is_persisted(self):
        staged = self.staged()
        scale = staged[staged.index("void ChangeWindowScale(int scale_step) {"):]
        scale = scale[:scale.index("\n}")]
        self.assertIn("if (scale_step != 0 && new_scale != g_config.window_scale) {", scale)
        self.assertIn("g_config.window_scale = (uint8)new_scale;", scale)
        # Written by the host's existing exit-time config write.
        self.assertIn("g_fullscreen_changed = true;", scale)

    def test_window_placement_is_restored_after_renderer_and_saved_at_exit(self):
        staged = self.staged()
        # After the renderer: an OpenGL renderer can recreate the window.
        self.assertLess(staged.index("UrRestoreWindowPlacement();"),
                        staged.index(seam.RENDERER_READY))
        self.assertLess(staged.index("g_renderer_funcs.Initialize(window)"),
                        staged.index("UrRestoreWindowPlacement();"))
        shutdown = staged[staged.index("static void Shutdown(void) {"):]
        self.assertLess(shutdown.index("UrSaveWindowPlacement();"),
                        shutdown.index("g_volume_changed || g_fullscreen_changed"))
        restore = staged[staged.index("static void UrRestoreWindowPlacement(void) {"):]
        restore = restore[:restore.index("\nstatic void UrSaveWindowPlacement")]
        # Identity by name + bounds via the policy; a miss stays on primary.
        self.assertIn("ur_display_placement_match(name, bounds, candidates, n)", restore)
        self.assertIn("saved_display_missing", restore)
        self.assertIn('strncmp(line, "ur-window-placement-v1", 22) != 0', restore)
        # A saved windowed position is used only if still reachable.
        self.assertIn("ur_display_window_reachable(want, usable, u, 32)", restore)
        save = staged[staged.index("static void UrSaveWindowPlacement(void) {"):]
        save = save[:save.index("\n#else")]
        # Fullscreen/minimized/maximized never overwrite the windowed spot.
        self.assertIn("SDL_WINDOW_FULLSCREEN | SDL_WINDOW_MINIMIZED | SDL_WINDOW_MAXIMIZED", save)
        # Maximized is its own state; the windowed spot under it is kept.
        self.assertIn('fputs("maximized=1\\n", f);', save)
        self.assertIn('else if (strcmp(line, "maximized=1") == 0)', restore)
        self.assertLess(restore.index("ur_display_window_reachable(want, usable, u, 32)"),
                        restore.index("SDL_MaximizeWindow(g_window);"))
        self.assertIn("*c == '\\r' || *c == '\\n' ? ' ' : *c", save)

    def test_only_an_unchosen_window_scale_follows_the_display(self):
        staged = self.staged()
        main = staged[staged.index("int main(void) {"):]
        decide = main.index("g_current_window_scale = (uint8)UrDefaultWindowScale(SDL_GetPrimaryDisplay(), 1);")
        self.assertLess(decide, main.index(seam.DEFAULT_SCALE))
        self.assertIn("  if (g_config.window_scale == 0 &&\n"
                      "      !(g_config.window_width != 0 && g_config.window_height != 0))\n",
                      main[:decide])
        helper = staged[staged.index("static int UrDefaultWindowScale(SDL_DisplayID display, int log) {"):]
        helper = helper[:helper.index("\n}")]
        self.assertIn("SDL_GetDisplayContentScale(display)", helper)
        self.assertIn("ur_display_default_window_scale(", helper)
        self.assertIn("kMaxWindowScale", helper)
        # The launcher opens on the live scale and leaving it alone keeps
        # WindowScale unset, so the default keeps following the display.
        seed = staged[staged.index("static void LauncherSeed"):]
        self.assertIn(": g_current_window_scale;", seed[:seed.index("\n}")])
        commit = staged[staged.index("static void LauncherCommit"):]
        self.assertIn("if (g_config.window_scale != 0 || ls->window_scale != g_current_window_scale)\n"
                      "    g_config.window_scale      = (uint8)ls->window_scale;",
                      commit[:commit.index("\n}")])
        writer = seam.patch_config_writer("void W(void) {\n" + seam.CONFIG_SCALE + "}\n")
        self.assertIn('"WindowScale", "%d", (int)g_config.window_scale);', writer)
        self.assertNotIn(": 3);", writer)
        self.assertEqual(seam.patch_config_writer(writer), writer)
        with self.assertRaisesRegex(ValueError, "diverged"):
            seam.patch_config_writer("void W(void) {}\n")

    def test_an_unchosen_window_size_follows_a_display_scale_change(self):
        staged = self.staged()
        follow = staged[staged.index("static void UrFollowDisplayScale(const char *reason) {"):]
        follow = follow[:follow.index("\n}")]
        # Only a size nobody chose follows, and it is never persisted.
        self.assertLess(follow.index("if (g_config.window_scale != 0 ||"),
                        follow.index("SDL_SetWindowSize"))
        self.assertIn("UrDefaultWindowScale(SDL_GetDisplayForWindow(g_window), 0)", follow)
        self.assertIn("g_current_window_scale = (uint8)scale;", follow)
        self.assertNotIn("g_config.window_scale =", follow)
        self.assertNotIn("g_fullscreen_changed", follow)
        self.assertNotIn("ChangeWindowScale", follow)
        reconcile = staged[staged.index("static void UrDisplayReconcile(const char *reason) {"):]
        # Windowed only, and before reachability and fit are judged.
        self.assertLess(reconcile.index("if (flags & (SDL_WINDOW_MINIMIZED | SDL_WINDOW_MAXIMIZED)) return;"),
                        reconcile.index("UrFollowDisplayScale(reason);"))
        self.assertLess(reconcile.index("UrFollowDisplayScale(reason);"),
                        reconcile.index("ur_display_window_reachable(win, usable, n, 32)"))
        self.assertIn('case SDL_EVENT_WINDOW_DISPLAY_SCALE_CHANGED: UrDisplayReconcile("display_scale_changed");',
                      staged)

    def test_display_changes_missed_during_the_launcher_are_reconciled(self):
        staged = self.staged()
        back = staged[staged.index("static void RunInGameLauncher(void) {"):]
        self.assertIn('SDL_FlushEvent(SDL_QUIT);\n#if SNESRECOMP_SDL3\n  UrDisplayReconcile("launcher_returned");', back)

    def test_vsync_never_waits_on_a_panel_slower_than_the_game(self):
        staged = self.staged()
        vsync = staged[staged.index("static int VSyncInterval(void) {"):]
        vsync = vsync[:vsync.index("\n}\n")]
        # The project policy decides; a slow panel presents without waiting.
        self.assertIn("ur_display_vsync_cannot_carry(panel, g_simulation_hz)", vsync)
        self.assertIn("if (slow) return 0;", vsync)
        # Decoupled presentation and disabled frame delay come first, unchanged.
        self.assertLess(vsync.index("PresentationDecoupled() || g_config.disable_frame_delay"),
                        vsync.index("UrPanelRefresh()"))
        self.assertLess(staged.index(f'#include "{POLICY.as_posix()}"'),
                        staged.index("static int VSyncInterval(void) {"))
        event = staged[staged.index("static void UrDisplayEvent(const SDL_Event *event) {"):]
        event = event[:event.index("\n}\n")]
        for kind in ("SDL_EVENT_WINDOW_DISPLAY_CHANGED", "SDL_EVENT_DISPLAY_DESKTOP_MODE_CHANGED",
                     "SDL_EVENT_WINDOW_ENTER_FULLSCREEN"):
            self.assertIn(kind, event)
        self.assertIn("UrReapplyVsync();", event)

    def test_a_reset_render_device_rebuilds_the_frame_texture(self):
        staged = self.staged()
        event = staged[staged.index("static void UrDisplayEvent(const SDL_Event *event) {"):]
        event = event[:event.index("\n}\n")]
        self.assertIn("case SDL_EVENT_RENDER_DEVICE_RESET:", event)
        self.assertIn("g_ur_render_reset = true;", event)
        draw = staged[staged.index("static void SdlRenderer_BeginDraw"):]
        draw = draw.split("\n}\n")[0]
        # The existing recreate path runs, then the flag is cleared.
        self.assertIn("if (g_ur_render_reset || texture_width != width", draw)
        self.assertLess(draw.index("g_ur_render_reset = false;"),
                        draw.index("SDL_DestroyTexture(g_texture);"))
        self.assertLess(staged.index("static bool g_ur_render_reset;"),
                        staged.index("static void SdlRenderer_BeginDraw"))

    def test_qa11_drawable_witness_is_opt_in_and_after_texture_copy(self):
        staged = self.staged()
        helper = staged[staged.index("static void UrQa11ResizeBeforeDraw(void) {"):]
        self.assertLess(helper.index('HostGetenv("UR_QA11_DRAWABLE_DIR")'),
                        helper.index("SDL_SetWindowSize"))
        self.assertLess(helper.index("if (!g_ur_qa11_drawable_dir"), helper.index("SDL_SetWindowSize"))
        self.assertIn("SDL_SyncWindow(g_window)", helper)
        read = helper[helper.index("static void UrQa11ReadDrawable(void) {"):]
        self.assertLess(read.index("if (!g_ur_qa11_drawable_dir) return;"),
                        read.index("SDL_RenderReadPixels(g_renderer, NULL)"))
        end = staged[staged.index("static void SdlRenderer_EndDraw(void) {"):]
        self.assertLess(end.index("snesrecomp_sdl_render_texture"), end.index("UrQa11ReadDrawable();"))
        self.assertLess(end.index("UrQa11ReadDrawable();"), end.index("SDL_RenderPresent(g_renderer);"))
        for anchor in (seam.DRAWABLE_BEGIN, seam.DRAWABLE_END):
            with self.assertRaisesRegex(ValueError, "diverged"):
                seam.patch_host_main(HOST_STUB.replace(anchor, ""), POLICY)

    def test_alt_enter_is_never_a_modern_menu_key(self):
        staged = self.staged()
        handler = staged[staged.index("static void HandleInput(int keyCode"):]
        handler = handler[:handler.index("\n}")]
        command = handler.index("== kKeys_Fullscreen;")
        self.assertLess(command, handler.index("g_game->product_system_key(keyCode"))
        self.assertIn("if (!ur_window_command && g_game->product_system_key &&", handler)

    def test_exclusive_uses_the_displays_own_desktop_mode(self):
        staged = self.staged()
        self.assertIn("SDL_GetClosestFullscreenDisplayMode(display, desktop->w, desktop->h", staged)
        self.assertIn("SDL_SetWindowFullscreenMode(g_window, &mode)", staged)
        self.assertIn("SDL_SetWindowFullscreenMode(g_window, NULL)", staged)
        # An unavailable exclusive mode is a refusal, never silently borderless.
        apply = staged[staged.index("static int UrApplyFullscreenMode"):]
        apply = apply[:apply.index("\n}\n")]
        self.assertIn("exclusive_unavailable", apply)
        self.assertIn("return 0;", apply)

    def test_display_events_are_observed_in_every_pump_and_never_consumed(self):
        staged = self.staged()
        default = staged[staged.index("  default:\n    UrDisplayEvent(event);"):]
        self.assertTrue(default.split("\n", 2)[2].startswith("    return false;"))
        for event in ("SDL_EVENT_WINDOW_DISPLAY_CHANGED",
                      "SDL_EVENT_WINDOW_DISPLAY_SCALE_CHANGED",
                      "SDL_EVENT_DISPLAY_DESKTOP_MODE_CHANGED",
                      "SDL_EVENT_DISPLAY_ADDED", "SDL_EVENT_DISPLAY_REMOVED"):
            self.assertIn(f"case {event}:", staged)
        # The event we cause ourselves when moding the window is not watched.
        self.assertNotIn("SDL_EVENT_DISPLAY_CURRENT_MODE_CHANGED", staged)
        reconcile = staged[staged.index("static void UrDisplayReconcile"):]
        reconcile = reconcile[:reconcile.index("\nstatic void UrDisplayEvent")]
        self.assertIn("ur_display_window_reachable(win, usable, n, 32)", reconcile)
        self.assertIn("ur_display_window_rescue(", reconcile)
        self.assertIn("ChangeWindowScale(0);", reconcile)

    def test_no_guest_input_or_timing_code_is_reachable(self):
        staged = self.staged()
        start = staged.index(f'#include "{POLICY.as_posix()}"')
        end = staged.index("\n}\n", staged.index("static int VSyncInterval(void) {")) + 3
        vsync = staged[start:end]
        helpers = staged.replace(vsync, "").split(seam.HELPERS_ANCHOR)[0]
        mode = helpers[helpers.index("static int UrApplyFullscreenMode(int display_setting) {"):]
        mode = mode[:mode.index("\n}\n") + 3]
        for forbidden in ("RtlRunFrame", "g_ram", "g_sram", "g_pad_buttons",
                          "g_input_state", "snes_host_clock", "WriteConfigFile"):
            self.assertNotIn(forbidden, helpers, forbidden)
        # Only the exclusive refresh choice reads the guest rate, never writes it.
        self.assertNotIn("g_simulation_hz", helpers.replace(mode, ""))
        self.assertIn("ur_display_exclusive_refresh_pick(rates, n, desktop_hz, g_simulation_hz)",
                      mode)
        self.assertNotIn("g_simulation_hz =", mode)
        # The swap-interval decision only reads the guest rate; it never
        # changes simulation timing.
        self.assertIn("g_simulation_hz", vsync)
        self.assertNotIn("g_simulation_hz =", vsync)
        self.assertNotIn("snes_host_clock", vsync)

    def test_requires_the_options_seam_and_rejects_a_moved_host(self):
        with self.assertRaisesRegex(ValueError, "options_spike"):
            seam.patch_host_main(HOST_STUB.replace(seam.OPTIONS_MARK, "X"), POLICY)
        for needle in (seam.HELPERS_ANCHOR, seam.DEFAULT_BRANCH, seam.OPTIONS_SDL3,
                       seam.LAUNCHER, seam.HOTKEY, seam.CREATED, seam.TICK_ANCHOR,
                       seam.PRODUCT_KEY, seam.SCALE_STEP, seam.EXIT_SAVE,
                       seam.RENDERER_READY, seam.LAUNCHER_RETURN):
            with self.assertRaisesRegex(ValueError, "diverged"):
                seam.patch_host_main(HOST_STUB.replace(needle, ""), POLICY)
        with self.assertRaisesRegex(ValueError, "diverged"):
            seam.patch_host_main(HOST_STUB + seam.CREATED, POLICY)

    def test_plan_requires_the_project_policy_and_never_writes(self):
        with tempfile.TemporaryDirectory() as d:
            game = Path(d) / "game"
            host = game / "snesrecomp/runner/src/desktop/host_main.c"
            host.parent.mkdir(parents=True)
            host.write_text(HOST_STUB, encoding="utf-8")
            launcher = game / "recomp-ui/src/common/launcher_platform_sdl3.c"
            launcher.parent.mkdir(parents=True)
            launcher_stub = "static bool open(void) {\n" + seam.LAUNCHER_GL + "}\n"
            launcher.write_text(launcher_stub, encoding="utf-8")
            config = game / "snesrecomp/runner/src/desktop/mmx_config.c"
            config_stub = "void W(void) {\n" + seam.CONFIG_SCALE + "}\n"
            config.write_text(config_stub, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "display policy"):
                seam.plan(game, Path(d) / "no-ur-root")
            [(path, before, after), (lpath, lbefore, lafter),
             (cpath, cbefore, cafter)] = seam.plan(game, ROOT)
            self.assertEqual((cpath, cbefore), (config, config_stub))
            self.assertIn(seam.MARK, cafter)
            self.assertEqual(config.read_text(encoding="utf-8"), config_stub)
            self.assertEqual((path, before), (host, HOST_STUB))
            self.assertIn(seam.MARK, after)
            self.assertEqual(host.read_text(encoding="utf-8"), HOST_STUB)
            self.assertEqual((lpath, lbefore), (launcher, launcher_stub))
            self.assertEqual(launcher.read_text(encoding="utf-8"), launcher_stub)
            # A context older than GL 3 is torn down and the open fails, so
            # the launcher returns UNAVAILABLE instead of drawing.
            guard = lafter[lafter.index(seam.MARK):]
            self.assertIn('SDL_GL_GetProcAddress("glGetString")', guard)
            self.assertIn("if (major < 3) {", guard)
            self.assertLess(guard.index("SDL_GL_DestroyContext(p->gl);"),
                            guard.index("return false;"))
            self.assertLess(lafter.index(seam.MARK), lafter.index("SDL_GL_SetSwapInterval(1);"))
            self.assertEqual(seam.patch_launcher_platform(lafter), lafter)
            with self.assertRaisesRegex(ValueError, "diverged"):
                seam.patch_launcher_platform("static bool open(void) {}\n")

    def test_runner_is_fail_closed(self):
        self.assertEqual(runner.verify_log(acceptance_log())["offscreen_rescue"], "pass")
        skipped = runner.verify_log(acceptance_log(skip_rescue=True))
        self.assertEqual(skipped["offscreen_rescue"], "not_exercised")
        with self.assertRaisesRegex(ValueError, "failed"):
            runner.verify_log(acceptance_log(fail="borderless_to_exclusive"))
        with self.assertRaisesRegex(ValueError, "single pass"):
            runner.verify_log(acceptance_log(result="fail"))
        with self.assertRaisesRegex(ValueError, "differ"):
            runner.verify_log(acceptance_log().replace("step=borderless pass", "step=x pass"))
        with self.assertRaisesRegex(ValueError, "menu confirm"):
            runner.verify_log(acceptance_log() +
                              "UR_BALDOSA_MODERN_ROOT stock_requested players=1\n")
        with self.assertRaisesRegex(ValueError, "exclusive"):
            runner.verify_log("\n".join(
                l for l in acceptance_log().splitlines()
                if "fullscreen_mode=exclusive" not in l))

    def test_exclusive_refresh_choice_is_checked(self):
        even = REFRESH_DESKTOP.replace("choice=desktop desktop_hz=60.000",
                                       "choice=even desktop_hz=144.000")
        self.assertEqual(runner.verify_refresh(acceptance_log(refresh=even), forced=True), "even")
        none_offered = REFRESH_DESKTOP.replace("desktop_hz=60.000", "desktop_hz=144.000")
        self.assertEqual(runner.verify_refresh(acceptance_log(refresh=none_offered), forced=True),
                         "not_exercised")
        with self.assertRaisesRegex(ValueError, "forced desktop refresh"):
            runner.verify_refresh(acceptance_log(), forced=True)
        with self.assertRaisesRegex(ValueError, "not even"):
            runner.verify_refresh(acceptance_log(refresh=even.replace(
                "chosen_hz=60.000", "chosen_hz=144.000")), forced=True)
        with self.assertRaisesRegex(ValueError, "even desktop refresh was replaced"):
            runner.verify_refresh(acceptance_log(refresh=REFRESH_DESKTOP.replace(
                "choice=desktop", "choice=even")), forced=False)
        with self.assertRaisesRegex(ValueError, "without a refresh choice"):
            runner.verify_log(acceptance_log(refresh="UR_DISPLAY other"))

    def test_explicit_output_uses_physical_pixels_and_real_mode_readback(self):
        staged = self.staged()
        self.assertIn("(double)mode->w * mode->pixel_density", staged)
        self.assertIn("mw != w || mh != h", staged)
        self.assertIn("SDL_GetCurrentDisplayMode(display)", staged)
        self.assertIn("SDL_GetWindowSizeInPixels(g_window, &ww, &wh)", staged)
        apply = staged[staged.index("int snesrecomp_desktop_product_apply_output_resolution"):]
        self.assertLess(apply.index("UrOutputSelectExplicit(w, h, 0, &candidate)"),
                        apply.index("g_ur_output_w = w;"))
        self.assertIn("SDL_SetWindowFullscreenMode(g_window, &previous_mode)", apply)
        self.assertIn("UrOutputLiveMatches(old_w, old_h)", apply)
        self.assertEqual(runner.verify_log(acceptance_log())["distinct_output_resolution"], "pass")
        same = acceptance_log().replace("requested=1280x720 native=1920x1080 alternate=1",
                                        "requested=1920x1080 native=1920x1080 alternate=0")
        self.assertEqual(runner.verify_log(same)["distinct_output_resolution"], "not_exercised")
        with self.assertRaisesRegex(ValueError, "invalid output"):
            runner.verify_log(same.replace("alternate=0", "alternate=1"))
        with self.assertRaisesRegex(ValueError, "differ"):
            runner.verify_log(acceptance_log().replace("step=explicit_output", "step=missing"))
        with self.assertRaisesRegex(ValueError, "failed"):
            runner.verify_log(acceptance_log().replace("step=explicit_output pass=1",
                                                       "step=explicit_output pass=0"))

    def test_exclusive_mode_prefers_an_even_refresh(self):
        staged = self.staged()
        mode = staged[staged.index("static int UrApplyFullscreenMode(int display_setting) {"):]
        mode = mode[:mode.index("\n}\n")]
        # Only modes at the desktop's own size and density are candidates.
        self.assertIn("modes[i]->w == desktop->w && modes[i]->h == desktop->h &&", mode)
        self.assertIn("modes[i]->pixel_density == desktop->pixel_density", mode)
        # An even pick skips the closest-to-desktop lookup; otherwise unchanged.
        self.assertIn("(!even && !SDL_GetClosestFullscreenDisplayMode(", mode)
        self.assertLess(mode.index("UR_DISPLAY exclusive_refresh choice=%s"),
                        mode.index("UR_DISPLAY fullscreen_mode=exclusive display=%u mode=%dx%d@%.3f"))
        self.assertIn('HostGetenv("UR_DISPLAY_DESKTOP_HZ_OVERRIDE")', mode)
        self.assertIn("SDL_free(modes);", mode)

    def test_policy_contract_compiles_as_c_and_cpp(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "display-policy-test"
            subprocess.run(
                ["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic",
                 "-I", str(ROOT / "native" / "product"),
                 str(ROOT / "tests" / "native" / "display_window_lifecycle_policy_test.cpp"),
                 "-o", str(exe)],
                check=True)
            subprocess.run([str(exe)], check=True)
            c_file = Path(d) / "c99.c"
            c_file.write_text(
                '#include "display_window_lifecycle_policy.h"\n'
                "int main(void) {\n"
                "  UrDisplayRect d = {0, 0, 100, 100}, w = {0, 0, 50, 50};\n"
                "  return ur_display_window_reachable(w, &d, 1, 32) ? 0 : 1;\n"
                "}\n", encoding="utf-8")
            subprocess.run(
                ["gcc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-pedantic",
                 "-Wconversion", "-I", str(ROOT / "native" / "product"),
                 str(c_file), "-o", str(Path(d) / "c99")],
                check=True)
            subprocess.run([str(Path(d) / "c99")], check=True)

    def test_default_scale_runner_handles_invalid_and_extreme_dpi(self):
        # The Python acceptance oracle must agree with the C helper's
        # nonfinite rejection and pre-conversion clamping, including bad caps.
        policy = scale_runner.policy_scale
        assert policy(float("inf"), 320, 240, 0, 0, 10) == 2
        assert policy(float("nan"), 320, 240, 0, 0, 10) == 2
        assert policy(3.0e9, 320, 240, 0, 0, 10) == 10
        assert policy(3.0e9, 320, 240, 0, 0, 1) == 2
        assert policy(3.0, 320, 240, 0, 0, 1) == 2

    def test_default_scale_runner_mirrors_the_policy(self):
        cases = [(c, bw, bh, uw, uh, m)
                 for c in (0.0, -1.0, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 6.0, 3.0e9)
                 for bw, bh in ((320, 240), (427, 240))
                 for uw, uh in ((0, 0), (1024, 728), (1920, 1040), (2560, 1400),
                                (3840, 2120), (7680, 4280))
                 for m in (10, 3, 1)]
        # Bound the former O(max_scale) decrement path and 64-bit product
        # overflow at the native boundary, without real monitor hardware.
        cases.extend([
            (3.0e9, 320, 240, 3840, 2160, 2147483647),
            (3.0e9, 2147483647, 2147483647, 3840, 2160, 2147483647),
            (3.0, 0, 240, 3840, 2160, 10),
        ])
        with tempfile.TemporaryDirectory() as d:
            c_file = Path(d) / "scale.c"
            rows = ",\n".join(f"{{{c}f,{bw},{bh},{uw},{uh},{m}}}"
                               for c, bw, bh, uw, uh, m in cases)
            c_file.write_text(
                '#include <stdio.h>\n#include "display_window_lifecycle_policy.h"\n'
                "static const struct { float c; int bw, bh, uw, uh, m; } k[] = {\n"
                + rows + "};\nint main(void) {\n"
                "  for (unsigned i = 0; i < sizeof k / sizeof k[0]; i++)\n"
                "    printf(\"%d\\n\", ur_display_default_window_scale(k[i].c, k[i].bw,"
                " k[i].bh, k[i].uw, k[i].uh, k[i].m));\n  return 0;\n}\n",
                encoding="utf-8")
            exe = Path(d) / "scale"
            subprocess.run(["gcc", "-std=c99", "-I", str(ROOT / "native" / "product"),
                            str(c_file), "-o", str(exe)], check=True)
            native = subprocess.run([str(exe)], check=True, capture_output=True,
                                    text=True).stdout.split()
        self.assertEqual([int(v) for v in native],
                         [scale_runner.policy_scale(*case) for case in cases])


if __name__ == "__main__":
    unittest.main()
