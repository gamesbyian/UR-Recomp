#!/usr/bin/env python3
"""Stage SDL3 display/window lifecycle hardening into the pinned Baldosa host.

SDL3 removed SDL2's ``SDL_WINDOW_FULLSCREEN_DESKTOP``: a fullscreen window is
borderless desktop fullscreen unless the host first hands it a concrete mode
with ``SDL_SetWindowFullscreenMode``. The pinned host and the Modern Options
seam only ever call ``SDL_SetWindowFullscreen(window, true)``, so the Display
setting's exclusive FULLSCREEN (2) was indistinguishable from BORDERLESS (1)
in the SDL3 Windows product, and switching between them changed nothing.

This disposable-checkout patch adds, using the project-owned
``native/product/display_window_lifecycle_policy.h`` for every decision:

* ``UrApplyFullscreenMode``: before every fullscreen transition (Options
  seam, in-game launcher, the framework's Alt+Enter key and window
  creation) give the window the closest exclusive mode to its display's
  desktop mode for setting 2, or clear it for 1/0. A display that offers no
  such mode makes the Options seam report a refusal, which it already rolls
  back; at start-up the window stays borderless and says so;
* display events, handled in ``HandleDeviceEvent``'s default branch so the
  main, overlay and netplay pumps all see them: an exclusive window that
  lands on another display, or whose desktop mode changes, is re-moded for
  that display; a windowed window left unreachable after a monitor change
  is moved back onto the primary display; after a DPI change a window that
  no longer fits is re-clamped through the framework's ``ChangeWindowScale``;
* ``SNESRECOMP_UR_DISPLAY_LIFECYCLE_ACCEPTANCE=1|exit`` (SDL3 only): drives
  windowed/borderless/exclusive transitions through the real Options seam
  and Alt+Enter command, then an unreachable-window rescue, with fail-closed
  ``UR_DISPLAY_ACCEPT`` lines. Inert unless set.

Guest, simulation, input, timing and pacing are untouched. Must run after
``baldosa_modern_options_spike.py``. Guarded, atomic and idempotent.
"""
from __future__ import annotations

import argparse
from pathlib import Path

MARK = "UR_BALDOSA_SDL_DISPLAY_LIFECYCLE"
POLICY = "native/product/display_window_lifecycle_policy.h"
OPTIONS_MARK = "UR_BALDOSA_MODERN_OPTIONS"

HELPERS_ANCHOR = "static bool HandleDeviceEvent(const SDL_Event *event) {\n"

DEFAULT_BRANCH = (
    "      HandleGamepadInput(gi, raw_buttons[event->jbutton.button],\n"
    "                         event->type == SDL_JOYBUTTONDOWN);\n"
    "    }\n"
    "    return true;\n"
    "  default:\n"
    "    return false;\n"
)
DEFAULT_BRANCH_NEW = DEFAULT_BRANCH.replace(
    "  default:\n    return false;\n",
    "  default:\n"
    "    UrDisplayEvent(event);  /* " + MARK + ": observe, never consume */\n"
    "    return false;\n")

OPTIONS_SDL3 = (
    "    const int fullscreen_applied = SDL_SetWindowFullscreen(g_window, want != 0) ? 1 : 0;\n"
)
OPTIONS_SDL3_NEW = (
    "    /* " + MARK + ": SDL3 needs the mode decided before every transition. */\n"
    "    const int fullscreen_applied = UrApplyFullscreenMode(g_config.fullscreen) &&\n"
    "        SDL_SetWindowFullscreen(g_window, want != 0) ? 1 : 0;\n"
)

LAUNCHER = (
    "    g_win_flags = (g_win_flags & ~fs_mask) | want;\n"
    "    SDL_SetWindowFullscreen(g_window, want);\n"
)
LAUNCHER_NEW = (
    "    g_win_flags = (g_win_flags & ~fs_mask) | want;\n"
    "    UrApplyFullscreenMode(g_config.fullscreen);  /* " + MARK + " */\n"
    "    SDL_SetWindowFullscreen(g_window, want);\n"
)

HOTKEY = (
    "      g_win_flags ^= SNESRECOMP_SDL_WINDOW_FULLSCREEN_DESKTOP;\n"
    "      SDL_SetWindowFullscreen(g_window, g_win_flags & SNESRECOMP_SDL_WINDOW_FULLSCREEN_DESKTOP);\n"
)
HOTKEY_NEW = (
    "      g_win_flags ^= SNESRECOMP_SDL_WINDOW_FULLSCREEN_DESKTOP;\n"
    "      /* " + MARK + ": this key moves between windowed and BORDERLESS;\n"
    "       * never re-enter an exclusive mode left from an earlier setting. */\n"
    "      UrApplyFullscreenMode(1);\n"
    "      SDL_SetWindowFullscreen(g_window, g_win_flags & SNESRECOMP_SDL_WINDOW_FULLSCREEN_DESKTOP);\n"
)

# The framework's window-size keys (Ctrl+Up/Down, Ctrl+wheel) change only the
# live scale; config.ini kept the old WindowScale, so the size was forgotten.
SCALE_STEP = (
    "  int new_scale = IntMax(IntMin(g_current_window_scale + scale_step, max_scale), 1);\n"
    "  g_current_window_scale = new_scale;\n"
)
SCALE_STEP_NEW = SCALE_STEP + (
    "  /* " + MARK + ": a player's explicit size step is remembered at exit.\n"
    "   * A re-clamp (step 0, after a display or DPI change) is not a choice. */\n"
    "  if (scale_step != 0 && new_scale != g_config.window_scale) {\n"
    "    g_config.window_scale = (uint8)new_scale;\n"
    "    g_fullscreen_changed = true;  /* the host's persist-display-at-exit flag */\n"
    "  }\n"
)

CREATED = "  g_window = window;\n"
CREATED_NEW = (
    "  g_window = window;\n"
    "  /* " + MARK + ": a window created fullscreen is borderless in SDL3. */\n"
    "  if (g_config.fullscreen == 2 && !UrApplyFullscreenMode(2))\n"
    "    printf(\"UR_DISPLAY startup exclusive unavailable; staying borderless\\n\");\n"
)

# After the renderer has the window: an OpenGL renderer can recreate it, which
# drops a position set earlier.
RENDERER_READY = "  g_audio_mutex = SDL_CreateMutex();\n"
RENDERER_READY_NEW = (
    "  UrRestoreWindowPlacement();  /* " + MARK + ": back on the display it was on */\n"
    "  UrRestoreBootOutputResolution();\n"
    + RENDERER_READY
)

# The in-game launcher's own event loop drains display events too: a monitor
# removed or rescaled while it was open is reconciled when it returns.
LAUNCHER_RETURN = "  SDL_FlushEvent(SDL_QUIT);\n"
LAUNCHER_RETURN_NEW = LAUNCHER_RETURN + (
    "#if SNESRECOMP_SDL3\n"
    "  UrDisplayReconcile(\"launcher_returned\");  /* " + MARK + " */\n"
    "#endif\n"
)

# The default window size. Windows makes the host per-monitor DPI aware and
# SDL3 window sizes are pixels, so the framework's fixed default (scale 2,
# 640x480) was a postage stamp on a 200% or 4K panel. Only a scale nobody
# chose (WindowScale = 0, no WindowWidth/Height) follows the display.
DEFAULT_SCALE = (
    "  bool custom_size = g_config.window_width != 0 && g_config.window_height != 0;\n"
    "  int window_width = custom_size ? g_config.window_width :\n"
)
DEFAULT_SCALE_NEW = (
    "#if SNESRECOMP_SDL3\n"
    "  /* " + MARK + ": an unset scale follows the display's DPI. */\n"
    "  if (g_config.window_scale == 0 &&\n"
    "      !(g_config.window_width != 0 && g_config.window_height != 0))\n"
    "    g_current_window_scale = (uint8)UrDefaultWindowScale(SDL_GetPrimaryDisplay(), 1);\n"
    "#endif\n"
    + DEFAULT_SCALE
)

# The in-game launcher seeded an unset scale as a literal 2 and committed it,
# shrinking a display-sized window and turning the default into a choice.
LAUNCHER_SEED = "  ls->window_scale  = g_config.window_scale ? g_config.window_scale : 2;\n"
LAUNCHER_SEED_NEW = (
    "  ls->window_scale  = g_config.window_scale ? g_config.window_scale\n"
    "                    : g_current_window_scale;  /* " + MARK + " */\n"
)
LAUNCHER_COMMIT = "  g_config.window_scale        = (uint8)ls->window_scale;\n"
LAUNCHER_COMMIT_NEW = (
    "  /* " + MARK + ": leaving the seeded default alone keeps it a default. */\n"
    "  if (g_config.window_scale != 0 || ls->window_scale != g_current_window_scale)\n"
    "    g_config.window_scale      = (uint8)ls->window_scale;\n"
)

