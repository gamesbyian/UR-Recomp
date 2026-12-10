#!/usr/bin/env python3
"""Restore the execution position and APU clock in guarded UR-native saves.

Only same pinned native ABI snapshots are supported. Legacy RTLS lacks the
execution position and is rejected, not migrated. CRC is corruption detection,
not authentication; do not import untrusted snapshots. SRAM/profile persistence
is separate. Private rollback envelope and shared RTLS version stay unchanged.

Causal proof: 48369679415, 48427078860, 48435672299. Added PPU/bridge bounds
require independent exact-source qualification before integration.
"""
import argparse
from pathlib import Path
from baldosa_beam_execution_state_patch import git_blob, patch as beam_patch
from baldosa_apu_rollback_clock_patch import transform as apu_transform

def read(path):
    return path.read_bytes().replace(b"\r\n",b"\n").decode("utf-8")

def patch(root):
    # These two runtime transforms must already have been applied, in order.
    pins = {
        "snesrecomp/runner/src/common_rtl.h": "1b13e0c836b121f7f38942c8651dbd7bbc75dc67",
        "snesrecomp/runner/src/snes/interp_bridge.c": "23d8621887eeeb8d77619197335ac5b977151a75",
        "snesrecomp/runner/src/snes/interp_bridge.h": "08a5f997a1e6b69b949e8dfa7687bc9e30821e91",
    }
    for rel, expected in pins.items():
        if git_blob(read(root/rel).encode()) != expected:
            raise ValueError("persistent-state source pin mismatch: "+rel)
    if "RTL_RB_CLOCK_MAGIC" not in read(root/"snesrecomp/runner/src/common_rtl.c"):
        raise ValueError("apply private APU rollback clock patch first")
    if ".exec_state_load = &snes_beam_frame_driver_exec_load" not in read(root/"src/game_rtl.c"):
        raise ValueError("apply beam execution-state patch first")
    c=root/'snesrecomp/runner/src/common_rtl.c'; h=root/'snesrecomp/runner/src/common_rtl.h'; game=root/'src/game_rtl.c'
    def once(s,a,b):
        if s.count(a)!=1: raise ValueError(a)
        return s.replace(a,b,1)
    p=read(c)
    p=once(p,'static RtlRollbackResidue s_loaded_execution;',r'''/* Title-specific persistent clock; shared RTLS and rollback APIs stay unchanged. */
    static RtlApuFrameClock s_title_clock;
    void RtlSaveTitleClock(SaveLoadInfo *sli) {
      RtlApuFrameClock c=g_apu_frame_clock;
      sli->func(sli,&c,sizeof(c));
    }
    void RtlLoadTitleClock(SaveLoadInfo *sli) {
      sli->func(sli,&s_title_clock,sizeof(s_title_clock));
    }
    void RtlApplyTitleClock(void) {
      g_apu_frame_clock=s_title_clock;
    }
    /* Title preflight for matching v6 execution payload. UR has no CX4. */
    bool RtlExecutionStatePreflightNoCx4(const void *data, size_t size) {
      if (!data || !g_snes || !g_snes->cart || g_snes->cart->cx4 ||
          size != sizeof(uint32) + sizeof(RtlRollbackResidue) + sizeof(RtlApuFrameClock)) return false;
      uint32 n;
      RtlRollbackResidue r;
      memcpy(&n,data,sizeof(n));
      memcpy(&r,(const uint8 *)data+sizeof(n),sizeof(r));
      if (n!=sizeof(r) || r.magic!=RTL_RB_RESIDUE_MAGIC ||
          r.version!=RTL_RB_RESIDUE_VERSION || r.cpu.ram!=NULL ||
          r.apu_frame_time_valid>1 || r.memsel>1 || r.interp_apu_driving>1)
        return false;
      const CpuState *cpu=&r.cpu;
      if (cpu->m_flag>1 || cpu->x_flag>1 || cpu->emulation>1 ||
          cpu->_flag_N>1 || cpu->_flag_V>1 || cpu->_flag_Z>1 ||
          cpu->_flag_C>1 || cpu->_flag_I>1 || cpu->_flag_D>1 ||
          (cpu->host_return_valid!=0 && cpu->host_return_valid!=2 &&
           cpu->host_return_valid!=3)) return false;
      if (r.ppu_rb.oamInHigh>1 || r.ppu_rb.oamSecondWrite>1 ||
          !interp_bridge_rb_state_preflight(r.interp,sizeof(r.interp))) return false;
      const ApuPortSched *q=&r.apu_port;
      const unsigned char *repr=(const unsigned char *)&q->timeValid;
      _Static_assert(sizeof(bool)==1, "guard requires one-byte bool");
      if (*repr>1) return false;
      uint32 count=q->qTail-q->qHead;
      if (count>APU_PORT_QUEUE_LEN || (count && !q->timeValid)) return false;
      if (q->timeValid && (q->guestAnchor>q->lastGuest ||
                           q->targetAnchor>q->lastTarget)) return false;
      uint64_t last=0;
      for (uint32 i=0;i<count;i++) {
        const ApuPortWrite *w=&q->queue[(q->qHead+i)&(APU_PORT_QUEUE_LEN-1)];
        if (w->port>3 || (i && w->target_cycle<last)) return false;
        last=w->target_cycle;
      }
      if (count && last!=q->lastTarget) return false;
      RtlApuFrameClock clock;
      memcpy(&clock,(const uint8 *)data+sizeof(n)+sizeof(r),sizeof(clock));
      return clock.start_guest<=clock.next_guest &&
          clock.last_duration==clock.next_guest-clock.start_guest &&
          clock.next_guest<=UINT64_MAX/2 &&\n      clock.start_master<=UINT64_MAX/RTL_APU_CYCLES_PER_FRAME &&\n      cpu->master_cycles<=UINT64_MAX/RTL_APU_CYCLES_PER_FRAME;
    }
    static RtlRollbackResidue s_loaded_execution;''')
    q=once(read(h),'bool RtlLoadExecutionState(struct SaveLoadInfo *sli);','bool RtlLoadExecutionState(struct SaveLoadInfo *sli);\nbool RtlExecutionStatePreflightNoCx4(const void *data, size_t size);\nvoid RtlSaveTitleClock(struct SaveLoadInfo *sli);\nvoid RtlLoadTitleClock(struct SaveLoadInfo *sli);\nvoid RtlApplyTitleClock(void);')
    g=once(read(game),'#include "beam_frame_driver.h"','#include "beam_frame_driver.h"\n#include "common_rtl.h"\n#include "snes/saveload.h"\n#include "cpu_state.h"\n#include <string.h>')
    g=once(g,'const RtlGameInfo kGameInfo = {',r'''/* Guard identity distinguishes this exact native execution ABI from legacy
     * RTLS, which lacks the information required to resume safely. */
    static const char *GameSnapshotIdentity(void) { return "ur-usa-native-exec-v2"; }
    static bool GameSnapshotPreflight(const void *data, size_t size) {
        uint32_t version, stored_version;
        size_t guest=RtlSnapshotGuestSize(&version);
        if (!data || guest<8 || guest>size || size-guest<5) return false;
        const uint8_t *p=data;
        memcpy(&stored_version,p+4,sizeof stored_version);
        if (stored_version!=version) return false;
        const uint8_t *b=p+guest;
        uint32_t pc=(uint32_t)b[1] | ((uint32_t)b[2]<<8) | ((uint32_t)b[3]<<16);
        if (b[0]!=1 || b[4]>1 || (!pc && b[4]) ||
            (pc && !cpu_pc24_resumable(pc))) return false;
        return RtlExecutionStatePreflightNoCx4(b+5,size-guest-5);
    }
    static void GameSavePosition(SaveLoadInfo *sli) {
        uint8_t bytes[5];
        if (snes_beam_frame_driver_exec_save(bytes,sizeof bytes)!=sizeof bytes) {
            RtlStateStreamFail(sli); return;
        }
        sli->func(sli,bytes,sizeof bytes);
        RtlSaveExecutionState(sli);
        RtlSaveTitleClock(sli);
    }
    static void GameLoadPosition(SaveLoadInfo *sli,uint32_t version) {
        (void)version;
        uint8_t bytes[5]={0};
        sli->func(sli,bytes,sizeof bytes);
        if (!snes_beam_frame_driver_exec_load(bytes,sizeof bytes) ||
            !RtlLoadExecutionState(sli)) { RtlStateStreamFail(sli); return; }
        RtlLoadTitleClock(sli);
    }
    static void GamePositionLoaded(uint32_t version) {
        (void)version;
        RtlApplyExecutionState();
        RtlApplyTitleClock();
    }
    const RtlGameInfo kGameInfo = {''')
    g=once(g,'    .session_reset = &GameSessionReset,','''    .session_reset = &GameSessionReset,
        .snapshot_guard_identity = &GameSnapshotIdentity,
        .snapshot_preflight = &GameSnapshotPreflight,
        .state_save_extra = &GameSavePosition,
        .state_load_extra = &GameLoadPosition,
        .on_state_loaded = &GamePositionLoaded,''')
    bridge=root/'snesrecomp/runner/src/snes/interp_bridge.c'
    bridge_h=root/'snesrecomp/runner/src/snes/interp_bridge.h'
    b=read(bridge)
    bh=read(bridge_h)
    b=once(b,'size_t interp_bridge_rb_state_size(void) { return sizeof(InterpBridgeRbState); }',r'''size_t interp_bridge_rb_state_size(void) { return sizeof(InterpBridgeRbState); }
    
    /* Persistent callers must validate the opaque payload before guest mutation.
     * Internal rollback retains its existing process-local contract. */
    bool interp_bridge_rb_state_preflight(const void *in, size_t size) {
        InterpBridgeRbState s;
        if (!in || size < sizeof(s)) return false;
        memcpy(&s,in,sizeof(s));
        if (s.magic != INTERP_BRIDGE_RB_MAGIC ||
            (s.bus_timing_active != 0 && s.bus_timing_active != 1) ||
            (s.lle_wai_yield != 0 && s.lle_wai_yield != 1) ||
            (s.lle_resume_pc24 && !cpu_pc24_resumable(s.lle_resume_pc24)))
            return false;
        for (unsigned i=0;i<64;i++)
            if (s.dynamic_values[i].valid>1 ||
                (s.dynamic_values[i].valid && s.dynamic_values[i].address>0xffffffu))
                return false;
        return true;
    }''')
    bh=once(bh,'size_t interp_bridge_rb_state_size(void);',
            'size_t interp_bridge_rb_state_size(void);\nbool interp_bridge_rb_state_preflight(const void *in, size_t size);')
    for path,contents in ((c,p),(h,q),(game,g),(bridge,b),(bridge_h,bh)):
        path.write_bytes(contents.encode("utf-8"))

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--game",required=True,type=Path)
    patch(parser.parse_args().game)
