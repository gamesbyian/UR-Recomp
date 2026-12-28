#!/usr/bin/env python3
"""Stage the native Modern Options host seam into the pinned Baldosa host.

The visible Modern root owns the Options panel, the controller/keyboard
navigation, the persisted ``HostSettings`` (``options-v1.txt``) and every
message the player sees.  The pinned framework only owns the window, swap
interval and mixer.  This disposable-checkout patch exports narrow C functions over the framework's *existing* machinery:

* ``snesrecomp_desktop_product_get_display`` / ``..._apply_display`` re-use
  the same fullscreen and swap-interval transitions the framework's own
  in-game launcher takes in ``ApplyLiveSettings`` (and, before the window
  exists, simply set the parsed ``g_config`` the window is created from);
* ``snesrecomp_desktop_product_get_volume`` / ``..._set_volume`` re-use
  ``ApplyVolume`` and the framework's own ``[Sound] Volume`` persistence.

The controller swap seam exposes the active config path and invokes the
framework's existing gamepad-map reload, refusing boot-time local overrides.
No guest, simulation or save code is touched.  Only controls that this
host genuinely applies are exported: nothing here is a placeholder.  The
patch is guarded, atomic across files and idempotent.
"""
from __future__ import annotations

import argparse
from pathlib import Path

MARK = "UR_BALDOSA_MODERN_OPTIONS"

# The text immediately after ``ApplyLiveSettings``: the seam is placed where
# every static it needs (g_config, g_window, VSyncInterval, ApplyVolume,
# g_current_window_scale, ChangeWindowScale ...) is already declared.
ANCHOR = (
    "/* Why a launcher edit cannot be applied to the live session, or NULL. */\n"
)