# The swap interval. Presents are one per simulated frame and the host drops
# simulation it falls behind on, so waiting for a panel slower than the
# guest (a 50 Hz TV) ran the game itself at the panel's rate (83% at 50 Hz).
VSYNC = (
    "static int VSyncInterval(void) {\n"
    "  if (PresentationDecoupled() || g_config.disable_frame_delay) return 0;\n"
)


def vsync_new(policy: Path) -> str:
    return (
        f'#include "{policy.as_posix()}"  /* {MARK} */\n'
        "/* " + MARK + ": the panel's refresh, or a test-only override. */\n"
        "static int g_ur_vsync_panel_slow = -1;\n"
        "static double UrPanelRefresh(void) {\n"
        "  const char *forced = HostGetenv(\"UR_DISPLAY_REFRESH_OVERRIDE\");\n"
        "  return forced && *forced ? atof(forced) : DisplayRefresh();\n"
        "}\n"
        + VSYNC +
        "  /* " + MARK + ": never let the panel's vblank slow the game itself. */\n"
        "  {\n"
        "    const double panel = UrPanelRefresh();\n"
        "    const int slow = ur_display_vsync_cannot_carry(panel, g_simulation_hz);\n"
        "    if (slow != g_ur_vsync_panel_slow) {\n"
        "      g_ur_vsync_panel_slow = slow;\n"
        "      printf(\"UR_DISPLAY vsync panel_hz=%.3f guest_hz=%.4f wait=%s\\n\", panel,\n"
        "             g_simulation_hz, slow ? \"no\" : \"setting\");\n"
        "    }\n"
        "    if (slow) return 0;\n"
        "  }\n"
    )

# SDL3's D3D11 renderer frees every texture's GPU data when the device is
# lost (driver update, GPU timeout, hybrid-GPU monitor switch) and then
# sends SDL_EVENT_RENDER_DEVICE_RESET. The host kept locking its frame
# texture, which then always fails: a black window for the rest of the run.
BEGIN_DRAW = (
    "  if (texture_width != width || texture_height != height) {\n"
    "    SDL_DestroyTexture(g_texture);\n"
)
BEGIN_DRAW_NEW = (
    "  /* " + MARK + ": a reset render device left this texture without GPU data. */\n"
    "  if (g_ur_render_reset || texture_width != width || texture_height != height) {\n"
    "    if (g_ur_render_reset)\n"
    "      printf(\"UR_DISPLAY render_device_reset texture_recreated=%dx%d\\n\", width, height);\n"
    "    g_ur_render_reset = false;\n"
    "    SDL_DestroyTexture(g_texture);\n"
)


# Opt-in, bounded renderer readback for the existing native QA11 route.
# No input injection, guest timing changes, or default capture.
DRAWABLE_BEGIN = "static void SdlRenderer_BeginDraw(int width, int height, uint8 **pixels, int *pitch) {\n"
DRAWABLE_END = (
    "  snesrecomp_sdl_render_texture(g_renderer, g_texture, &g_sdl_renderer_rect,\n"
    "                                &g_sdl_present_rect);\n"
    "  SDL_RenderPresent(g_renderer);\n"
)
DRAWABLE_HELPER = r'''
#if SNESRECOMP_SDL3
static const char *g_ur_qa11_drawable_dir;
static unsigned g_ur_qa11_witness_a, g_ur_qa11_witness_b;
static unsigned g_ur_qa11_resize_at, g_ur_qa11_restore_at;

static void UrQa11ResizeBeforeDraw(void) {
  static bool initialized;
  static unsigned resized, restored;
  if (!initialized) {
    initialized = true;
    const char *dir = HostGetenv("UR_QA11_DRAWABLE_DIR");
    const char *frames = HostGetenv("UR_QA11_DRAWABLE_FRAMES");
    char trailing;
    if (dir && *dir && frames &&
        sscanf(frames, "%u,%u,%u,%u%c", &g_ur_qa11_witness_a,
               &g_ur_qa11_witness_b, &g_ur_qa11_resize_at,
               &g_ur_qa11_restore_at, &trailing) == 4 &&
        g_ur_qa11_witness_a >= 2528 && g_ur_qa11_witness_b <= 4096 &&
        g_ur_qa11_witness_a < g_ur_qa11_witness_b &&
        ((!g_ur_qa11_resize_at && !g_ur_qa11_restore_at) ||
         (g_ur_qa11_witness_a < g_ur_qa11_resize_at &&
          g_ur_qa11_resize_at < g_ur_qa11_witness_b &&
          g_ur_qa11_witness_b < g_ur_qa11_restore_at &&
          g_ur_qa11_restore_at <= 4300)))
      g_ur_qa11_drawable_dir = dir;
  }
  if (!g_ur_qa11_drawable_dir || !g_ur_qa11_resize_at) return;
  const unsigned frame = g_present_frame;
  const bool narrow = frame == g_ur_qa11_resize_at && !resized;
  const bool wide = frame == g_ur_qa11_restore_at && !restored;
  if (!narrow && !wide) return;
  if (narrow) resized = 1;
  if (wide) restored = 1;
  const int w = narrow ? 640 : 768, h = narrow ? 480 : 432;
  int before_w = 0, before_h = 0, after_w = 0, after_h = 0;
  const bool before = SDL_GetWindowSize(g_window, &before_w, &before_h);
  const bool set = SDL_SetWindowSize(g_window, w, h);
  const bool sync = set && SDL_SyncWindow(g_window);
  const bool after = SDL_GetWindowSize(g_window, &after_w, &after_h);
  printf("UR_QA11_RESIZE frame=%u before=%dx%d after=%dx%d ok=%d\n",
         frame, before_w, before_h, after_w, after_h,
         before && sync && after && after_w == w && after_h == h ? 1 : 0);
}

/* Read the renderer backbuffer after the real texture copy and before
 * SDL_RenderPresent invalidates it. This is not a monitor photograph. */
static void UrQa11ReadDrawable(void) {
  static unsigned seen_a, seen_b;
  const unsigned frame = g_present_frame;
  if (!g_ur_qa11_drawable_dir) return;
  if (frame == g_ur_qa11_witness_a && !seen_a) seen_a = 1;
  else if (frame == g_ur_qa11_witness_b && !seen_b) seen_b = 1;
  else return;
  int w = 0, h = 0, ww = 0, wh = 0;
  SdlRenderer_GetOutputSize(&w, &h);
  if (!SDL_GetWindowSize(g_window, &ww, &wh)) return;
  SDL_Surface *raw = SDL_RenderReadPixels(g_renderer, NULL);
  if (!raw) return;
  SDL_Surface *rgb = SDL_ConvertSurface(raw, SDL_PIXELFORMAT_ARGB8888);
  SDL_DestroySurface(raw);
  if (!rgb) return;
  if (rgb->w == w && rgb->h == h && w > 0 && h > 0) {
    char path[1024];
    int n = snprintf(path, sizeof(path), "%s/drawable-%u.ppm",
                     g_ur_qa11_drawable_dir, frame);
    if (n > 0 && (size_t)n < sizeof(path)) {
      WritePpm(path, rgb->pixels, rgb->pitch, w, h, frame, false);
      printf("UR_QA11_DRAWABLE frame=%u window=%dx%d drawable=%dx%d rect=%d,%d,%d,%d\n",
             frame, ww, wh, w, h, g_sdl_present_rect.x, g_sdl_present_rect.y,
             g_sdl_present_rect.w, g_sdl_present_rect.h);
    }
  }
  SDL_DestroySurface(rgb);
}
#endif
'''
DRAWABLE_BEGIN_NEW = DRAWABLE_HELPER + DRAWABLE_BEGIN + (
    "#if SNESRECOMP_SDL3\n  UrQa11ResizeBeforeDraw();\n#endif\n"
)
DRAWABLE_END_NEW = DRAWABLE_END.replace(
    "  SDL_RenderPresent(g_renderer);\n",
    "#if SNESRECOMP_SDL3\n  UrQa11ReadDrawable();\n#endif\n"
    "  SDL_RenderPresent(g_renderer);\n",
)

# The host's own clean-exit config write; the window still exists here.
EXIT_SAVE = (
    "  /* A volume or fullscreen change made with the keys survives the session,\n"
    "   * like the launcher's. */\n"
)
EXIT_SAVE_NEW = (
    "  UrSaveWindowPlacement();  /* " + MARK + " */\n" + EXIT_SAVE
)

