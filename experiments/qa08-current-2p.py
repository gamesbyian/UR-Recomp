#!/usr/bin/env python3
"""Current-epoch two-player raster diagnostic; no gameplay edits or gate credit."""
import hashlib, json, re, struct, sys
from pathlib import Path

def sha(b): return hashlib.sha256(b).hexdigest()
def replace_once(path, old, new):
    s=path.read_text()
    if s.count(old)!=1: raise ValueError("observer anchor drift: "+str(path))
    path.write_text(s.replace(old,new,1))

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
    for f in range(3999,5296,16):
        a=(root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes()
        p=root/"native/frames"
        b=bmp(p/f"frame_{f:06d}.bmp")
        w=(p/f"frame_{f:06d}_wram.bin").read_bytes()
        o=(p/f"frame_{f:06d}_oam.bin").read_bytes()
        c=(p/f"frame_{f:06d}_cgram.bin").read_bytes()
        if (len(w),len(o),len(c))!=(131072,544,512): raise ValueError("incomplete native provenance")
        rows.append(dict(frame=f,original_sha256=sha(a),native_sha256=sha(b),native_wram_sha256=sha(w),native_oam_sha256=sha(o),native_cgram_sha256=sha(c),native_menu=w[0x9f],native_track=w[0xce],native_in_race=w[0x313],native_medal_slots=[o[4*i+2] for i in (112,113,114)],**score(a,b)))
    (out/"comparison.json").write_text(json.dumps(dict(rows=rows,registration="same zero-based completed index; semantic phase unqualified",scope="native pre-OSD presentation buffer, not effective scanline ownership",course_credit=0),indent=2))
if __name__=="__main__":
    if sys.argv[1]=="patch": patch(Path(sys.argv[2]))
    elif sys.argv[1]=="compare": compare(Path(sys.argv[2]),Path(sys.argv[3]))
    else: raise ValueError("unknown command")