SEAM = (
    "/* Verify the same section/key grammar used by the framework at boot. */\n"
    "static int ProductConfigRecordsVolume(int percent) {\n"
    "  if (!g_active_config_file) return 0;\n"
    "  char *data = (char *)ReadWholeFile(g_active_config_file, NULL);\n"
    "  if (!data) return 0;\n"
    "  char *iter = data, *line;\n"
    "  int in_sound = 0, found = 0;\n"
    "  while ((line = NextLineStripComments(&iter)) != NULL) {\n"
    "    if (*line == '[') {\n"
    "      in_sound = StringEqualsNoCase(line, \"[Sound]\");\n"
    "      continue;\n"
    "    }\n"
    "    if (!in_sound) continue;\n"
    "    char *value = SplitKeyValue(line);\n"
    "    if (!value || !StringEqualsNoCase(line, \"Volume\")) continue;\n"
    "    char *end;\n"
    "    long actual = strtol(value, &end, 10);\n"
    "    /* Last Sound assignment wins; do not accept junk as a saved zero. */\n"
    "    found = end != value && *end == 0 && actual == percent;\n"
    "  }\n"
    "  free(data);\n"
    "  return found;\n"
    "}\n"
    "/* " + MARK + ": narrow product seam over existing framework machinery.\n"
    " * Display: 0 windowed, 1 borderless desktop fullscreen, 2 exclusive.\n"
    " * VSync:   0 off, 1 on, 2 adaptive (the framework's kSnesVSync_*).\n"
    " * Every setter validates its argument and reports whether it applied. */\n"
    "int snesrecomp_desktop_product_get_display(int *fullscreen, int *vsync) {\n"
    "  if (!fullscreen || !vsync) return 0;\n"
    "  *fullscreen = g_config.fullscreen > 2 ? 0 : (int)g_config.fullscreen;\n"
    "  *vsync = g_config.vsync > 2 ? 1 : (int)g_config.vsync;\n"
    "  return 1;\n"
    "}\n"
    "int snesrecomp_desktop_product_apply_display(int fullscreen, int vsync) {\n"
    "  if (fullscreen < 0 || fullscreen > 2 || vsync < 0 || vsync > 2)\n"
    "    return 0;\n"
    "  const uint8 before_fullscreen = g_config.fullscreen;\n"
    "  const uint8 before_vsync = g_config.vsync;\n"
    "  g_config.fullscreen = (uint8)fullscreen;\n"
    "  g_config.vsync = (uint8)vsync;\n"
    "  /* Before the window exists the parsed config is all that is needed. */\n"
    "  if (!g_window) return 1;\n"
    "  const uint32 fs_mask =\n"
    "      SNESRECOMP_SDL_WINDOW_FULLSCREEN_DESKTOP | SDL_WINDOW_FULLSCREEN;\n"
    "  if (g_config.fullscreen != before_fullscreen) {\n"
    "    uint32 want = g_config.fullscreen == 2 ? SDL_WINDOW_FULLSCREEN\n"
    "                : g_config.fullscreen      ? SNESRECOMP_SDL_WINDOW_FULLSCREEN_DESKTOP : 0;\n"
    "#if SNESRECOMP_SDL3\n"
    "    const int fullscreen_applied = SDL_SetWindowFullscreen(g_window, want != 0) ? 1 : 0;\n"
    "#else\n"
    "    const int fullscreen_applied = SDL_SetWindowFullscreen(g_window, want) == 0 ? 1 : 0;\n"
    "#endif\n"
    "    if (!fullscreen_applied) {\n"
    "      /* The OS/SDL refused the transition: report it, leave the window,\n"
    "       * flags and cursor untouched and keep the previous settings. */\n"
    "      g_config.fullscreen = before_fullscreen;\n"
    "      g_config.vsync = before_vsync;\n"
    "      return 0;\n"
    "    }\n"
    "    g_win_flags = (g_win_flags & ~fs_mask) | want;\n"
    "    g_cursor = want == 0;\n"
    "    snesrecomp_sdl_show_cursor(g_cursor);\n"
    "    g_fullscreen_changed = true;\n"
    "    bool custom_size = g_config.window_width != 0 && g_config.window_height != 0;\n"
    "    if (!custom_size && want == 0) {\n"
    "      if (g_config.window_scale)\n"
    "        g_current_window_scale = IntMin(g_config.window_scale, kMaxWindowScale);\n"
    "      ChangeWindowScale(0);\n"
    "    }\n"
    "  }\n"
    "  if (g_config.vsync != before_vsync) {\n"
    "#ifndef SNESRECOMP_NO_DESKTOP_GL\n"
    "    snesrecomp_opengl_set_vsync(VSyncInterval());\n"
    "#endif\n"
    "    if (g_renderer_funcs.Reconfigure) g_renderer_funcs.Reconfigure();\n"
    "  }\n"
    "  return 1;\n"
    "}\n"
    "int snesrecomp_desktop_product_get_volume(void) {\n"
    "  return g_config.volume < 0 ? 0 : g_config.volume > 100 ? 100 : g_config.volume;\n"
    "}\n"
    "/* Returns the applied percent, or -1 for an out-of-range request. The\n"
    " * framework's own config.ini [Sound] Volume is rewritten immediately so a\n"
    " * hard kill keeps the level the player just heard. */\n"
    "int snesrecomp_desktop_product_set_volume(int percent) {\n"
    "  if (percent < 0 || percent > 100) return -1;\n"
    "  const int previous = g_config.volume;\n"
    "  g_config.volume = percent;\n"
    "  ApplyVolume();\n"
    "  if (g_active_config_file) {\n"
    "    WriteConfigFile(g_active_config_file);\n"
    "    /* WriteConfigFile has no result: prove durability by reading the\n"
    "     * level back. A read-only or full disk rolls the volume back. */\n"
    "    if (!ProductConfigRecordsVolume(percent)) {\n"
    "      g_config.volume = previous;\n"
    "      ApplyVolume();\n"
    "      return -1;\n"
    "    }\n"
    "  }\n"
    "  g_volume_changed = true;\n"
    "  return g_config.volume;\n"
    "}\n"
    "/* The product may edit only the exact config selected by the host. A\n"
    " * boot-time local override remains a refusal even if later removed. */\n"
    "const char *snesrecomp_desktop_product_pad_config(void) {\n"
    "  if (g_product_local_override_loaded) return NULL;\n"
    "  /* The no-launcher default path is config.ini in the host-anchored cwd. */\n"
    "  return g_active_config_file ? g_active_config_file : \"config.ini\";\n"
    "}\n"
    "/* A live remap must not alias an earlier guest-owned held command.\n"
    " * The menu Confirm itself has no guest command latch. */\n"
    "int snesrecomp_desktop_product_pad_pair_ready(int seat, int first, int second) {\n"
    "  if (seat < 0 || seat >= 2 || first < 0 || second < 0 ||\n"
    "      first >= kGamepadBtn_Count || second >= kGamepadBtn_Count || first == second) return 0;\n"
    "  const GamepadInfo *gi = &g_gamepad[seat];\n"
    "  if (gi->joystick_id == -1) return 1;\n"
    "  return !(((gi->modifiers & (1u << first)) && gi->last_cmd[first]) ||\n"
    "           ((gi->modifiers & (1u << second)) && gi->last_cmd[second]));\n"
    "}\n"
    "int snesrecomp_desktop_product_pad_swap_ready(int seat) {\n"
    "  return snesrecomp_desktop_product_pad_pair_ready(seat, kGamepadBtn_A, kGamepadBtn_B);\n"
    "}\n"
    "/* Read-only raw SDL pad state for native hosted regression witnesses. */\n"
    "unsigned snesrecomp_desktop_product_pad_bits(void) { return g_pad_buttons; }\n"
    "void snesrecomp_desktop_product_reload_pad_config(void) {\n"
    "  const char *path = snesrecomp_desktop_product_pad_config();\n"
    "  if (path) ConfigReloadGamepadMap(path);\n"
    "}\n\n"
)