# Staged by baldosa_product_pause_spike.py: product keys come first and get
# no modifiers, so a visible Modern root took Alt+Enter's Return as CONFIRM.
PRODUCT_KEY = (
    "static void HandleInput(int keyCode, int keyMod, bool pressed) {\n"
    "  if (g_game->product_system_key &&\n"
    "      g_game->product_system_key(keyCode, pressed ? 1 : 0)) return;\n"
)
PRODUCT_KEY_NEW = (
    "static void HandleInput(int keyCode, int keyMod, bool pressed) {\n"
    "  /* " + MARK + ": the window command (Alt+Enter) always reaches the\n"
    "   * framework; it is never a Modern menu confirm. */\n"
    "  const bool ur_window_command =\n"
    "      FindCmdForSdlKey(keyCode, (SDL_Keymod)keyMod) == kKeys_Fullscreen;\n"
    "  if (!ur_window_command && g_game->product_system_key &&\n"
    "      g_game->product_system_key(keyCode, pressed ? 1 : 0)) return;\n"
)

TICK_ANCHOR = "    OverlaySelftestPadMainTick(frameCtr);\n"
TICK_NEW = TICK_ANCHOR + (
    "    UrDisplayLifecycleAcceptanceTick();  /* " + MARK + " */\n"
    "    UrDisplayPlacementSmokeTick();\n")


def helpers(policy: Path) -> str:
    return (
        "/* " + MARK + ": display/window lifecycle over the existing window.\n"
        " * Decisions live in the project-owned policy header. */\n"
        f'#include "{policy.as_posix()}"\n'
        + HELPERS + ACCEPTANCE + "\n"
    )


