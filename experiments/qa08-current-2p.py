#!/usr/bin/env python3
"""Current-epoch two-player raster diagnostic; no gameplay edits or gate credit."""
import hashlib, json, re, struct, sys
from pathlib import Path

def sha(b): return hashlib.sha256(b).hexdigest()
def replace_once(path, old, new):
    s=path.read_text()
    if s.count(old)!=1: raise ValueError("observer anchor drift: "+str(path))
    path.write_text(s.replace(old,new,1))

def patch_ref(root):
    # Observe after retro_run and increment, not by splitting a held input.
    front=root/"tools/snesref/frontend.cpp"
    replace_once(front,"        g_frame++;\n        trace_tick();",
        """        g_frame++;
        if (g_frame >= 3681 && g_frame <= 4052) {
            char tag[32];
            snprintf(tag, sizeof(tag), "phase_%06u", g_frame);
            do_dump(tag);
        }
        trace_tick();""")

def patch(root):
    host=root/"runner/src/desktop/host_main.c"
    compose="""  ComposeOsd(pixel_buffer, pitch, g_snes_width * render_scale,
             g_snes_height * render_scale, 2);
"""
    anchor="  FrameDump_Ppu(dump_frame, g_ppu);\n"
    replace_once(host,compose,"")
    replace_once(host,anchor,anchor+compose)
    fd=root/"runner/src/framedump.c"
    anchor="""    snprintf(path, sizeof(path), "%s/frame_%06u_vram.bin", g_framedump_dir, frame);
"""
    extra="""    snprintf(path, sizeof(path), "%s/frame_%06u_oam.bin", g_framedump_dir, frame);
    f = fopen(path, "wb");
    if (f) { fwrite(ppu->oam, 1, sizeof(ppu->oam), f); fwrite(ppu->highOam, 1, sizeof(ppu->highOam), f); fclose(f); }
"""
    replace_once(fd,anchor,extra+anchor)

def bmp(path):
    b=path.read_bytes()
    if b[:2]!=b"BM" or struct.unpack_from("<I",b,10)[0]!=54 or struct.unpack_from("<ii",b,18)!=(256,-224) or struct.unpack_from("<H",b,28)[0]!=32 or len(b)!=54+256*224*4:
        raise ValueError("not exact top-down 256x224 BGRA: "+str(path))
    return b[54:]