DECLARATIONS = (
    "int snesrecomp_desktop_product_get_display(int *fullscreen, int *vsync);\n"
    "int snesrecomp_desktop_product_apply_display(int fullscreen, int vsync);\n"
    "int snesrecomp_desktop_product_get_volume(void);\n"
    "int snesrecomp_desktop_product_set_volume(int percent);\n"
    "const char *snesrecomp_desktop_product_pad_config(void);\n"
    "int snesrecomp_desktop_product_pad_pair_ready(int seat, int first, int second);\n"
    "int snesrecomp_desktop_product_pad_swap_ready(int seat);\n"
    "unsigned snesrecomp_desktop_product_pad_bits(void);\n"
    "void snesrecomp_desktop_product_reload_pad_config(void);\n"
)

HEADER_ANCHOR = "int snesrecomp_desktop_frame_width(void);\n"

KEY_MARK = "UR_BALDOSA_MODERN_KEYBOARD_EDIT"
KEY_ANCHOR = "const KeyBinds *keybinds_get(void) {\n"
KEY_HEADER_ANCHOR = "void         keybinds_save(void);\n"
KEY_DECLARATIONS = (
    "const char *keybinds_product_config_path(void);\n"
    "int keybinds_product_decode(const char *name, int *scancode);\n"
    "int keybinds_product_pair_released(int before, int after);\n"
)
KEY_SEAM = (
    "/* " + KEY_MARK + ": the framework owns this resolved path and parser. */\n"
    "const char *keybinds_product_config_path(void) {\n"
    "  return s_ini_path[0] ? s_ini_path : NULL;\n"
    "}\n"
    "/* Reject malformed names, rather than treating them as deliberate None. */\n"
    "int keybinds_product_decode(const char *name, int *scancode) {\n"
    "  if (!name || !scancode) return 0;\n"
    "  SDL_Scancode sc = name_to_scancode(name);\n"
    "  if (sc == SDL_SCANCODE_UNKNOWN) {\n"
    "    char lower[5] = {0};\n"
    "    size_t len = strlen(name);\n"
    "    if (len != 0 && len != 4) return 0;\n"
    "    for (size_t i = 0; i < len; ++i)\n"
    "      lower[i] = (char)tolower((unsigned char)name[i]);\n"
    "    if (len && strcmp(lower, \"none\")) return 0;\n"
    "  }\n"
    "  *scancode = (int)sc;\n"
    "  return 1;\n"
    "}\n"
    "/* SDL polling, not event ownership, is the controller input authority.\n"
    " * Require keyboard focus and both affected keys released at commit. */\n"
    "int keybinds_product_pair_released(int before, int after) {\n"
    "  int count = 0;\n"
    "  if (!SDL_GetKeyboardFocus()) return 0;\n"
    "  const void *state = SDL_GetKeyboardState(&count);\n"
    "  if (!state || before < 0 || after < 0 || before >= count || after >= count) return 0;\n"
    "  const uint8_t *keys = snesrecomp_sdl_get_keyboard_state();\n"
    "  return keys && (!before || !keys[before]) && (!after || !keys[after]);\n"
    "}\n\n"
)