HELPERS = r'''static unsigned g_ur_display_reconciles;
#if SNESRECOMP_SDL3
/* Zero pair means Native. Explicit dimensions are physical pixels, not SDL
 * logical window units or the guest raster. */
static int g_ur_output_w, g_ur_output_h;
static int g_ur_boot_output_w, g_ur_boot_output_h;
void snesrecomp_desktop_product_stage_boot_output(int w, int h) {
  if (!g_window && ((w == 0 && h == 0) || (w > 0 && h > 0))) {
    g_ur_boot_output_w = w;
    g_ur_boot_output_h = h;
  }
}
void snesrecomp_desktop_product_forget_windowed_output(void) {
  if (g_config.fullscreen != 2) g_ur_output_w = g_ur_output_h = 0;
}
static bool UrOutputModePixels(const SDL_DisplayMode *mode, int *w, int *h) {
  if (!mode) return false;
  const double pw = (double)mode->w * mode->pixel_density;
  const double ph = (double)mode->h * mode->pixel_density;
  if (!(pw >= 1.0 && ph >= 1.0 && pw <= 2147483646.5 && ph <= 2147483646.5))
    return false;
  *w = (int)(pw + 0.5);
  *h = (int)(ph + 0.5);
  return true;
}
/* Current monitor catalog. Capacity counts width/height/millihertz triples.
 * A zero-capacity query returns the count; the caller owns the buffer. */
int snesrecomp_desktop_product_output_modes(int *triples, int capacity) {
  if (!g_window || capacity < 0 || (!triples && capacity)) return -1;
  const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
  int count = 0, n = 0;
  SDL_DisplayMode **modes = display ? SDL_GetFullscreenDisplayModes(display, &count) : NULL;
  if (!modes) return -1;
  for (int i = 0; i < count; ++i) {
    int w, h;
    if (!UrOutputModePixels(modes[i], &w, &h)) continue;
    if (triples && n < capacity) {
      const double mhz = (double)modes[i]->refresh_rate * 1000.0;
      triples[3 * (size_t)n] = w;
      triples[3 * (size_t)n + 1] = h;
      triples[3 * (size_t)n + 2] =
          mhz > 0 && mhz <= 2147483646.5 ? (int)(mhz + 0.5) : 0;
    }
    ++n;
  }
  SDL_free(modes);
  return n;
}
static bool UrOutputSelectExplicit(int w, int h, double guest_hz, SDL_DisplayMode *out) {
  const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
  const SDL_DisplayMode *desktop = display ? SDL_GetDesktopDisplayMode(display) : NULL;
  if (!desktop) return false;
  const double target = desktop->refresh_rate;
  const bool prefer_even = target > 0 && guest_hz > 0 &&
      !ur_display_refresh_even(target, guest_hz);
  int count = 0, best = -1;
  bool best_even = false;
  double best_distance = 0;
  SDL_DisplayMode **modes = SDL_GetFullscreenDisplayModes(display, &count);
  for (int i = 0; modes && i < count; ++i) {
    int mw, mh;
    if (!UrOutputModePixels(modes[i], &mw, &mh) || mw != w || mh != h) continue;
    const double hz = modes[i]->refresh_rate;
    const bool even = prefer_even && ur_display_refresh_even(hz, guest_hz);
    const double distance = target > 0 && hz <= 0 ? DBL_MAX :
        target <= 0 ? 0 : hz > target ? hz - target : target - hz;
    if (best < 0 || (even && !best_even) ||
        (even == best_even && (even ? hz > modes[best]->refresh_rate :
         distance < best_distance ||
         (distance == best_distance && hz > modes[best]->refresh_rate)))) {
      best = i;
      best_even = even;
      best_distance = distance;
    }
  }
  if (best >= 0) *out = *modes[best];
  SDL_free(modes);
  return best >= 0;
}
static bool UrOutputLiveMatches(int w, int h) {
  int mw, mh, dw, dh, ww, wh;
  const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
  return display && (SDL_GetWindowFlags(g_window) & SDL_WINDOW_FULLSCREEN) &&
      UrOutputModePixels(SDL_GetWindowFullscreenMode(g_window), &mw, &mh) &&
      UrOutputModePixels(SDL_GetCurrentDisplayMode(display), &dw, &dh) &&
      SDL_GetWindowSizeInPixels(g_window, &ww, &wh) &&
      mw == w && mh == h && dw == w && dh == h && ww == w && wh == h;
}
#endif
/* Give the window an exclusive mode for its current display (setting 2) or
 * clear it (0/1). Returns 0 only when exclusive was wanted and impossible. */
static int UrApplyFullscreenMode(int display_setting) {
#if SNESRECOMP_SDL3
  if (!g_window) return 1;
  if (ur_display_fullscreen_mode_request(display_setting) == UR_FULLSCREEN_MODE_DESKTOP) {
    if (!SDL_SetWindowFullscreenMode(g_window, NULL)) {
      printf("UR_DISPLAY fullscreen_mode=desktop error=%s\n", SDL_GetError());
      return 0;
    }
    return 1;
  }
  if (g_ur_output_w) {
    SDL_DisplayMode explicit_mode;
    if (!UrOutputSelectExplicit(g_ur_output_w, g_ur_output_h, g_simulation_hz,
                                &explicit_mode) ||
        !SDL_SetWindowFullscreenMode(g_window, &explicit_mode)) {
      printf("UR_DISPLAY explicit_output_unavailable pixels=%dx%d error=%s\n",
             g_ur_output_w, g_ur_output_h, SDL_GetError());
      return 0;
    }
    printf("UR_DISPLAY explicit_output_mode pixels=%dx%d hz=%.3f\n",
           g_ur_output_w, g_ur_output_h, explicit_mode.refresh_rate);
    return 1;
  }
  const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
  const SDL_DisplayMode *desktop = display ? SDL_GetDesktopDisplayMode(display) : NULL;
  SDL_DisplayMode mode;
  /* Between multiples of the guest rate (144 Hz, say) the once-per-frame
   * present judders; an even refresh at the desktop resolution does not. */
  int even = 0;
  if (desktop) {
    const char *forced = HostGetenv("UR_DISPLAY_DESKTOP_HZ_OVERRIDE");  /* test only */
    const double desktop_hz = forced && *forced ? atof(forced) : desktop->refresh_rate;
    int count = 0, n = 0;
    SDL_DisplayMode **modes = SDL_GetFullscreenDisplayModes(display, &count);
    float rates[64];
    int which[64];
    for (int i = 0; modes && i < count && n < 64; i++) {
      if (modes[i]->w == desktop->w && modes[i]->h == desktop->h &&
          modes[i]->pixel_density == desktop->pixel_density) {
        rates[n] = modes[i]->refresh_rate;
        which[n++] = i;
      }
    }
    const int pick = ur_display_exclusive_refresh_pick(rates, n, desktop_hz, g_simulation_hz);
    if (pick >= 0) {
      mode = *modes[which[pick]];
      even = 1;
    }
    printf("UR_DISPLAY exclusive_refresh choice=%s desktop_hz=%.3f guest_hz=%.4f "
           "chosen_hz=%.3f candidates=%d\n", even ? "even" : "desktop", desktop_hz,
           g_simulation_hz, even ? mode.refresh_rate : desktop->refresh_rate, n);
    SDL_free(modes);
  }
  if (!desktop ||
      (!even && !SDL_GetClosestFullscreenDisplayMode(display, desktop->w, desktop->h,
                                                     desktop->refresh_rate,
                                                     desktop->pixel_density > 1.0f, &mode)) ||
      !SDL_SetWindowFullscreenMode(g_window, &mode)) {
    printf("UR_DISPLAY fullscreen_mode=exclusive_unavailable display=%u error=%s\n",
           (unsigned)display, SDL_GetError());
    return 0;
  }
  printf("UR_DISPLAY fullscreen_mode=exclusive display=%u mode=%dx%d@%.3f\n",
         (unsigned)display, mode.w, mode.h, mode.refresh_rate);
  return 1;
#else
  /* SDL2 keeps distinct desktop/exclusive flags; nothing to decide. */
  (void)display_setting;
  return 1;
#endif
}
#if SNESRECOMP_SDL3
/* Live exclusive-only transaction. 1 = applied, 0 = refused with previous
 * output intact, -1 = could not restore it. No config or typed-store write:
 * the eventual Options caller owns persistence. */
int snesrecomp_desktop_product_apply_output_resolution(int w, int h) {
  if (!g_window || g_config.fullscreen != 2 ||
      !(SDL_GetWindowFlags(g_window) & SDL_WINDOW_FULLSCREEN) ||
      !((w == 0 && h == 0) || (w > 0 && h > 0))) return 0;
  const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
  const SDL_DisplayMode *previous = SDL_GetWindowFullscreenMode(g_window);
  int old_w, old_h, target_w = w, target_h = h;
  if (!display || !UrOutputModePixels(previous, &old_w, &old_h)) return 0;
  const SDL_DisplayMode previous_mode = *previous;
  if (!w && !UrOutputModePixels(SDL_GetDesktopDisplayMode(display),
                                &target_w, &target_h)) return 0;
  /* Unsupported explicit requests must not mutate a window at all. */
  SDL_DisplayMode candidate;
  if (w && !UrOutputSelectExplicit(w, h, 0, &candidate)) return 0;
  const int old_request_w = g_ur_output_w, old_request_h = g_ur_output_h;
  g_ur_output_w = w;
  g_ur_output_h = h;
  if (UrApplyFullscreenMode(2) && SDL_SyncWindow(g_window) &&
      UrOutputLiveMatches(target_w, target_h)) return 1;
  g_ur_output_w = old_request_w;
  g_ur_output_h = old_request_h;
  if (SDL_SetWindowFullscreenMode(g_window, &previous_mode) &&
      SDL_SyncWindow(g_window) && UrOutputLiveMatches(old_w, old_h)) return 0;
  printf("UR_DISPLAY explicit_output_rollback_failed\n");
  g_ur_output_w = g_ur_output_h = 0;
  return -1;
}
int snesrecomp_desktop_product_get_output_resolution(int *w, int *h) {
  if (!w || !h || !g_window || g_config.fullscreen != 2) return 0;
  int actual_w, actual_h;
  const SDL_DisplayMode *mode = SDL_GetWindowFullscreenMode(g_window);
  if (!UrOutputModePixels(mode, &actual_w, &actual_h) ||
      !UrOutputLiveMatches(actual_w, actual_h)) return 0;
  if (g_ur_output_w && (g_ur_output_w != actual_w || g_ur_output_h != actual_h))
    return 0;
  if (!g_ur_output_w) {
    int native_w, native_h;
    if (!UrOutputModePixels(SDL_GetDesktopDisplayMode(SDL_GetDisplayForWindow(g_window)),
                           &native_w, &native_h) ||
        actual_w != native_w || actual_h != native_h) return 0;
  }
  *w = g_ur_output_w;
  *h = g_ur_output_h;
  return 1;
}
/* Apply after renderer creation and saved monitor placement. An unavailable
 * request leaves Native intact; never rewrite the typed preference. */
static void UrRestoreBootOutputResolution(void) {
  const int w = g_ur_boot_output_w, h = g_ur_boot_output_h;
  g_ur_boot_output_w = g_ur_boot_output_h = 0;
  if (!w || g_config.fullscreen != 2) return;
  const int result = snesrecomp_desktop_product_apply_output_resolution(w, h);
  if (result < 0) (void)snesrecomp_desktop_product_apply_output_resolution(0, 0);
  printf("UR_DISPLAY boot_output requested=%dx%d result=%d\\n", w, h, result);
}
#else
void snesrecomp_desktop_product_stage_boot_output(int w, int h) { (void)w; (void)h; }
void snesrecomp_desktop_product_forget_windowed_output(void) {}
static void UrRestoreBootOutputResolution(void) {}
int snesrecomp_desktop_product_output_modes(int *triples, int capacity) {
  (void)triples; (void)capacity; return -1;
}
int snesrecomp_desktop_product_apply_output_resolution(int w, int h) {
  (void)w; (void)h; return 0;
}
int snesrecomp_desktop_product_get_output_resolution(int *w, int *h) {
  (void)w; (void)h; return 0;
}
#endif
#if SNESRECOMP_SDL3
/* Test only: the placement smoke's dpi:F mode stands in for a display whose
 * content scale changed at run time. */
static float g_ur_content_scale_override;
/* The framework's default scale (2) on a 100% display, grown with the
 * display's content scale and kept inside its usable area; see
 * ur_display_default_window_scale. */
static int UrDefaultWindowScale(SDL_DisplayID display, int log) {
  float content = display ? SDL_GetDisplayContentScale(display) : 0.0f;
  const char *forced = HostGetenv("UR_DISPLAY_CONTENT_SCALE");  /* test only */
  if (forced && *forced) content = (float)atof(forced);
  if (g_ur_content_scale_override > 0) content = g_ur_content_scale_override;
  SDL_Rect r = {0, 0, 0, 0};
  if (!display || !SDL_GetDisplayUsableBounds(display, &r)) r.w = r.h = 0;
  const char *usable = HostGetenv("UR_DISPLAY_USABLE_OVERRIDE");  /* test only */
  if (usable && sscanf(usable, "%dx%d", &r.w, &r.h) != 2) r.w = r.h = 0;
  const int scale = ur_display_default_window_scale(
      content, WindowBaseWidth(g_snes_width), WindowBaseHeight(), r.w, r.h,
      kMaxWindowScale);
  if (log)
    printf("UR_DISPLAY default_window_scale content_scale=%.2f usable=%dx%d scale=%d\n",
           content, r.w, r.h, scale);
  return scale;
}
/* SDL3 keeps a window's pixel size when it moves to a display with another
 * scale, so a size nobody chose is re-derived for the display it is on now,
 * centred where it was, and never written to config.ini. */
static void UrFollowDisplayScale(const char *reason) {
  if (g_config.window_scale != 0 ||
      (g_config.window_width != 0 && g_config.window_height != 0))
    return;
  const int scale = UrDefaultWindowScale(SDL_GetDisplayForWindow(g_window), 0);
  if (scale == g_current_window_scale) return;
  int x = 0, y = 0, w = 0, h = 0;
  SDL_GetWindowPosition(g_window, &x, &y);
  SDL_GetWindowSize(g_window, &w, &h);
  const int nw = scale * WindowBaseWidth(g_snes_width);
  const int nh = scale * WindowBaseHeight();
  printf("UR_DISPLAY reconcile reason=%s action=follow_dpi scale=%d->%d size=%dx%d\n",
         reason, g_current_window_scale, scale, nw, nh);
  g_current_window_scale = (uint8)scale;
  SDL_SetWindowSize(g_window, nw, nh);
  SDL_SetWindowPosition(g_window, x + (w - nw) / 2, y + (h - nh) / 2);
  SDL_SyncWindow(g_window);
}
#endif
#if SNESRECOMP_SDL3
static void UrDisplayReconcile(const char *reason) {
  ++g_ur_display_reconciles;
  const SDL_WindowFlags flags = SDL_GetWindowFlags(g_window);
  if (flags & SDL_WINDOW_FULLSCREEN) {
    if (g_config.fullscreen != 2) return;
    /* Re-mode only when the window's mode no longer belongs to the display
     * it is on, or that display's desktop mode moved. */
    const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
    const SDL_DisplayMode *have = SDL_GetWindowFullscreenMode(g_window);
    const SDL_DisplayMode *desktop = display ? SDL_GetDesktopDisplayMode(display) : NULL;
    if (g_ur_output_w) {
      int w, h;
      if (have && have->displayID == display &&
          UrOutputModePixels(have, &w, &h) &&
          w == g_ur_output_w && h == g_ur_output_h) return;
      if (UrApplyFullscreenMode(2)) return;
      /* The new monitor may not offer the old resolution. Revert to Native
       * on that monitor without claiming the missing mode applied. */
      const int old_w = g_ur_output_w, old_h = g_ur_output_h;
      g_ur_output_w = g_ur_output_h = 0;
      if (!UrApplyFullscreenMode(2)) {
        g_ur_output_w = old_w;
        g_ur_output_h = old_h;
      }
      return;
    }
    if (have && desktop && have->displayID == display &&
        have->w == desktop->w && have->h == desktop->h)
      return;
    printf("UR_DISPLAY reconcile reason=%s action=remode display=%u\n", reason,
           (unsigned)display);
    UrApplyFullscreenMode(2);
    return;
  }
  if (flags & (SDL_WINDOW_MINIMIZED | SDL_WINDOW_MAXIMIZED)) return;
  UrFollowDisplayScale(reason);
  int count = 0;
  SDL_DisplayID *displays = SDL_GetDisplays(&count);
  if (!displays) return;
  UrDisplayRect usable[16];
  int n = 0;
  for (int i = 0; i < count && n < 16; i++) {
    SDL_Rect r;
    if (SDL_GetDisplayUsableBounds(displays[i], &r)) {
      usable[n].x = r.x; usable[n].y = r.y; usable[n].w = r.w; usable[n].h = r.h;
      n++;
    }
  }
  SDL_free(displays);
  UrDisplayRect win;
  SDL_GetWindowPosition(g_window, &win.x, &win.y);
  SDL_GetWindowSize(g_window, &win.w, &win.h);
  if (n > 0 && !ur_display_window_reachable(win, usable, n, 32)) {
    SDL_Rect r;
    if (!SDL_GetDisplayUsableBounds(SDL_GetPrimaryDisplay(), &r)) return;
    UrDisplayRect target = {r.x, r.y, r.w, r.h};
    UrDisplayRect to = ur_display_window_rescue(win, target);
    printf("UR_DISPLAY reconcile reason=%s action=rescue from=%d,%d to=%d,%d size=%dx%d\n",
           reason, win.x, win.y, to.x, to.y, to.w, to.h);
    if (to.w != win.w || to.h != win.h) SDL_SetWindowSize(g_window, to.w, to.h);
    SDL_SetWindowPosition(g_window, to.x, to.y);
    return;
  }
  const bool custom_size = g_config.window_width != 0 && g_config.window_height != 0;
  SDL_Rect r;
  if (!custom_size && SDL_GetDisplayUsableBounds(SDL_GetDisplayForWindow(g_window), &r)) {
    UrDisplayRect here = {r.x, r.y, r.w, r.h};
    UrDisplayRect size_only = {r.x, r.y, win.w, win.h};
    if (!ur_display_window_fits(size_only, here)) {
      printf("UR_DISPLAY reconcile reason=%s action=rescale size=%dx%d usable=%dx%d\n",
             reason, win.w, win.h, r.w, r.h);
      ChangeWindowScale(0);
    }
  }
}
#endif
/* Window placement across launches: the display (by name + bounds, see
 * ur_display_placement_match) and the last windowed position, in
 * window-placement.txt next to config.ini. Missing, ambiguous or damaged
 * data leaves the window where SDL put it (the primary display). */
#if SNESRECOMP_SDL3
static int g_ur_place_has_window;
static UrDisplayRect g_ur_place_window;
static int UrPlacementPath(char *out, size_t cap) {
  const char *cfg = g_active_config_file;
  const char *slash = NULL;
  if (!cfg || !*cfg) return 0;
  for (const char *c = cfg; *c; ++c) if (*c == '/' || *c == '\\') slash = c;
  const size_t dir = slash ? (size_t)(slash - cfg + 1) : 0;
  if (dir + sizeof("window-placement.txt") > cap) return 0;
  memcpy(out, cfg, dir);
  memcpy(out + dir, "window-placement.txt", sizeof("window-placement.txt"));
  return 1;
}
static int UrUsableDisplays(UrDisplayRect *usable, int cap) {
  int count = 0, n = 0;
  SDL_DisplayID *ids = SDL_GetDisplays(&count);
  for (int i = 0; ids && i < count && n < cap; i++) {
    SDL_Rect r;
    if (SDL_GetDisplayUsableBounds(ids[i], &r)) {
      usable[n].x = r.x; usable[n].y = r.y; usable[n].w = r.w; usable[n].h = r.h; n++;
    }
  }
  SDL_free(ids);
  return n;
}
static void UrRestoreWindowPlacement(void) {
  char path[1100], line[600], name[256] = {0};
  UrDisplayRect bounds = {0, 0, 0, 0};
  int have_bounds = 0, maximized = 0;
  if (!g_window || !UrPlacementPath(path, sizeof(path))) return;
  FILE *f = fopen(path, "rb");
  if (!f) return;
  if (!fgets(line, sizeof(line), f) || strncmp(line, "ur-window-placement-v1", 22) != 0) {
    fclose(f);
    return;
  }
  while (fgets(line, sizeof(line), f)) {
    line[strcspn(line, "\r\n")] = 0;
    if (strncmp(line, "display_name=", 13) == 0)
      snprintf(name, sizeof(name), "%s", line + 13);
    else if (strcmp(line, "maximized=1") == 0)
      maximized = 1;
    else if (sscanf(line, "display_bounds=%d,%d,%d,%d",
                    &bounds.x, &bounds.y, &bounds.w, &bounds.h) == 4)
      have_bounds = 1;
    else if (sscanf(line, "window=%d,%d,%d,%d", &g_ur_place_window.x,
                    &g_ur_place_window.y, &g_ur_place_window.w,
                    &g_ur_place_window.h) == 4)
      g_ur_place_has_window = g_ur_place_window.w > 0 && g_ur_place_window.h > 0;
  }
  fclose(f);
  if (!have_bounds || !name[0]) return;
  int count = 0, n = 0;
  SDL_DisplayID *ids = SDL_GetDisplays(&count);
  UrDisplayIdentity candidates[16];
  SDL_DisplayID candidate_ids[16];
  for (int i = 0; ids && i < count && n < 16; i++) {
    SDL_Rect r;
    if (!SDL_GetDisplayBounds(ids[i], &r)) continue;
    candidates[n].name = SDL_GetDisplayName(ids[i]);
    candidates[n].bounds.x = r.x; candidates[n].bounds.y = r.y;
    candidates[n].bounds.w = r.w; candidates[n].bounds.h = r.h;
    candidate_ids[n++] = ids[i];
  }
  SDL_free(ids);
  const int match = ur_display_placement_match(name, bounds, candidates, n);
  if (match < 0) {
    printf("UR_DISPLAY placement saved_display_missing name=%s\n", name);
    return;
  }
  const SDL_DisplayID target = candidate_ids[match];
  if (SDL_GetWindowFlags(g_window) & SDL_WINDOW_FULLSCREEN) {
    if (SDL_GetDisplayForWindow(g_window) != target) {
      /* Leave fullscreen, move, then re-enter with that display's mode. */
      SDL_SetWindowFullscreen(g_window, false);
      SDL_SyncWindow(g_window);
      SDL_SetWindowPosition(g_window, SDL_WINDOWPOS_CENTERED_DISPLAY(target),
                            SDL_WINDOWPOS_CENTERED_DISPLAY(target));
      SDL_SyncWindow(g_window);
      if (!UrApplyFullscreenMode(g_config.fullscreen)) UrApplyFullscreenMode(1);
      SDL_SetWindowFullscreen(g_window, true);
      SDL_SyncWindow(g_window);
    }
  } else {
    UrDisplayRect usable[16], want;
    const int u = UrUsableDisplays(usable, 16);
    SDL_GetWindowSize(g_window, &want.w, &want.h);
    want.x = g_ur_place_window.x;
    want.y = g_ur_place_window.y;
    if (g_ur_place_has_window && ur_display_window_reachable(want, usable, u, 32))
      SDL_SetWindowPosition(g_window, want.x, want.y);
    else
      SDL_SetWindowPosition(g_window, SDL_WINDOWPOS_CENTERED_DISPLAY(target),
                            SDL_WINDOWPOS_CENTERED_DISPLAY(target));
    SDL_SyncWindow(g_window);
    /* Maximize where it now is: on the saved display, over its saved spot. */
    if (maximized) {
      SDL_MaximizeWindow(g_window);
      SDL_SyncWindow(g_window);
    }
  }
  int x = 0, y = 0;
  SDL_GetWindowPosition(g_window, &x, &y);
  const SDL_WindowFlags restored = SDL_GetWindowFlags(g_window);
  printf("UR_DISPLAY placement restored display=%s fullscreen=%d maximized=%d window=%d,%d\n",
         name, (restored & SDL_WINDOW_FULLSCREEN) ? 1 : 0,
         (restored & SDL_WINDOW_MAXIMIZED) ? 1 : 0, x, y);
}
static void UrSaveWindowPlacement(void) {
  char path[1100];
  SDL_Rect r;
  if (!g_window || !UrPlacementPath(path, sizeof(path))) return;
  const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
  const char *name = display ? SDL_GetDisplayName(display) : NULL;
  if (!name || !*name || !SDL_GetDisplayBounds(display, &r)) return;
  const SDL_WindowFlags flags = SDL_GetWindowFlags(g_window);
  if (!(flags & (SDL_WINDOW_FULLSCREEN | SDL_WINDOW_MINIMIZED | SDL_WINDOW_MAXIMIZED))) {
    SDL_GetWindowPosition(g_window, &g_ur_place_window.x, &g_ur_place_window.y);
    SDL_GetWindowSize(g_window, &g_ur_place_window.w, &g_ur_place_window.h);
    g_ur_place_has_window = 1;
  }
  FILE *f = fopen(path, "wb");
  if (!f) return;
  fputs("ur-window-placement-v1\ndisplay_name=", f);
  for (const char *c = name; *c; ++c) fputc(*c == '\r' || *c == '\n' ? ' ' : *c, f);
  fprintf(f, "\ndisplay_bounds=%d,%d,%d,%d\n", r.x, r.y, r.w, r.h);
  if (g_ur_place_has_window)
    fprintf(f, "window=%d,%d,%d,%d\n", g_ur_place_window.x, g_ur_place_window.y,
            g_ur_place_window.w, g_ur_place_window.h);
  /* A maximized window keeps the earlier windowed spot to come back to. */
  if ((flags & SDL_WINDOW_MAXIMIZED) && !(flags & SDL_WINDOW_FULLSCREEN))
    fputs("maximized=1\n", f);
  const int ok = fclose(f) == 0;
  printf("UR_DISPLAY placement saved=%d display=%s\n", ok, name);
}
/* SNESRECOMP_UR_DISPLAY_PLACEMENT_SMOKE=move:X,Y | maximize | report | launcher
 * | render_reset | dpi:F
 * (test-only, inert unless set): move or maximize the window then quit
 * through the ordinary exit (which saves the placement), report where
 * launch put it and quit, or open the in-game launcher and report after. */
static void UrDisplayPlacementSmokeTick(void) {
  static int mode = -1, frames, tx, ty;
  static float tdpi;
  if (mode < 0) {
    const char *v = HostGetenv("UR_DISPLAY_PLACEMENT_SMOKE");
    mode = !v ? 0 : strcmp(v, "report") == 0 ? 2 : strcmp(v, "maximize") == 0 ? 3
         : strcmp(v, "launcher") == 0 ? 4 : strcmp(v, "render_reset") == 0 ? 5
         : sscanf(v, "dpi:%f", &tdpi) == 1 ? 6
         : sscanf(v, "move:%d,%d", &tx, &ty) == 2 ? 1 : 0;
  }
  if (!mode || !g_window || frames < 0) return;
  ++frames;
  /* launcher: open the in-game launcher once, then report after it returns. */
  if (mode == 4 && frames == 30) {
    g_open_launcher_hotkey = 1;
    return;
  }
  /* render_reset: deliver the event SDL sends after recovering a lost device. */
  if (mode == 5 && frames == 30) {
    SDL_Event reset;
    memset(&reset, 0, sizeof(reset));
    reset.type = SDL_EVENT_RENDER_DEVICE_RESET;
    reset.render.windowID = SDL_GetWindowID(g_window);
    SDL_PushEvent(&reset);
    return;
  }
  /* dpi: the display's content scale changes under a running game. */
  if (mode == 6 && frames == 30) {
    g_ur_content_scale_override = tdpi;
    SDL_Event scale;
    memset(&scale, 0, sizeof(scale));
    scale.type = SDL_EVENT_WINDOW_DISPLAY_SCALE_CHANGED;
    scale.window.windowID = SDL_GetWindowID(g_window);
    SDL_PushEvent(&scale);
    return;
  }
  if ((mode == 1 || mode == 3) && frames == 40) {
    if (mode == 1) SDL_SetWindowPosition(g_window, tx, ty);
    else SDL_MaximizeWindow(g_window);
    SDL_SyncWindow(g_window);
    return;
  }
  if (frames != (mode == 2 ? 40 : mode >= 4 ? 90 : 70)) return;
  int x = 0, y = 0;
  SDL_GetWindowPosition(g_window, &x, &y);
  const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
  const char *name = display ? SDL_GetDisplayName(display) : NULL;
  const SDL_WindowFlags flags = SDL_GetWindowFlags(g_window);
  printf("UR_DISPLAY_PLACEMENT_SMOKE mode=%s window=%d,%d fullscreen=%d maximized=%d "
         "display=%s\n", mode == 1 ? "move" : mode == 3 ? "maximize" : mode == 4 ? "launcher" : mode == 5 ? "render_reset" : mode == 6 ? "dpi" : "report", x, y,
         (flags & SDL_WINDOW_FULLSCREEN) ? 1 : 0, (flags & SDL_WINDOW_MAXIMIZED) ? 1 : 0,
         name ? name : "-");
  int renderer_vsync = -99;
  SDL_Renderer *renderer = SDL_GetRenderer(g_window);
  if (renderer) SDL_GetRenderVSync(renderer, &renderer_vsync);
  printf("UR_DISPLAY_VSYNC_SMOKE renderer_vsync=%d\n", renderer_vsync);
  int ww = 0, wh = 0;
  SDL_GetWindowSize(g_window, &ww, &wh);
  printf("UR_DISPLAY_SIZE_SMOKE window=%dx%d scale=%d config_scale=%d\n", ww, wh,
         g_current_window_scale, g_config.window_scale);
  fflush(stdout);
  frames = -1;
  SDL_Event quit;
  memset(&quit, 0, sizeof(quit));
  quit.type = SDL_QUIT;
  SDL_PushEvent(&quit);
}
#else
static void UrRestoreWindowPlacement(void) {}
static void UrSaveWindowPlacement(void) {}
static void UrDisplayPlacementSmokeTick(void) {}
#endif
/* Set by SDL_EVENT_RENDER_DEVICE_RESET; the frame texture is rebuilt at the
 * next draw. */
static bool g_ur_render_reset;
#if SNESRECOMP_SDL3
/* A display or mode change can move the window onto a panel with another
 * refresh: re-apply the swap interval when its decision changes. */
static void UrReapplyVsync(void) {
  const int before = g_ur_vsync_panel_slow;
  const int interval = VSyncInterval();
  if (g_ur_vsync_panel_slow == before) return;
  if (g_renderer_funcs.Reconfigure) g_renderer_funcs.Reconfigure();
#ifndef SNESRECOMP_NO_DESKTOP_GL
  snesrecomp_opengl_set_vsync(interval);
#else
  (void)interval;
#endif
}
#endif
static void UrDisplayEvent(const SDL_Event *event) {
#if SNESRECOMP_SDL3
  if (!g_window) return;
  switch (event->type) {
  case SDL_EVENT_WINDOW_DISPLAY_CHANGED:
  case SDL_EVENT_DISPLAY_DESKTOP_MODE_CHANGED:
  case SDL_EVENT_WINDOW_ENTER_FULLSCREEN:
  case SDL_EVENT_WINDOW_LEAVE_FULLSCREEN:
    UrReapplyVsync();
    break;
  case SDL_EVENT_RENDER_DEVICE_RESET:
    printf("UR_DISPLAY render_device_reset\n");
    g_ur_render_reset = true;
    break;
  case SDL_EVENT_RENDER_DEVICE_LOST:
    printf("UR_DISPLAY render_device_lost\n");
    break;
  default: break;
  }
  switch (event->type) {
  case SDL_EVENT_WINDOW_DISPLAY_CHANGED: UrDisplayReconcile("window_display_changed"); break;
  case SDL_EVENT_WINDOW_DISPLAY_SCALE_CHANGED: UrDisplayReconcile("display_scale_changed"); break;
  case SDL_EVENT_DISPLAY_DESKTOP_MODE_CHANGED: UrDisplayReconcile("desktop_mode_changed"); break;
  case SDL_EVENT_DISPLAY_ADDED: UrDisplayReconcile("display_added"); break;
  case SDL_EVENT_DISPLAY_REMOVED: UrDisplayReconcile("display_removed"); break;
  default: break;
  }
#else
  (void)event;
#endif
}
'''

