#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
out="$UR_EXPERIMENT_OUTPUT_DIR"
mkdir -p "$out"
# Public SDL reference version; not a claim of Windows toolchain identity.
git clone --depth 1 --branch release-3.2.0 https://github.com/libsdl-org/SDL.git "$work/SDL"
git -C "$work/SDL" rev-parse HEAD > "$out/sdl-source.txt"
cat > "$work/CMakeLists.txt" <<'EOF'
cmake_minimum_required(VERSION 3.16)
project(virtual_button C)
set(SDL_SHARED OFF CACHE BOOL "" FORCE)
set(SDL_STATIC ON CACHE BOOL "" FORCE)
set(SDL_TEST_LIBRARY OFF CACHE BOOL "" FORCE)
set(SDL_TESTS OFF CACHE BOOL "" FORCE)
set(SDL_EXAMPLES OFF CACHE BOOL "" FORCE)
add_subdirectory(SDL)
add_executable(virtual_button probe.c)
target_link_libraries(virtual_button PRIVATE SDL3::SDL3)
EOF
cat > "$work/probe.c" <<'EOF'
#include <SDL3/SDL.h>
#include <stdio.h>
#include <stdlib.h>
static void fail(const char *what) {
    fprintf(stderr,"%s: %s\n",what,SDL_GetError()); exit(2);
}
static void drain(SDL_JoystickID id, const char *stage) {
    SDL_Event ev;
    while (SDL_PollEvent(&ev)) {
        if ((ev.type==SDL_EVENT_GAMEPAD_BUTTON_DOWN ||
             ev.type==SDL_EVENT_GAMEPAD_BUTTON_UP) && ev.gbutton.which==id)
            printf("%s gamepad button=%u down=%u\n",stage,ev.gbutton.button,ev.gbutton.down);
        if ((ev.type==SDL_EVENT_JOYSTICK_BUTTON_DOWN ||
             ev.type==SDL_EVENT_JOYSTICK_BUTTON_UP) && ev.jbutton.which==id)
            printf("%s raw button=%u down=%u\n",stage,ev.jbutton.button,ev.jbutton.down);
    }
}
static int pulse(SDL_Joystick *joy, SDL_Gamepad *pad, SDL_JoystickID id,
                 const char *stage, bool down) {
    if (!SDL_SetJoystickVirtualButton(joy,SDL_GAMEPAD_BUTTON_EAST,down))
        fail("submit");
    SDL_UpdateJoysticks();
    bool raw=SDL_GetJoystickButton(joy,SDL_GAMEPAD_BUTTON_EAST);
    bool mapped=SDL_GetGamepadButton(pad,SDL_GAMEPAD_BUTTON_EAST);
    printf("%s requested=%u raw=%u mapped=%u background=%u focus=%u\n",
           stage,down,raw,mapped,
           SDL_GetHintBoolean(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS,false),
           SDL_GetKeyboardFocus()!=NULL);
    drain(id,stage);
    return raw==down && mapped==down;
}
int main(int argc,char **argv) {
    if (argc!=2) return 2;
    if (!SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS,argv[1])) fail("hint");
    if (!SDL_Init(SDL_INIT_VIDEO|SDL_INIT_GAMEPAD)) fail("init");
    SDL_Window *window=SDL_CreateWindow("isolation",64,64,SDL_WINDOW_HIDDEN);
    if (!window) fail("window");
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type=SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.naxes=SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons=SDL_GAMEPAD_BUTTON_COUNT;
    desc.vendor_id=0x1209; desc.product_id=0x5581; desc.name="UR named VS P1";
    SDL_JoystickID id=SDL_AttachVirtualJoystick(&desc);
    if (!id) fail("attach");
    SDL_Joystick *joy=SDL_OpenJoystick(id);
    SDL_Gamepad *pad=SDL_OpenGamepad(id);
    if (!joy || !pad) fail("open");
    printf("SDL=%d buttons=%d id=%u\n",SDL_GetVersion(),SDL_GetNumJoystickButtons(joy),id);
    drain(id,"attach");
    int initial=pulse(joy,pad,id,"initial_down",true);
    pulse(joy,pad,id,"initial_up",false);
    for (int i=0;i<2200;++i) { SDL_UpdateJoysticks(); drain(id,"idle"); }
    int late=pulse(joy,pad,id,"late_down",true);
    int release=pulse(joy,pad,id,"late_up",false);
    printf("summary background=%s initial=%d late=%d release=%d\n",argv[1],initial,late,release);
    SDL_CloseGamepad(pad); SDL_CloseJoystick(joy);
    SDL_DetachVirtualJoystick(id); SDL_DestroyWindow(window); SDL_Quit();
    return 0;
}
EOF
cmake -S "$work" -B "$work/build" -G Ninja -DCMAKE_BUILD_TYPE=Release > "$out/configure.log" 2>&1
cmake --build "$work/build" --target virtual_button -j 4 > "$out/build.log" 2>&1
for bg in 0 1; do
  SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy "$work/build/virtual_button" "$bg" | tee "$out/background-$bg.txt"
done