def once(source: str, needle: str, replacement: str) -> str:
    if source.count(needle) != 1:
        raise ValueError(
            f"Pinned native Baldosa host diverged: {needle[:100]!r}")
    return source.replace(needle, replacement, 1)


def patch_host_main(source: str) -> str:
    if MARK in source:
        return source
    # Every static the seam names must already exist at the insertion point.
    for needed in ("static bool g_volume_changed;",
                   "static bool g_fullscreen_changed;",
                   "static const char *g_active_config_file;",
                   "static void ApplyLiveSettings(const Config *before)",
                   "static int VSyncInterval(void)"):
        if source.count(needed) != 1:
            raise ValueError(
                f"Pinned native Baldosa host diverged: {needed[:100]!r}")
    source = once(source, "static const char *g_active_config_file;\n",
                  "static const char *g_active_config_file;\n"
                  "static bool g_product_local_override_loaded;\n")
    source = once(source, '      ParseConfigFile("config.local.ini");\n',
                  '      g_product_local_override_loaded = true;\n'
                  '      ParseConfigFile("config.local.ini");\n')
    return once(source, ANCHOR, SEAM + ANCHOR)


def patch_host_header(source: str) -> str:
    if MARK in source:
        return source
    return once(
        source, HEADER_ANCHOR,
        "/* " + MARK + ": host-owned Options seam, see host_main.c. */\n"
        + DECLARATIONS + HEADER_ANCHOR)


def patch_keybinds(source: str) -> str:
    if KEY_MARK in source:
        return source
    for needed in ("static char s_ini_path[512] = {0};",
                   "static SDL_Scancode name_to_scancode(const char *name)",
                   "void keybinds_init(const char *exe_path)"):
        if source.count(needed) != 1:
            raise ValueError(f"Pinned native Baldosa host diverged: {needed!r}")
    return once(source, KEY_ANCHOR, KEY_SEAM + KEY_ANCHOR)


def patch_keybinds_header(source: str) -> str:
    if KEY_MARK in source:
        return source
    return once(source, KEY_HEADER_ANCHOR,
                KEY_HEADER_ANCHOR + "/* " + KEY_MARK + " */\n"
                + KEY_DECLARATIONS)



# The main native SDL event loop owns physical scancodes, not translated
# keycodes. A captured press and its release bypass the system-key path;
# the same captured keys are masked in the controller poll until release.
CAPTURE_MARK = "UR_BALDOSA_NATIVE_KEY_CAPTURE"
CAPTURE_DOWN = ("      case SDL_KEYDOWN:\n"
                "#if defined(SNES_HAS_LOBBY_CLIENT)\n"
                "        if (g_netplay_session && SNESRECOMP_SDL_EVENT_KEY(event) == SDLK_ESCAPE) {\n"
                "          g_netplay_exit_requested = 1;\n"
                "          break;\n"
                "        }\n"
                "#endif\n"
                "        HandleInput(SNESRECOMP_SDL_EVENT_KEY(event),\n"
                "                    SNESRECOMP_SDL_EVENT_MOD(event), true);\n")