# Drives the PRODUCT Options seam and the framework's own Alt+Enter command;
# each step waits for the window to settle and is then checked.
ACCEPTANCE = r'''#if SNESRECOMP_SDL3
static int g_ur_disp_step, g_ur_disp_wait, g_ur_disp_failed, g_ur_disp_on = -1;
static int g_ur_disp_vsync = 1, g_ur_disp_original = 0;
static void UrDisplayAcceptExpect(const char *step, bool ok) {
  const SDL_WindowFlags flags = SDL_GetWindowFlags(g_window);
  const SDL_DisplayMode *mode = SDL_GetWindowFullscreenMode(g_window);
  int x = 0, y = 0, w = 0, h = 0;
  SDL_GetWindowPosition(g_window, &x, &y);
  SDL_GetWindowSize(g_window, &w, &h);
  printf("UR_DISPLAY_ACCEPT step=%s pass=%d fullscreen=%d exclusive_mode=%s setting=%d "
         "window=%d,%d,%dx%d\n", step, ok ? 1 : 0, (flags & SDL_WINDOW_FULLSCREEN) ? 1 : 0,
         mode ? "set" : "none", (int)g_config.fullscreen, x, y, w, h);
  if (!ok) g_ur_disp_failed = 1;
}
static bool UrDisplayIsExclusive(void) {
  const SDL_DisplayID display = SDL_GetDisplayForWindow(g_window);
  const SDL_DisplayMode *mode = SDL_GetWindowFullscreenMode(g_window);
  const SDL_DisplayMode *desktop = display ? SDL_GetDesktopDisplayMode(display) : NULL;
  return (SDL_GetWindowFlags(g_window) & SDL_WINDOW_FULLSCREEN) && mode && desktop &&
         mode->w == desktop->w && mode->h == desktop->h;
}
static bool UrDisplayIsBorderless(void) {
  return (SDL_GetWindowFlags(g_window) & SDL_WINDOW_FULLSCREEN) &&
         SDL_GetWindowFullscreenMode(g_window) == NULL;
}
static bool UrDisplayIsWindowed(void) {
  return !(SDL_GetWindowFlags(g_window) & SDL_WINDOW_FULLSCREEN);
}
static bool UrDisplayApply(int setting) {
  return snesrecomp_desktop_product_apply_display(setting, g_ur_disp_vsync) == 1 &&
         g_config.fullscreen == setting;
}
static bool UrDisplayAcceptReachable(void) {
  int count = 0, n = 0;
  UrDisplayRect usable[16], win;
  SDL_DisplayID *displays = SDL_GetDisplays(&count);
  for (int i = 0; displays && i < count && n < 16; i++) {
    SDL_Rect r;
    if (SDL_GetDisplayUsableBounds(displays[i], &r)) {
      usable[n].x = r.x; usable[n].y = r.y; usable[n].w = r.w; usable[n].h = r.h; n++;
    }
  }
  SDL_free(displays);
  SDL_GetWindowPosition(g_window, &win.x, &win.y);
  SDL_GetWindowSize(g_window, &win.w, &win.h);
  return ur_display_window_reachable(win, usable, n, 32) != 0;
}
static bool g_ur_disp_applied;
static void UrDisplayLifecycleAcceptanceTick(void) {
  if (g_ur_disp_on < 0) {
    const char *v = HostGetenv("UR_DISPLAY_LIFECYCLE_ACCEPTANCE");
    /* "1" runs the scenario; "exit" also quits when it is done. */
    g_ur_disp_on = v && (atoi(v) || strcmp(v, "exit") == 0) ? 1 : 0;
  }
  if (!g_ur_disp_on || g_ur_disp_step < 0 || !g_window) return;
  if (g_ur_disp_wait > 0) { g_ur_disp_wait--; return; }
  g_ur_disp_wait = 20;
  SDL_SyncWindow(g_window);
  switch (g_ur_disp_step++) {
  case 0: {
    int fs = 0;
    snesrecomp_desktop_product_get_display(&fs, &g_ur_disp_vsync);
    g_ur_disp_original = fs;
    if (fs != 0) g_ur_disp_applied = UrDisplayApply(0);
    break;
  }
  case 1:
    UrDisplayAcceptExpect("start_windowed", UrDisplayIsWindowed());
    g_ur_disp_applied = UrDisplayApply(1);
    break;
  case 2:
    UrDisplayAcceptExpect("borderless", g_ur_disp_applied && UrDisplayIsBorderless());
    g_ur_disp_applied = UrDisplayApply(2);
    break;
  case 3:
    /* The SDL3 defect: this used to stay borderless with no mode. */
    UrDisplayAcceptExpect("borderless_to_exclusive", g_ur_disp_applied && UrDisplayIsExclusive());
    g_ur_disp_applied = UrDisplayApply(1);
    break;
  case 4:
    UrDisplayAcceptExpect("exclusive_to_borderless", g_ur_disp_applied && UrDisplayIsBorderless());
    g_ur_disp_applied = UrDisplayApply(0);
    break;
  case 5:
    UrDisplayAcceptExpect("borderless_to_windowed", g_ur_disp_applied && UrDisplayIsWindowed());
    g_ur_disp_applied = UrDisplayApply(2);
    break;
  case 6:
    UrDisplayAcceptExpect("windowed_to_exclusive", g_ur_disp_applied && UrDisplayIsExclusive());
    /* A real Alt+Enter through the host key path, product hook included:
     * with the Modern root visible it must not be taken as CONFIRM. */
    HandleInput(SDLK_RETURN, SDL_KMOD_LALT, true);
    HandleInput(SDLK_RETURN, SDL_KMOD_LALT, false);
    break;
  case 7:
    UrDisplayAcceptExpect("hotkey_leaves_fullscreen",
                          UrDisplayIsWindowed() && g_config.fullscreen == 0);
    HandleInput(SDLK_RETURN, SDL_KMOD_LALT, true);
    HandleInput(SDLK_RETURN, SDL_KMOD_LALT, false);
    break;
  case 8:
    /* Alt+Enter means borderless, never the exclusive mode used earlier. */
    UrDisplayAcceptExpect("hotkey_enters_borderless",
                          UrDisplayIsBorderless() && g_config.fullscreen == 1);
    g_ur_disp_applied = UrDisplayApply(0);
    break;
  case 9:
    UrDisplayAcceptExpect("windowed_again", g_ur_disp_applied && UrDisplayIsWindowed());
    SDL_SetWindowPosition(g_window, -30000, -30000);
    break;
  case 10:
    /* Only meaningful if the OS really left the window unreachable. */
    if (UrDisplayAcceptReachable()) {
      printf("UR_DISPLAY_ACCEPT step=offscreen_rescue not_exercised=1\n");
      g_ur_disp_step = 12;
      break;
    }
    {
      SDL_Event ev;
      memset(&ev, 0, sizeof(ev));
      ev.type = SDL_EVENT_DISPLAY_REMOVED;  /* through the ordinary pump */
      SDL_PushEvent(&ev);
    }
    break;
  case 11:
    UrDisplayAcceptExpect("offscreen_rescue", UrDisplayAcceptReachable());
    break;
  case 12: {
    /* The window-size key path: an explicit step is recorded for the exit
     * write; the step-0 re-clamp that display events use is not. */
    const int before = g_current_window_scale;
    ChangeWindowScale(before > 1 ? -1 : 1);
    const bool stepped = g_current_window_scale != before;
    const int recorded = g_config.window_scale;
    const bool persisted = recorded == g_current_window_scale && g_fullscreen_changed;
    ChangeWindowScale(0);
    UrDisplayAcceptExpect("window_scale_step_persisted",
                          stepped && persisted && g_config.window_scale == recorded);
    break;
  }
  case 13:
    g_ur_disp_applied = UrDisplayApply(2);
    break;
  case 14: {
    int native_w = 0, native_h = 0;
    int selected_w = 0, selected_h = 0, read_w = -1, read_h = -1;
    const SDL_DisplayMode *desktop =
        SDL_GetDesktopDisplayMode(SDL_GetDisplayForWindow(g_window));
    const bool native = UrOutputModePixels(desktop, &native_w, &native_h);
    const int count = snesrecomp_desktop_product_output_modes(NULL, 0);
    int *triples = count > 0 ? SDL_malloc(sizeof(int) * 3 * (size_t)count) : NULL;
    if (triples && snesrecomp_desktop_product_output_modes(triples, count) == count) {
      /* Prefer a distinct, reasonably sized mode; use the explicit desktop
       * size only if the hosted monitor does not expose one. */
      for (int i = 0; i < count; ++i) {
        const int w = triples[3*i], h = triples[3*i+1];
        if (w == native_w && h == native_h && !selected_w) {
          selected_w = w; selected_h = h;
        }
        if (w >= 640 && h >= 480 && w <= native_w && h <= native_h &&
            (w != native_w || h != native_h)) {
          selected_w = w; selected_h = h;
          break;
        }
      }
    }
    SDL_free(triples);
    const bool applied = g_ur_disp_applied && native && selected_w &&
        snesrecomp_desktop_product_apply_output_resolution(selected_w, selected_h) == 1 &&
        snesrecomp_desktop_product_get_output_resolution(&read_w, &read_h) &&
        read_w == selected_w && read_h == selected_h &&
        UrOutputLiveMatches(selected_w, selected_h);
    printf("UR_DISPLAY_OUTPUT_ACCEPT requested=%dx%d native=%dx%d alternate=%d\n",
           selected_w, selected_h, native_w, native_h,
           selected_w != native_w || selected_h != native_h);
    UrDisplayAcceptExpect("explicit_output", applied);
    const bool refused = snesrecomp_desktop_product_apply_output_resolution(0, selected_h) == 0 &&
        snesrecomp_desktop_product_apply_output_resolution(2147483647, 2147483647) == 0 &&
        snesrecomp_desktop_product_get_output_resolution(&read_w, &read_h) &&
        read_w == selected_w && read_h == selected_h &&
        UrOutputLiveMatches(selected_w, selected_h);
    UrDisplayAcceptExpect("unsupported_output_refused", applied && refused);
    g_ur_disp_applied = snesrecomp_desktop_product_apply_output_resolution(0, 0) == 1;
    break;
  }
  case 15: {
    int w = -1, h = -1;
    UrDisplayAcceptExpect("native_output_restored", g_ur_disp_applied &&
        snesrecomp_desktop_product_get_output_resolution(&w, &h) && !w && !h &&
        UrDisplayIsExclusive());
    if (g_ur_disp_original != 2) UrDisplayApply(g_ur_disp_original);
    break;
  }
  default: {
    printf("UR_DISPLAY_LIFECYCLE_ACCEPTANCE result=%s reconciles=%u\n",
           g_ur_disp_failed ? "fail" : "pass", g_ur_display_reconciles);
    fflush(stdout);
    g_ur_disp_step = -1;
    const char *v = HostGetenv("UR_DISPLAY_LIFECYCLE_ACCEPTANCE");
    if (v && strcmp(v, "exit") == 0) {
      SDL_Event quit;
      memset(&quit, 0, sizeof(quit));
      quit.type = SDL_QUIT;
      SDL_PushEvent(&quit);
    }
    break;
  }
  }
  fflush(stdout);
}
#else
static void UrDisplayLifecycleAcceptanceTick(void) {}
#endif
'''


