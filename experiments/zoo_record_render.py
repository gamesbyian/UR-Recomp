"""Bounded actual formatted-record bus return witness; no render/course credit."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import struct
import sys
from pathlib import Path

EARNED = b"record:_mike_\xef\x02__(0:25.10)\xff"
UNEARNED = b"record:_someone_\xef\x02__\xff"
STRINGS = {1: EARNED, 2: UNEARNED}
BASE = 0x101
CAP = 12000

def once(s, a, b):
    if s.count(a) != 1:
        raise ValueError("source anchor missing/duplicate: " + a)
    return s.replace(a, b, 1)

def sha(b):
    return hashlib.sha256(b).hexdigest()

def instrument(original, reference, native):
    if original.read_bytes() != reference.read_bytes():
        raise ValueError("reference getter source closure differs")
    common = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int ur_record_case(const unsigned char *ram, int off, unsigned width)
{
    static const unsigned char earned[]="record:_mike_\xef\x02__(0:25.10)\xff";
    static const unsigned char unearned[]="record:_someone_\xef\x02__\xff";
    if (off<0x101 || off>=0x101+sizeof(earned)-1) return 0;
    if (memcmp(ram+0x101,earned,sizeof(earned)-1)==0) return 1;
    if (off<0x101+sizeof(unearned)-1 &&
        memcmp(ram+0x101,unearned,sizeof(unearned)-1)==0) return 2;
    return 0;
}
static unsigned ur_record_count=0;
static int ur_record_admit(void)
{
    if (++ur_record_count<=12000) return 1;
    if (ur_record_count==12001) fprintf(stderr,"ZOO_RECORD_TRUNCATED\n");
    return 0;
}
'''
    o = original.read_text()
    original_hook = common + r'''
#include "ppu.h"
static void ur_record_original(unsigned address,unsigned width,unsigned value)
{
    static const bool enabled=getenv("UR_ZOO_RECORD_READS")!=NULL;
    if (!enabled || CPU.InDMAorHDMA) return;
    unsigned bank=(address>>16)&255, off=address&65535;
    if (!(bank==0x7e || ((bank&0x40)==0 && off<0x2000))) return;
    int kind=ur_record_case(Memory.RAM,off,width);
    if (!kind || !ur_record_admit()) return;
    fprintf(stderr,"ZOO_RECORD case=%d f=%u off=%04X w=%u v=%04X site=%02X%04X\n",
            kind,(unsigned)IPPU.TotalEmulatedFrames,off,width,value,
            (unsigned)Registers.PB,(unsigned)Registers.PCw);
}
'''
    anchor="inline uint8 S9xGetByte (uint32 Address)"
    o=once(o,anchor,original_hook+"\n"+anchor)
    for statement,width,value in [
        ("byte = *(GetAddress + (Address & 0xffff));",1,"byte"),
        ("word = READ_WORD(GetAddress + (Address & 0xffff));",2,"word")]:
        o=once(o,statement,statement+"\n\t\tur_record_original(Address,"+str(width)+","+value+");")
    original.write_text(o)
    n=native.read_text()
    nhook=common+r'''
static unsigned ur_record_depth;
static int ur_record_native_case(CpuState *cpu,uint8 bank,uint16 addr,unsigned width)
{
    static int enabled=-1;
    if (enabled<0) enabled=getenv("UR_ZOO_RECORD_READS")!=NULL;
    if (!enabled) return 0;
    int off=cpu_wram_offset(bank,addr);
    if (off<0 || (width==2 && cpu_wram_offset(bank,(uint16)(addr+1))!=off+1)) return 0;
    return ur_record_case(cpu->ram,off,width);
}
static void ur_record_native(CpuState *cpu,uint8 bank,uint16 addr,
                              unsigned width,unsigned value,int kind,int frame)
{
    extern const char *g_last_recomp_func;
    extern uint32_t g_interp_wlog_pc24;
    if (!kind || !ur_record_admit()) return;
    fprintf(stderr,"ZOO_RECORD case=%d f=%d off=%04X w=%u v=%04X site=%06X:%s\n",
            kind,frame,(unsigned)cpu_wram_offset(bank,addr),width,value,
            (unsigned)(g_interp_wlog_pc24&0xffffffu),
            g_last_recomp_func?g_last_recomp_func:"?");
}
'''
    for width,typ in ((1,"uint8"),(2,"uint16")):
        bits=width*8
        anchor=f"{typ} cpu_read{bits}(CpuState *cpu, uint8 bank, uint16 addr) {{"
        impl=f"ur_record_read{bits}_impl"
        wrapper=(nhook if width==1 else "")+f'''
static {typ} {impl}(CpuState *cpu,uint8 bank,uint16 addr);
{typ} cpu_read{bits}(CpuState *cpu, uint8 bank, uint16 addr) {{
    extern int snes_frame_counter;
    int frame=snes_frame_counter;
    int outer=(ur_record_depth++==0);
    int kind=outer?ur_record_native_case(cpu,bank,addr,{width}):0;
    {typ} value={impl}(cpu,bank,addr);
    --ur_record_depth;
    if (outer) ur_record_native(cpu,bank,addr,{width},value,kind,frame);
    return value;
}}
static {typ} {impl}(CpuState *cpu, uint8 bank, uint16 addr) {{
'''
        n=once(n,anchor,wrapper)
    native.write_text(n)
    print("Original direct-mapped actual getter returns; native outer actual helper returns; no added guest bus read.")

ROW=re.compile(r"^ZOO_RECORD case=([12]) f=(\d+) off=([0-9A-F]{4}) w=([12]) v=([0-9A-F]{4}) site=(\S+)$")

def witness(log, case):
    if "ZOO_RECORD_TRUNCATED" in log:
        raise ValueError("truncated formatted-record trace")
    target=STRINGS[case]
    rows=[]
    for line in log.splitlines():
        if not line.startswith("ZOO_RECORD "):
            continue
        m=ROW.fullmatch(line)
        if not m: raise ValueError("malformed trace row: "+line)
        kind,f,off,width,value,site=m.groups()
        kind,f,off,width,value=int(kind),int(f),int(off,16),int(width),int(value,16)
        if kind!=case: continue
        if not (BASE<=off<BASE+len(target)) or value>=1<<(width*8):
            raise ValueError("invalid read payload")
        rows.append((f,off,value.to_bytes(width,"little"),site))
    matches=[]
    for i,(f,off,data,site) in enumerate(rows):
        if off!=BASE: continue
        pos=0
        sites=[]
        for g,a,d,s in rows[i:i+len(target)]:
            if g-f>1 or g<f or a!=BASE+pos: break
            d=d[:len(target)-pos]
            if d!=target[pos:pos+len(d)]: break
            pos+=len(d)
            sites.append(s)
            if pos==len(target):
                matches.append(dict(start_frame=f,end_frame=g,first_row=i,
                                    read_sites=sites,matched_hex=target.hex()))
                break
    return dict(case=case,rows=len(rows),matches=matches[:10],total_matches=len(matches))

def selftest():
    def mock(raw,case):
        return "\n".join(f"ZOO_RECORD case={case} f=1000 off={BASE+i:04X} w=1 v={b:04X} site=82AAAA"
                         for i,b in enumerate(raw))
    assert witness(mock(EARNED,1),1)["total_matches"]==1
    assert witness(mock(UNEARNED,2),2)["total_matches"]==1
    assert witness(mock(EARNED[:-1],1),1)["total_matches"]==0
    assert witness(mock(UNEARNED,1),1)["total_matches"]==0
    corrupt=bytearray(EARNED); corrupt[8]^=1
    assert witness(mock(corrupt,1),1)["total_matches"]==0
    assert witness(mock(EARNED,1).replace("off=0109","off=0108"),1)["total_matches"]==0
    try: witness(mock(EARNED,1)+"\nZOO_RECORD_TRUNCATED",1)
    except ValueError: pass
    else: raise AssertionError("truncation accepted")
    print("7 record-consumer positive/negative controls passed")

# Record screen is entered by actual source route, after the observed draw
# consumer and before the next A press. Preserve the total 60-frame wait.
TAGS = ("record-menu-10", "record-menu-30", "record-menu-60")
ANCHOR = "until 009F == 16 1200\nwait 60\n"
ROUTE = "until 009F == 16 1200\nwait 10\ndump record-menu-10\nwait 20\ndump record-menu-30\nwait 30\ndump record-menu-60\n"

def render_route(script):
    if script.count(ROUTE)==1 and ANCHOR not in script:
        return script
    return once(script, ANCHOR, ROUTE)

def pixels(raw, bmp):
    if len(bmp)<54 or bmp[:2]!=b"BM":
        raise ValueError("missing actual BMP")
    size,off=struct.unpack_from("<IxxxxI",bmp,2)
    w,h=struct.unpack_from("<ii",bmp,18)
    if (w,h)!=(256,224) or struct.unpack_from("<HHI",bmp,26)!=(1,24,0):
        raise ValueError("unexpected framebuffer geometry/format")
    if size!=len(bmp) or off!=54 or len(bmp)!=54+w*h*3 or len(raw)!=w*h*4:
        raise ValueError("incomplete framebuffer")
    rgb=b"".join(raw[i:i+3] for i in range(0,len(raw),4))
    row=w*3
    if b"".join(rgb[y*row:(y+1)*row] for y in range(h-1,-1,-1))!=bmp[54:]:
        raise ValueError("BMP/raw pixels disagree")
    if len(set(rgb))<3:
        raise ValueError("blank/degenerate framebuffer")
    return rgb

def render_selftest():
    route=render_route("start\n"+ANCHOR+"quit\n")
    assert render_route(route)==route
    assert sum(int(x.split()[1]) for x in route.splitlines() if x.startswith("wait "))==60
    for bad in ("missing", ANCHOR+ANCHOR):
        try: render_route(bad)
        except ValueError: pass
        else: raise AssertionError("ambiguous route accepted")
    raw=bytes([1,2,3,0])*256*224
    head=bytearray(54);head[:2]=b"BM"
    struct.pack_into("<IxxxxI",head,2,54+256*224*3,54)
    struct.pack_into("<IiiHHI",head,14,40,256,224,1,24,0)
    bmp=bytes(head)+bytes([1,2,3])*256*224
    assert len(pixels(raw,bmp))==256*224*3
    for r,b in ((raw[:-1],bmp),(raw,bmp[:-1]),(raw,bmp[:-1]+b"\x04")):
        try: pixels(r,b)
        except ValueError: pass
        else: raise AssertionError("invalid framebuffer accepted")
    print("render route and actual framebuffer positive/negative controls passed")

def execute(args):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
    import probe_original_event_complete as event
    from types import SimpleNamespace
    args.out.mkdir(parents=True)
    real_run=subprocess.run
    receipts=[]
    traced={"cold-original-earned":1,"cold-native-earned":1,
            "cold-original-unearned":2,"cold-native-unearned":2,
            "cold-native-host-disk":1}
    def capture(cmd,*a,**kw):
        cwd=kw.get("cwd")
        name=Path(cwd).name if cwd else ""
        if name in traced or name.startswith("consumer-control-"):
            route=Path(cwd)/"cold.script"
            route.write_text(render_route(route.read_text()))
        if name in traced:
            env=dict(kw.get("env") or {})
            env["UR_ZOO_RECORD_READS"]="1"
            kw["env"]=env
        p=real_run(cmd,*a,**kw)
        if name in traced or name.startswith("consumer-control-"):
            log=(p.stdout or "")+(p.stderr or "")
            (args.out/(name+".log")).write_text(log)
            receipts.append(dict(name=name,returncode=p.returncode))
            (args.out/"processes.json").write_text(json.dumps(receipts,indent=2))
        return p
    subprocess.run=capture
    try:
        result=event.main(["--case","zoom-zoo","--native-backend","pinned-baldosa",
            "--source-followthrough","--zoo-next-bowl","--rom",str(args.rom),
            "--core",str(args.core),"--native",str(args.native),"--snesref",str(args.snesref),
            "--work-dir",str(args.work),"--json-out",str(args.out/"producer.json")])
        if result!=0: raise ValueError("strict underlying event producer failed")
        report=json.loads((args.out/"producer.json").read_text())
        if not report["zoo_cold_record"]["guest_reload_passed"] or not report["zoo_host_save"]["host_disk_persistence_proven"]:
            raise ValueError("earned/unearned/disk guest control failed")
        replay=args.work/"zoom-zoo/replay"
        rows={}
        for name,case in traced.items():
            original=name.startswith("cold-original")
            folder="ref" if original else "native"
            traced_dir=replay/name
            seedtag="original-follow-32" if case==1 else "race-entered"
            seed=replay/folder/(seedtag+".sram.bin")
            if name=="cold-native-host-disk": seed=replay/folder/"host-exit.sram.bin"
            control=args.work/("consumer-control-"+name)
            control.mkdir()
            route=traced_dir/"cold.script"
            script=control/"cold.script"
            script.write_bytes(route.read_bytes())
            before=seed.read_bytes()
            cfg=SimpleNamespace(rom=args.rom,core=args.core,native=args.native,
                                snesref=args.snesref,sram=seed)
            log=(event.engine.run_reference(control,cfg,script,[]) if original
                 else event.run_pinned_baldosa(control,cfg,script,[],0))
            row=witness((args.out/(name+".log")).read_text(),case)
            row["frame_control"]=event.observed_dump_frame(log,"race-entered")
            row["frame_traced"]=event.observed_dump_frame((args.out/(name+".log")).read_text(),"race-entered")
            row["hashes"]={}
            dst=args.out/name
            dst.mkdir()
            shutil.copyfile(seed,dst/"seed.sram.bin")
            shutil.copyfile(script,dst/"cold.script")
            for ext,size in (("sram.bin",8192),("wram.bin",131072)):
                a=(traced_dir/folder/("race-entered."+ext)).read_bytes()
                b=(control/folder/("race-entered."+ext)).read_bytes()
                if len(a)!=size or len(b)!=size: raise ValueError("incomplete raw capture")
                (dst/("traced."+ext)).write_bytes(a)
                (dst/("control."+ext)).write_bytes(b)
                row["hashes"][ext]=[sha(a),sha(b)]
                if ext.startswith("wram") and a[BASE:BASE+len(STRINGS[case])]!=STRINGS[case]:
                    raise ValueError("actual formatted buffer differs from authentic prior witness")
            row["noninterference"]=(all(a==b for a,b in row["hashes"].values())
                 and row["frame_control"]==row["frame_traced"] and seed.read_bytes()==before)
            row["render_frames"]={}
            for tag in TAGS:
                ta=event.observed_dump_frame((args.out/(name+".log")).read_text(),tag)
                tb=event.observed_dump_frame(log,tag)
                if ta!=tb: raise ValueError("render capture changed frame label")
                paths=[]
                for label,root in (("traced",traced_dir/folder),("control",control/folder)):
                    raw=(root/(tag+".fb.bgrx")).read_bytes()
                    bmp=(root/(tag+".fb.bmp")).read_bytes()
                    rgb=pixels(raw,bmp)
                    paths.append(rgb)
                    (dst/(label+"-"+tag+".fb.bgrx")).write_bytes(raw)
                    (dst/(label+"-"+tag+".fb.bmp")).write_bytes(bmp)
                if paths[0]!=paths[1]: raise ValueError("trace changed rendered pixels")
                row["render_frames"][tag]={"frame":ta,"bgr_sha256":sha(paths[0]),"trace_control_equal":True}
            rows[name]=row
            (args.out/"consumer.json").write_text(json.dumps(dict(rows=rows,usa_course_credit=0,
                rendering_proven=False,source_compatibility="same instrumented binary enabled/disabled"),indent=2))
        if len(receipts)!=10 or any(x["returncode"]!=0 for x in receipts):
            raise ValueError("not all ten traced/control processes completed")
        if not all(r["noninterference"] for r in rows.values()):
            raise ValueError("trace changed actual full cold state")
        if not all(r["total_matches"] for r in rows.values()):
            raise ValueError("complete ordered returned-byte witness missing; inspect actual captured sites")
        print("All five actual cold draw sequences and three paired framebuffer captures per scenario retained; independent visual adjudication required, no course admission.")
    finally:
        subprocess.run=real_run

def main():
    ap=argparse.ArgumentParser()
    sub=ap.add_subparsers(dest="mode",required=True)
    p=sub.add_parser("instrument")
    for key in ("original","reference","native"):
        p.add_argument("--"+key,type=Path,required=True)
    sub.add_parser("selftest")
    p=sub.add_parser("execute")
    for key in ("work","out","rom","core","native","snesref"):
        p.add_argument("--"+key,type=Path,required=True)
    a=ap.parse_args()
    if a.mode=="instrument": instrument(a.original,a.reference,a.native)
    elif a.mode=="selftest": selftest(); render_selftest()
    else: execute(a)

if __name__=="__main__":
    main()
