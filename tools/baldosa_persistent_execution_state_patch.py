#!/usr/bin/env python3
"""Candidate persistent native execution-state patch. Legacy RTLS is refused.\nSource guard and APU queue validation are exercised on genuine native runs.\nNo release integration before cross-course and PCM qualification.\n"""
from pathlib import Path
import argparse
import hashlib
import subprocess
from baldosa_apu_rollback_clock_patch import transform as apu_transform

parser = argparse.ArgumentParser(description="Install pinned guarded Uniracers execution-state hooks after private rollback repairs.")
parser.add_argument("--game", required=True, type=Path)
root=parser.parse_args().game; c=root/'snesrecomp/runner/src/common_rtl.c'; h=root/'snesrecomp/runner/src/common_rtl.h'; game=root/'src/game_rtl.c'
def once(s,a,b):
    if s.count(a)!=1: raise ValueError(a)
    return s.replace(a,b,1)
def canonical(path):
    return path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
def pinned_git(worktree, path, expected):
    raw = subprocess.check_output(["git", "-C", str(worktree), "show", "HEAD:" + path])
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if digest != expected:
        raise ValueError("upstream source drift: " + path)
    return raw.decode("utf-8")
runner = root / "snesrecomp"
pristine = pinned_git(runner, "runner/src/common_rtl.c", "f47a42b5df4293a9936b7b68726bfe0861a9dd7d")
if canonical(c) != apu_transform(pristine):
    raise ValueError("apply the pinned production APU rollback patch first")
if canonical(h) != pinned_git(runner, "runner/src/common_rtl.h", "1b13e0c836b121f7f38942c8651dbd7bbc75dc67"):
    raise ValueError("common header drift")
pristine_game = pinned_git(root, "src/game_rtl.c", "1b004262376dd9908d77a3e020cbea9a251d3a28")
expected_game = once(pristine_game, '    .session_reset = &GameSessionReset,', '''    .session_reset = &GameSessionReset,
    .hardware_reset = &snes_beam_frame_driver_reset,
    .exec_state_bound = &snes_beam_frame_driver_exec_bound,
    .exec_state_save = &snes_beam_frame_driver_exec_save,
    .exec_state_load = &snes_beam_frame_driver_exec_load,''')
if canonical(game) != expected_game:
    raise ValueError("apply the pinned production beam execution patch first")
p=canonical(c)
p=once(p,'static RtlRollbackResidue s_loaded_execution;',r'''/* Title preflight for matching v6 execution payload. UR has no CX4. */
bool RtlExecutionStatePreflightNoCx4(const void *data, size_t size) {
  if (!data || !g_snes || !g_snes->cart || g_snes->cart->cx4 ||
      size != sizeof(uint32) + sizeof(RtlRollbackResidue)) return false;
  uint32 n;
  RtlRollbackResidue r;
  memcpy(&n,data,sizeof(n));
  memcpy(&r,(const uint8 *)data+sizeof(n),sizeof(r));
  uint8 *null_ram = NULL;
  bool t = true, f = false;
  if (n!=sizeof(r) || r.magic!=RTL_RB_RESIDUE_MAGIC ||
      r.version!=RTL_RB_RESIDUE_VERSION ||
      memcmp(&r.cpu.ram,&null_ram,sizeof null_ram) ||
      r.apu_frame_time_valid>1 || r.memsel>1 || r.interp_apu_driving>1 ||
      r.ppu_rb.oamInHigh>1 || r.ppu_rb.oamSecondWrite>1 ||
      r.frame_counter<0) return false;
  if (memcmp(&r.apu_port.timeValid,&t,sizeof t) &&
      memcmp(&r.apu_port.timeValid,&f,sizeof f)) return false;
  /* Unsigned subtraction is deliberate: the live queue counters wrap. */
  uint32_t depth=r.apu_port.qTail-r.apu_port.qHead;
  if (depth>APU_PORT_QUEUE_LEN || (depth && !r.apu_port.timeValid)) return false;
  uint64_t previous=0;
  for (uint32_t i=0;i<depth;i++) {
    const ApuPortWrite *w=&r.apu_port.queue[(r.apu_port.qHead+i)&(APU_PORT_QUEUE_LEN-1)];
    if (w->port>3 || (i && w->target_cycle<previous) ||
        w->target_cycle>r.apu_port.lastTarget) return false;
    previous=w->target_cycle;
  }
  if (depth && previous!=r.apu_port.lastTarget) return false;
  return true;
}
static RtlRollbackResidue s_loaded_execution;''')
q=once(canonical(h),'bool RtlLoadExecutionState(struct SaveLoadInfo *sli);','bool RtlLoadExecutionState(struct SaveLoadInfo *sli);\nbool RtlExecutionStatePreflightNoCx4(const void *data, size_t size);')
g=once(canonical(game),'#include "beam_frame_driver.h"','#include "beam_frame_driver.h"\n#include "common_rtl.h"\n#include "snes/saveload.h"\n#include <string.h>')
g=once(g,'const RtlGameInfo kGameInfo = {',r'''/* Guard identity distinguishes this exact native execution ABI from legacy
 * RTLS, which lacks the information required to resume safely. */
static const char *GameSnapshotIdentity(void) { return "ur-usa-native-exec-v1"; }
static bool GameSnapshotPreflight(const void *data, size_t size) {
    uint32_t version, stored_version;
    size_t guest=RtlSnapshotGuestSize(&version);
    if (!data || guest<8 || guest>size || size-guest<5) return false;
    const uint8_t *p=data;
    memcpy(&stored_version,p+4,sizeof stored_version);
    if (stored_version!=version) return false;
    const uint8_t *b=p+guest;
    if (b[0]!=1 || b[4]>1 || (!(b[1]|b[2]|b[3]) && b[4])) return false;
    return RtlExecutionStatePreflightNoCx4(b+5,size-guest-5);
}
static void GameSavePosition(SaveLoadInfo *sli) {
    uint8_t bytes[5];
    if (snes_beam_frame_driver_exec_save(bytes,sizeof bytes)!=sizeof bytes) {
        RtlStateStreamFail(sli); return;
    }
    sli->func(sli,bytes,sizeof bytes);
    RtlSaveExecutionState(sli);
}
static void GameLoadPosition(SaveLoadInfo *sli,uint32_t version) {
    (void)version;
    uint8_t bytes[5]={0};
    sli->func(sli,bytes,sizeof bytes);
    if (!snes_beam_frame_driver_exec_load(bytes,sizeof bytes) ||
        !RtlLoadExecutionState(sli)) RtlStateStreamFail(sli);
}
static void GamePositionLoaded(uint32_t version) {
    (void)version;
    RtlApplyExecutionState();
}
const RtlGameInfo kGameInfo = {''')
g=once(g,'    .session_reset = &GameSessionReset,','''    .session_reset = &GameSessionReset,
    .snapshot_guard_identity = &GameSnapshotIdentity,
    .snapshot_preflight = &GameSnapshotPreflight,
    .state_save_extra = &GameSavePosition,
    .state_load_extra = &GameLoadPosition,
    .on_state_loaded = &GamePositionLoaded,''')
for path,contents in ((c,p),(h,q),(game,g)): path.write_bytes(contents.encode('utf-8'))