def once(source: str, needle: str, replacement: str) -> str:
    if source.count(needle) != 1:
        raise ValueError(f"Pinned native Baldosa host diverged: {needle[:100]!r}")
    return source.replace(needle, replacement, 1)


def patch_host_main(source: str, policy: Path) -> str:
    if MARK in source:
        return source
    if OPTIONS_MARK not in source:
        raise ValueError("Stage baldosa_modern_options_spike.py before the display seam")
    for needle in (HELPERS_ANCHOR, DEFAULT_BRANCH, OPTIONS_SDL3, LAUNCHER,
                   HOTKEY, CREATED, TICK_ANCHOR, PRODUCT_KEY, SCALE_STEP,
                   EXIT_SAVE, RENDERER_READY, LAUNCHER_RETURN, VSYNC, BEGIN_DRAW,
                   DEFAULT_SCALE, LAUNCHER_SEED, LAUNCHER_COMMIT):
        if source.count(needle) != 1:
            raise ValueError(f"Pinned native Baldosa host diverged: {needle[:100]!r}")
    source = once(source, HELPERS_ANCHOR, helpers(policy) + HELPERS_ANCHOR)
    source = once(source, DEFAULT_BRANCH, DEFAULT_BRANCH_NEW)
    source = once(source, OPTIONS_SDL3, OPTIONS_SDL3_NEW)
    source = once(source, LAUNCHER, LAUNCHER_NEW)
    source = once(source, HOTKEY, HOTKEY_NEW)
    source = once(source, CREATED, CREATED_NEW)
    source = once(source, PRODUCT_KEY, PRODUCT_KEY_NEW)
    source = once(source, SCALE_STEP, SCALE_STEP_NEW)
    source = once(source, EXIT_SAVE, EXIT_SAVE_NEW)
    source = once(source, RENDERER_READY, RENDERER_READY_NEW)
    source = once(source, LAUNCHER_RETURN, LAUNCHER_RETURN_NEW)
    source = once(source, VSYNC, vsync_new(policy))
    source = once(source, BEGIN_DRAW, BEGIN_DRAW_NEW)
    source = once(source, DRAWABLE_BEGIN, DRAWABLE_BEGIN_NEW)
    source = once(source, DRAWABLE_END, DRAWABLE_END_NEW)
    source = once(source, DEFAULT_SCALE, DEFAULT_SCALE_NEW)
    source = once(source, LAUNCHER_SEED, LAUNCHER_SEED_NEW)
    source = once(source, LAUNCHER_COMMIT, LAUNCHER_COMMIT_NEW)
    return once(source, TICK_ANCHOR, TICK_NEW)


