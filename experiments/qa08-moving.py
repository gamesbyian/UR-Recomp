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
        if (g_frame >= 3681 && g_frame <= 3776) {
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

def compare_moving(root,out):
    p=root/"native/frames"
    q=root/"ref/state"
    if "new_renderer=0" not in (out/"native.log").read_text(errors="replace"):
        raise ValueError("native legacy renderer not established")
    def normalized(b):
        if len(b)!=256*224*4: raise ValueError("invalid raster length")
        return bytes(c>>3 for i,c in enumerate(b) if i%4!=3)
    def state(f):
        result=tuple((p/f"frame_{f:06d}_{k}.bin").read_bytes() for k in ("wram","oam","cgram"))
        if tuple(map(len,result))!=(131072,544,512): raise ValueError("incomplete native state")
        return result
    def diff(a,b):
        if len(a)!=len(b): raise ValueError("state length mismatch")
        return sum(x!=y for x,y in zip(a,b))
    def flags(w): return [w[0x9f],w[0xce],w[0x313]]
    def visual(a,b):
        wrong=large=gray=0
        max_delta=0
        tiles=[0]* (16*14)
        for i in range(256*224):
            k=i*3
            x,y=a[k:k+3],b[k:k+3]
            d=max(abs(u-v) for u,v in zip(x,y))
            if d: wrong+=1
            max_delta=max(max_delta,d)
            if d>1:
                large+=1
                gray+=len(set(x))==len(set(y))==1
                tiles[(i//256//16)*16+(i%256)//16]+=1
        return dict(wrong=wrong,large=large,gray_large=gray,max_rgb5_delta=max_delta,
                    large_by_tile=tiles)
    native={f:(state(f),normalized(bmp(p/f"frame_{f:06d}.bmp"))) for f in range(3679,3777)}
    rows=[]
    previous_original=None
    for f in range(3680,3776):
        stem=q/f"phase_{f+1:06d}"
        def load(s): return stem.with_name(stem.name+"."+s).read_bytes()
        info=json.loads(load("info.json"))
        if (info["frame"],info["fb_frame"],info["fb_width"],info["fb_height"])!=(f+1,f+1,256,224):
            raise ValueError("original label mismatch")
        orig=tuple(load(s+".bin") for s in ("wram","oam","cgram"))
        if tuple(map(len,orig))!=(131072,544,512): raise ValueError("incomplete original state")
        a=normalized((root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes())
        if a!=normalized(load("fb.bgrx")): raise ValueError("callback raster mismatch")
        comparisons=[]
        for offset in (-1,0,1):
            n,b=native[f+offset]
            comparisons.append(dict(offset=offset,flags=flags(n[0]),state_diff=[diff(x,y) for x,y in zip(orig,n)],
                rgb5_sha256=sha(b),visual=visual(a,b)))
        rows.append(dict(frame=f,flags=flags(orig[0]),original_rgb5_sha256=sha(a),
            original_previous=visual(a,previous_original) if previous_original is not None else None,
            comparisons=comparisons))
        previous_original=a
    (out/"moving-comparison.json").write_text(json.dumps(dict(rows=rows,
        scope="96 consecutive original completed fields; native same and adjacent fields diagnostic only; no state or raster data retained; native legacy pre-OSD; not shipping PE",
        course_credit=0),indent=2))

def compare_ab(root,out):
    from collections import Counter
    root=Path(root)
    rows=[]
    for f in (3680,3682,3700,3720,3750,3775):
        stem=root/"ref/state"/f"phase_{f+1:06d}"
        info=json.loads(stem.with_name(stem.name+".info.json").read_bytes())
        assert (info["frame"],info["fb_frame"],info["fb_width"],info["fb_height"])==(f+1,f+1,256,224)
        a=(root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes()
        assert len(a)==256*224*4
        assert bytes(v>>3 for i,v in enumerate(a) if i%4!=3)==bytes(v>>3 for i,v in enumerate(stem.with_name(stem.name+".fb.bgrx").read_bytes()) if i%4!=3)
        b=bmp(root/"native/frames"/f"frame_{f:06d}.bmp")
        c=bmp(root/"unpatched/frames"/f"frame_{f:06d}.bmp")
        state=[]
        for k,n in (("wram",131072),("oam",544),("cgram",512)):
            x=(root/"native/frames"/f"frame_{f:06d}_{k}.bin").read_bytes()
            y=(root/"unpatched/frames"/f"frame_{f:06d}_{k}.bin").read_bytes()
            assert len(x)==len(y)==n
            state.append(sum(i!=j for i,j in zip(x,y)))
        def summary(x,y):
            # Only bounded aggregate colour-pair counts, no pixel positions or raw assets.
            result=[]
            for lo,hi in ((0,32),(32,64),(64,96),(96,112),(112,224)):
                pair=Counter()
                line=[]
                for py in range(lo,hi):
                    count=0
                    for px in range(256):
                        k=(py*256+px)*4
                        u=tuple(v>>3 for v in x[k:k+3])
                        v=tuple(v>>3 for v in y[k:k+3])
                        if u!=v:
                            pair[u,v]+=1
                        if max(abs(i-j) for i,j in zip(u,v))>1: count+=1
                    line.append(count)
                result.append(dict(lines=[lo,hi],different=sum(pair.values()),large=sum(line),
                    min_large_per_line=min(line),max_large_per_line=max(line),
                    dominant_changed_pairs=[dict(first_bgr5=u,second_bgr5=v,count=n) for (u,v),n in pair.most_common(8)]))
            return result
        rows.append(dict(frame=f,patched_vs_unpatched_state_diff=state,
                         original_vs_patched=summary(a,b),original_vs_unpatched=summary(a,c),
                         patched_vs_unpatched=summary(b,c)))
    (out/"renderer-ab.json").write_text(json.dumps(dict(rows=rows,
        scope="Six exact fields; production legacy RGB565 transform versus pinned pristine legacy source, identical route and all other transforms; BGR5 aggregates, no raw assets; no shipping or acceptance claim"),indent=2))

if __name__=="__main__":
    cmd=sys.argv[1]
    if cmd=="patch": patch(Path(sys.argv[2]))
    elif cmd=="patch-ref": patch_ref(Path(sys.argv[2]))
    elif cmd=="compare-moving": compare_moving(Path(sys.argv[2]),Path(sys.argv[3]))
    elif cmd=="compare-ab": compare_ab(Path(sys.argv[2]),Path(sys.argv[3]))
    else: raise ValueError("unknown command")