def score(a,b):
    if len(a)!=len(b) or len(a)!=256*224*4: raise ValueError("invalid raster")
    gray=[]; chrom=[]; wrong=0
    for i in range(256*224):
        k=i*4
        x=tuple(c>>3 for c in a[k:k+3])
        y=tuple(c>>3 for c in b[k:k+3])
        if x!=y: wrong+=1
        if max(abs(p-q) for p,q in zip(x,y))<=1: continue
        (gray if len(set(x))==len(set(y))==1 else chrom).append(i)
    mask=b"".join(struct.pack("<I",i) for i in chrom)
    return dict(wrong_rgb5=wrong,gray_large=len(gray),chromatic_large=len(chrom),
                chromatic_mask_sha256=sha(mask),historical_mask=(sha(mask)=="9331534bc26928e66949644303bf1f4ae9b1185436f0090923a1f6dd6219da15"),
                historical_box_count=sum(202<=i%256<=227 and 91<=i//256<=153 for i in chrom))

def compare(root,out):
    logs={s:(out/(s+".log")).read_text(errors="replace") for s in ("reference","native")}
    if "new_renderer=0" not in logs["native"]: raise ValueError("native legacy renderer not established")
    # Independent native/original producer indices both denote the completed zero-based simulation.
    # No shift or historic CRC equality is imposed; this is a same-index census only.
    rows=[]
    p=root/"native/frames"
    q=root/"ref/state"
    native={}
    for f in range(4027,4180):
        w=(p/f"frame_{f:06d}_wram.bin").read_bytes()
        o=(p/f"frame_{f:06d}_oam.bin").read_bytes()
        c=(p/f"frame_{f:06d}_cgram.bin").read_bytes()
        if (len(w),len(o),len(c))!=(131072,544,512): raise ValueError("incomplete native provenance")
        native[f]=(w,o,c)
    for g in list(range(4028,4037))+list(range(4044,4053))+list(range(4172,4181)):
        f=g-1
        stem=q/f"phase_{g:06d}"
        def load(s): return stem.with_name(stem.name+"."+s).read_bytes()
        info=json.loads(load("info.json"))
        if (info["frame"],info["fb_frame"],info["fb_width"],info["fb_height"])!=(g,g,256,224):
            raise ValueError("original postrun/callback label mismatch")
        w,o,c=map(load,("wram.bin","oam.bin","cgram.bin"))
        if (len(w),len(o),len(c))!=(131072,544,512): raise ValueError("incomplete original provenance")
        a=(root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes()
        if score(a,load("fb.bgrx"))["wrong_rgb5"]: raise ValueError("postrun raster does not match callback")
        b=bmp(p/f"frame_{f:06d}.bmp")
        nw,no,nc=native[f]
        nearby=[]
        for n in range(max(4027,f-4),min(4179,f+4)+1):
            x,y,z=native[n]
            nearby.append(dict(offset=n-f,oam_differing_bytes=sum(i!=j for i,j in zip(o,y)),
                cgram_differing_bytes=sum(i!=j for i,j in zip(c,z)),
                wram_differing_bytes=sum(i!=j for i,j in zip(w,x)),
                native_medal_slots=[y[4*i+2] for i in (112,113,114)]))
        # No raw assets, saves or WRAM are published.
        rows.append(dict(frame=f,original_host_frame=g,original_sha256=sha(a),native_sha256=sha(b),
            original_menu=w[0x9f],native_menu=nw[0x9f],original_track=w[0xce],native_track=nw[0xce],
            original_in_race=w[0x313],native_in_race=nw[0x313],
            original_oam_sha256=sha(o),native_oam_sha256=sha(no),
            original_cgram_sha256=sha(c),native_cgram_sha256=sha(nc),
            original_medal_slots=[o[4*i+2] for i in (112,113,114)],
            native_medal_slots=[no[4*i+2] for i in (112,113,114)],
            nearby=nearby,**score(a,b)))
    (out/"comparison.json").write_text(json.dumps(dict(rows=rows,registration="original callback f and postrun f+1 cross-checked by RGB5; native completed index f; no beam equivalence claimed",scope="postrun snapshot and pre-OSD native raster; not effective scanline ownership",course_credit=0),indent=2))
def compare_onset(root,out):
    # Compare actual completed field labels, with the immediately previous
    # native field as a diagnostic only. No raw RAM or raster is retained.
    p=root/"native/frames"
    q=root/"ref/state"
    prev=None
    rows=[]
    def read_native(f):
        return tuple((p/f"frame_{f:06d}_{suffix}.bin").read_bytes()
                     for suffix in ("wram","oam","cgram"))
    def diff(a,b): return sum(i!=j for i,j in zip(a,b))
    def flags(w): return [w[0x9f],w[0xce],w[0x313]]
    def rgbhash(b):
        # Only normalized RGB5, excluding uninitialized fourth byte.
        return sha(bytes(c>>3 for i,c in enumerate(b) if i%4!=3))
    for f in range(3680,4052):
        stem=q/f"phase_{f+1:06d}"
        def load(s): return stem.with_name(stem.name+"."+s).read_bytes()
        info=json.loads(load("info.json"))
        if (info["frame"],info["fb_frame"],info["fb_width"],info["fb_height"])!=(f+1,f+1,256,224):
            raise ValueError("original label mismatch")
        orig=tuple(load(s+".bin") for s in ("wram","oam","cgram"))
        nat=read_native(f)
        if tuple(map(len,orig))!=(131072,544,512) or tuple(map(len,nat))!=(131072,544,512):
            raise ValueError("snapshot length mismatch")
        a=(root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes()
        b=bmp(p/f"frame_{f:06d}.bmp")
        if len(a)!=256*224*4 or rgbhash(a)!=rgbhash(load("fb.bgrx")):
            raise ValueError("callback raster mismatch")
        ah,bh=rgbhash(a),rgbhash(b)
        row=dict(frame=f,original_flags=flags(orig[0]),native_flags=flags(nat[0]),
                 same=[diff(x,y) for x,y in zip(orig,nat)],
                 same_rgb5=ah==bh)
        if prev is not None:
            row.update(previous=[diff(x,y) for x,y in zip(orig,prev[0])],
                       previous_flags=flags(prev[0][0]),previous_rgb5=ah==prev[1])
        if f in (4031,4047):
            row["control"]=score(a,b)
        rows.append(row)
        prev=(nat,bh)
    by_f={r["frame"]:r for r in rows}
    if not by_f[4031]["control"]["historical_mask"] or by_f[4047]["control"]["wrong_rgb5"]:
        raise ValueError("historical positive/negative control lost")
    (out/"result-onset.json").write_text(json.dumps(dict(rows=rows,
        scope="completed frame labels; previous native field diagnostic only; same route and observer-only patches",
        course_credit=0),indent=2))

if __name__=="__main__":
    if sys.argv[1]=="patch": patch(Path(sys.argv[2]))
    elif sys.argv[1]=="patch-ref": patch_ref(Path(sys.argv[2]))
    elif sys.argv[1]=="compare": compare(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="compare-onset": compare_onset(Path(sys.argv[2]),Path(sys.argv[3]))
    else: raise ValueError("unknown command")