# The launcher asks for a 3.3 core context, but where no real GL driver
# exists (remote desktop, VMs, GPU-less machines) Windows hands back the GDI
# 1.1 one instead of failing. ImGui's GL3 loader then fails, its result is
# ignored, and the first draw dereferenced a null GL function: the in-game
# launcher hotkey crashed the whole game. Refuse such a context so the
# launcher reports UNAVAILABLE, which the host already handles.
LAUNCHER_GL = (
    "    SDL_GL_MakeCurrent(p->window, p->gl);\n"
    "    SDL_GL_SetSwapInterval(1);   // vsync \u2014 a launcher has no reason to spin\n"
)
LAUNCHER_GL_NEW = (
    "    SDL_GL_MakeCurrent(p->window, p->gl);\n"
    "    /* " + MARK + ": refuse a context too old for the GL3 renderer. */\n"
    "    {\n"
    "        typedef const unsigned char *(\n"
    "#ifdef _WIN32\n"
    "            __stdcall\n"
    "#endif\n"
    "            *UrGetString)(unsigned int);\n"
    "        UrGetString get_string = (UrGetString)SDL_GL_GetProcAddress(\"glGetString\");\n"
    "        const char *version = get_string ? (const char *)get_string(0x1F02u) : NULL;\n"
    "        const char *forced = getenv(\"SNESRECOMP_UR_LAUNCHER_GL_VERSION\");  /* test only */\n"
    "        if (forced && *forced) version = forced;\n"
    "        int major = 0;\n"
    "        for (const char *c = version; c && *c; ++c)\n"
    "            if (*c >= '0' && *c <= '9') { major = atoi(c); break; }\n"
    "        if (major < 3) {\n"
    "            fprintf(stderr, \"[launcher] UR_LAUNCHER_GL unusable version=%s\\n\",\n"
    "                    version ? version : \"(none)\");\n"
    "            SDL_GL_DestroyContext(p->gl);\n"
    "            p->gl = NULL;\n"
    "            SDL_DestroyWindow(p->window);\n"
    "            p->window = NULL;\n"
    "            if (s_quit_sdl) SDL_Quit();\n"
    "            return false;\n"
    "        }\n"
    "    }\n"
    "    SDL_GL_SetSwapInterval(1);   // vsync \u2014 a launcher has no reason to spin\n"
)