CAPTURE_UP = ("      case SDL_KEYUP:\n"
              "        HandleInput(SNESRECOMP_SDL_EVENT_KEY(event),\n"
              "                    SNESRECOMP_SDL_EVENT_MOD(event), false);\n")
CAPTURE_POLL = ("    /* Input-source assignments apply to each keyboard map independently. */\n"
                "    PollKeyboardControls(snesrecomp_sdl_get_keyboard_state());\n")


def patch_keyboard_capture(source: str) -> str:
    if CAPTURE_MARK in source:
        return source
    declarations = (
        "/* " + CAPTURE_MARK + " */\n"
        "extern int ur_baldosa_product_keyboard_capture(int, int, int);\n"
        "extern void ur_baldosa_product_keyboard_filter(uint8_t *, int);\n"
        "#if SNESRECOMP_SDL3\n"
        "#define UR_PRODUCT_SCANCODE(event) ((event).key.scancode)\n"
        "#define UR_PRODUCT_SCANCODE_COUNT SDL_SCANCODE_COUNT\n"
        "#else\n"
        "#define UR_PRODUCT_SCANCODE(event) ((event).key.keysym.scancode)\n"
        "#define UR_PRODUCT_SCANCODE_COUNT SDL_NUM_SCANCODES\n"
        "#endif\n"
    )
    source = once(source, ANCHOR, declarations + ANCHOR)
    for anchor, pressed in ((CAPTURE_DOWN, 1), (CAPTURE_UP, 0)):
        case, remainder = anchor.split("\n", 1)
        source = once(source, anchor, case + "\n"
                      "        if (ur_baldosa_product_keyboard_capture(\n"
                      "                (int)UR_PRODUCT_SCANCODE(event), "
                      + str(pressed) + ", SNESRECOMP_SDL_EVENT_REPEAT(event))) break;\n"
                      + remainder)
    return once(source, CAPTURE_POLL,
                "    /* Mask owned physical keys in a copy, never in SDL state. */\n"
                "    {\n"
                "      int key_count = 0;\n"
                "      SDL_GetKeyboardState(&key_count);\n"
                "      const uint8_t *keys = snesrecomp_sdl_get_keyboard_state();\n"
                "      uint8_t product_keys[UR_PRODUCT_SCANCODE_COUNT] = {0};\n"
                "      if (keys && key_count > 0) {\n"
                "        size_t n = (size_t)key_count;\n"
                "        if (n > sizeof(product_keys)) n = sizeof(product_keys);\n"
                "        memcpy(product_keys, keys, n);\n"
                "      }\n"
                "      ur_baldosa_product_keyboard_filter(product_keys, sizeof(product_keys));\n"
                "      PollKeyboardControls(product_keys);\n"
                "    }\n")


def plan(game: Path):
    paths = (
        (game / "snesrecomp/runner/src/desktop/host_main.c",
         lambda s: patch_keyboard_capture(patch_host_main(s))),
        (game / "snesrecomp/runner/src/desktop/host_main.h", patch_host_header),
        (game / "snesrecomp/runner/src/keybinds.c", patch_keybinds),
        (game / "snesrecomp/runner/src/keybinds.h", patch_keybinds_header),
    )
    pending = []
    # Atomic preparation: verify ALL pinned seams before changing any file.
    for path, change in paths:
        old = path.read_text(encoding="utf-8")
        pending.append((path, old, change(old)))
    return pending


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", type=Path, required=True)
    args = parser.parse_args()
    for path, before, after in plan(args.game.resolve()):
        if before != after:
            path.write_text(after, encoding="utf-8")
        print(f"{path}: {'already staged' if before == after else 'staged'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
