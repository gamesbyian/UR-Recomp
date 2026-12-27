import argparse
from pathlib import Path
import subprocess
import tempfile

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from baldosa_beam_execution_state_patch import patch_hdma_first_slot, patch_vblank_replay, git_blob

def extract(src,start,end):
    a=src.index(start)
    return src[a:src.index(end,a)]

def qualify(beam,dma,ref,dma_header):
    for source, pin in ((beam, "769bd864cf08ed1d1b652b6d5d548b87b256a236"),
                        (dma, "ac35a3045186a814bbab13ffe9cd16fdee325687"),
                        (dma_header, "f55baf89191fac1ef5e59eec02e3f193ce32457a"),
                        (ref, "ae00a5f3ad1e3c0edc97f5a65356b86459e8c4e0")):
        if git_blob(source.encode()) != pin:
            raise ValueError("pinned HDMA source drift")
    assert "CPU.V_Counter <= PPU.ScreenHeight" in ref
    assert "S9xStartHDMA();" in ref
    assert "S9xDoHDMA(PPU.HDMA)" in ref
    assert "dma_initHdma(g_snes->dma);" in beam
    assert "line <= 224" in beam
    assert "ppu_rasterTakeHdmaen(&hdmaen)" in beam
    functions=extract(dma,"static void dma_hdmaLoadDescriptor(","/* ── HDMA")
    offsets=extract(dma,"static const int bAdrOffsets","static void dma_transferByte")
    driver=extract(beam,"void snes_beam_frame_driver_draw_ppu_frame(void)","void snes_beam_frame_driver_reset(void)")
    candidate=extract(patch_vblank_replay(patch_hdma_first_slot(beam)),"void snes_beam_frame_driver_draw_ppu_frame(void)","void snes_beam_frame_driver_reset(void)")
    reset=extract(beam,"void snes_beam_frame_driver_reset(void)","\n}")+"\n}\n"
    dma_reset=extract(dma,"void dma_reset(Dma* dma)","void dma_saveload(")
    header=r"""
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
typedef struct { unsigned oamAdr; bool oamInHigh,oamSecondWrite; } Ppu;
typedef struct Snes Snes;
typedef struct Dma Dma;
"""+extract(dma_header,"typedef struct DmaChannel {","Dma* dma_init(")+r"""
struct Snes { Dma *dma; Ppu *ppu; };
static uint32_t s_resume_pc;
static bool s_wai_halted;
static Dma unit;
static Ppu ppu;
static Snes snes={&unit,&ppu},*g_snes=&snes;
static Ppu *g_ppu=&ppu;
enum {kPpuWlogCpu,kPpuWlogHdma};
static int g_ppu_wlog_src;
static uint8_t mem[65536], port[256], pixels[225], logv[2048], logb[2048];
static unsigned writes, pending_at;
static uint8_t pending_mask;
static bool vblank_pending, line_zero_pending;
static uint8_t snes_read(Snes *s,uint32_t addr) { (void)s; return mem[addr&65535]; }
static void dma_transferByte(Dma*d,uint16_t a,uint8_t bank,uint8_t b,bool from,int ch) {
 (void)d;(void)bank;(void)from;(void)ch; assert(writes<2048); logb[writes]=b;logv[writes++]=mem[a];port[b]=mem[a];
}
static void snes_set_hdma_beam_enabled(Snes*s,bool v){(void)s;assert(!v);}
static void ppu_rasterRenderBegin(Ppu*p){(void)p;}
static void ppu_rasterRenderEnd(Ppu*p){(void)p;}
static unsigned row;
static void ppu_rasterApplyLine(Ppu*p,int n){
 (void)p;row=n;
 /* The preceding vblank sorts before V=0 in the pinned journal. */
 if((n==261||n==0)&&vblank_pending){port[0x26]=15;vblank_pending=false;}
 if(n==0&&line_zero_pending){port[0x26]=99;line_zero_pending=false;}
}
static bool ppu_rasterTakeHdmaen(uint8_t *m){if(pending_at && row==pending_at){*m=pending_mask;return true;}return false;}
static void dma_startDma(Dma*d,uint8_t m,bool h){assert(h);for(int i=0;i<8;i++){bool on=(m&(1<<i))!=0;if(on&&!d->channel[i].hdmaActive)d->hdmaPendingInit|=1<<i;else if(!on)d->hdmaPendingInit&=~(1<<i);d->channel[i].hdmaActive=on;}}
static void ppu_runLine(Ppu*p,int n){(void)p; pixels[n]=port[0x26];}
static void setup(void){
 memset(&unit,0,sizeof unit);unit.snes=&snes;memset(&ppu,0,sizeof ppu);
 memset(mem,0,sizeof mem);memset(port,0,sizeof port);memset(pixels,0,sizeof pixels);writes=0;pending_at=0;pending_mask=3;vblank_pending=false;line_zero_pending=false;
 unit.channel[0].hdmaActive=true;unit.channel[0].bAdr=0x26;unit.channel[0].aAdr=0x100;
}
"""
    tests=r"""
int main(void) {
 setup(); mem[0x100]=0x83;mem[0x101]=11;mem[0x102]=22;mem[0x103]=33;
 baseline();assert(pixels[1]==11&&pixels[2]==11&&pixels[3]==22);
 setup(); mem[0x100]=0x83;mem[0x101]=11;mem[0x102]=22;mem[0x103]=33;
 candidate();assert(pixels[1]==11&&pixels[2]==22&&pixels[3]==33&&pixels[224]==33);
 assert(writes==3&&unit.channel[0].terminated&&unit.channel[0].tableAdr==0x105);
 /* A preceding vblank write must be consumed before the first HDMA
    transfer, not overwrite it just before the first visible row. */
 setup();vblank_pending=true;mem[0x100]=0x82;mem[0x101]=7;mem[0x102]=8;
 candidate();assert(pixels[1]==7&&pixels[2]==8&&!vblank_pending);
 /* V=0 CPU writes retain their prior position relative to HDMA. */
 setup();vblank_pending=true;line_zero_pending=true;mem[0x100]=0x82;mem[0x101]=7;mem[0x102]=8;
 candidate();assert(pixels[1]==99&&pixels[2]==8&&!line_zero_pending);
 /* The final vblank HDMAEN is applied before initialization, including
    enabling a previously inactive channel and disabling an active one. */
 setup();unit.channel[0].hdmaActive=false;pending_at=261;pending_mask=1;
 mem[0x100]=1;mem[0x101]=7;candidate();assert(pixels[1]==7&&writes==1&&!unit.hdmaPendingInit);
 setup();pending_at=261;pending_mask=0;mem[0x100]=1;mem[0x101]=7;
 candidate();assert(writes==0&&pixels[1]==0&&!unit.channel[0].hdmaActive);
 /* Non-repeat holds the port for the full descriptor, then transfers anew. */
 setup();mem[0x100]=3;mem[0x101]=41;mem[0x102]=1;mem[0x103]=42;
 candidate();assert(pixels[1]==41&&pixels[2]==41&&pixels[3]==41&&pixels[4]==42&&writes==2);
 /* Indirect transfer consumes size, not table address. */
 setup();unit.channel[0].indirect=true;mem[0x100]=0x82;mem[0x101]=0;mem[0x102]=2;mem[0x200]=51;mem[0x201]=52;
 candidate();assert(pixels[1]==51&&pixels[2]==52&&writes==2&&unit.channel[0].size==0x202&&unit.channel[0].tableAdr==0x104);
 /* A late enable initializes in its first slot, writes in the next. */
 setup();unit.channel[0].hdmaActive=false;unit.channel[1].aAdr=0x300;unit.channel[1].bAdr=0x26;mem[0x300]=1;mem[0x301]=61;pending_at=4;
 candidate();assert(pixels[5]==0&&pixels[6]==0&&pixels[7]==61&&writes==1&&unit.hdmaPendingInit==0);
 /* All eight transfer modes consume exactly their byte count per slot. */
 for(int mode=0;mode<8;mode++){
 setup();unit.channel[0].mode=mode;mem[0x100]=0x82;
 for(int i=0;i<2*transferLength[mode];i++)mem[0x101+i]=i+1;
 candidate();assert(writes==2u*(unsigned)transferLength[mode]);
 for(unsigned i=0;i<writes;i++){assert(logv[i]==i+1);assert(logb[i]==0x26+bAdrOffsets[mode][i%transferLength[mode]]);}
 }
 /* 225 transfer slots: V=0 and HBlank after each visible row, including 224. */
 setup();mem[0x100]=0xff;mem[0x180]=0xe2;
 for(int i=0;i<127;i++)mem[0x101+i]=i+1;
 for(int i=0;i<98;i++)mem[0x181+i]=128+i;
 candidate();assert(writes==225&&pixels[224]==224&&port[0x26]==225&&unit.channel[0].terminated);
 /* Each subsequent frame must reload descriptors, not inherit termination or
    the prior frame's consumed indirect pointer. */
 setup();mem[0x100]=0x82;mem[0x101]=71;mem[0x102]=72;
 candidate();assert(writes==2&&unit.channel[0].terminated);
 mem[0x101]=73;mem[0x102]=74;
 candidate();assert(writes==4&&pixels[1]==73&&pixels[2]==74&&unit.channel[0].tableAdr==0x104);
 unit.channel[0].hdmaActive=false;candidate();assert(writes==4);
 unit.channel[0].hdmaActive=true;candidate();assert(writes==6&&pixels[1]==73&&pixels[2]==74);
 setup();unit.channel[0].indirect=true;mem[0x100]=0x82;mem[0x101]=0;mem[0x102]=2;
 mem[0x200]=75;mem[0x201]=76;candidate();candidate();
 assert(writes==4&&logv[0]==75&&logv[1]==76&&logv[2]==75&&logv[3]==76&&unit.channel[0].size==0x202);
 /* Independent colour-math channel: initial slot advances both channels in
    hardware channel order, including the nonrepeat descriptor transition. */
 setup();unit.channel[1].hdmaActive=true;unit.channel[1].bAdr=0x31;unit.channel[1].mode=1;unit.channel[1].aAdr=0x300;
 mem[0x100]=0x82;mem[0x101]=81;mem[0x102]=82;
 mem[0x300]=1;mem[0x301]=0x44;mem[0x302]=0x20;
 mem[0x303]=1;mem[0x304]=0x84;mem[0x305]=0x40;
 candidate();assert(writes==6&&pixels[1]==81&&pixels[2]==82);
 assert(logb[0]==0x26&&logb[1]==0x31&&logb[2]==0x32&&logb[3]==0x26&&logb[4]==0x31&&logb[5]==0x32);
 assert(logv[1]==0x44&&logv[2]==0x20&&logv[4]==0x84&&logv[5]==0x40);
 /* Zero descriptor and disabled channel never transfer. */
 setup();candidate();assert(writes==0);
 setup();unit.channel[0].hdmaActive=false;mem[0x100]=1;mem[0x101]=99;candidate();assert(writes==0);
 /* Exercise the actual pinned DMA reset and registered beam reset hook
    after a live consumed descriptor, not just the fixture setup. */
 setup();mem[0x100]=0x82;mem[0x101]=91;mem[0x102]=92;candidate();
 assert(writes==2&&unit.channel[0].terminated);
 unit.hdmaPendingInit=2;unit.dmaTimer=99;unit.dmaBusy=true;
 s_resume_pc=0x123456;s_wai_halted=true;
 dma_reset(&unit);snes_beam_frame_driver_reset();
 assert(!s_resume_pc&&!s_wai_halted&&!unit.hdmaPendingInit&&!unit.dmaTimer&&!unit.dmaBusy);
 for(int i=0;i<8;i++)assert(!unit.channel[i].hdmaActive&&!unit.channel[i].terminated&&!unit.channel[i].doTransfer&&unit.channel[i].fromB);
 candidate();assert(writes==2);
 unit.channel[0].hdmaActive=true;unit.channel[0].mode=0;unit.channel[0].indirect=false;
 unit.channel[0].fromB=false;unit.channel[0].aBank=0;unit.channel[0].aAdr=0x100;unit.channel[0].bAdr=0x26;
 candidate();assert(writes==4&&pixels[1]==91&&pixels[2]==92);
 /* Uniracers OAM high-table pin is preserved through the consuming slot. */
 setup();g_hdma_oamdata_at_10c=true;unit.channel[0].bAdr=4;mem[0x100]=1;mem[0x101]=12;
 candidate();assert(writes==1&&ppu.oamAdr==12&&ppu.oamInHigh&&!ppu.oamSecondWrite);
 puts("actual pinned HDMA/beam positive and negative controls passed");
}
"""
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)
        c=p/"fixture.c"
        c.write_text(header+offsets+functions+reset+dma_reset+driver.replace("snes_beam_frame_driver_draw_ppu_frame","baseline")+candidate.replace("snes_beam_frame_driver_draw_ppu_frame","candidate")+tests)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(c),"-o",str(p/"fixture")],check=True)
        subprocess.run([str(p/"fixture")],check=True)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("game",type=Path)
    a.add_argument("reference",type=Path)
    args=a.parse_args()
    root=args.game/"snesrecomp/runner/src"
    read=lambda p: p.read_bytes().replace(b"\r\n", b"\n").decode()
    qualify(read(root/"beam_frame_driver.c"),read(root/"snes/dma.c"),read(args.reference/"cpuexec.cpp"),read(root/"snes/dma.h"))
if __name__=="__main__":
    main()