# The framework's config writer saved an unset scale as 3 while the window
# ran at the default, so the first config write (launcher, Options, a
# display change at exit) silently resized the next launch. 0 parses back as
# "not chosen".
CONFIG_SCALE = (
    '  CfgSet(kvs, N, "Graphics", "WindowScale", "%d",\n'
    "         g_config.window_scale ? g_config.window_scale : 3);\n"
)
CONFIG_SCALE_NEW = (
    "  /* " + MARK + ": 0 stays 0, the display-following default. */\n"
    '  CfgSet(kvs, N, "Graphics", "WindowScale", "%d", (int)g_config.window_scale);\n'
)


def patch_config_writer(source: str) -> str:
    if MARK in source:
        return source
    return once(source, CONFIG_SCALE, CONFIG_SCALE_NEW)


def patch_launcher_platform(source: str) -> str:
    if MARK in source:
        return source
    return once(source, LAUNCHER_GL, LAUNCHER_GL_NEW)


def plan(game: Path, root: Path):
    policy = (root / POLICY).resolve()
    if not policy.is_file():
        raise ValueError(f"Missing project-owned display policy: {policy}")
    path = game / "snesrecomp/runner/src/desktop/host_main.c"
    before = path.read_text(encoding="utf-8")
    launcher = game / "recomp-ui/src/common/launcher_platform_sdl3.c"
    launcher_before = launcher.read_text(encoding="utf-8")
    config = game / "snesrecomp/runner/src/desktop/mmx_config.c"
    config_before = config.read_text(encoding="utf-8")
    return [(path, before, patch_host_main(before, policy)),
            (launcher, launcher_before, patch_launcher_platform(launcher_before)),
            (config, config_before, patch_config_writer(config_before))]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--ur-root", type=Path,
                        default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    for path, before, after in plan(args.game.resolve(), args.ur_root.resolve()):
        if before != after:
            path.write_text(after, encoding="utf-8")
        print(f"{path}: {'already staged' if before == after else 'staged'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
