"""Bounded source-only X-edge discriminator. Raw game data stays on runner."""
import hashlib
import json
import os
import sys
from pathlib import Path
from compare_wide07_original_native_rgb5 import source_course_tile
from probe_live_course_world_cells import decoded_course_identity, read_world_shape
from wide07_original_margin_bg1 import raw_word, source_scanline_scroll_stable

root, rom, out = map(Path, sys.argv[1:])
rom_bytes = rom.read_bytes()
def digest(raw):
    return hashlib.sha256(raw).hexdigest()
def inspect(d, tag, index):
    stem=d/'frames'/tag
    def read(suffix):
        return stem.with_name(stem.name+'.'+suffix).read_bytes()
    w, v, c, r, p, i, raster = [read(s) for s in
        ('wram.bin','vram.bin','cgram.bin','regs.json','ppuw.tsv','info.json','fb.bmp')]
    regs=json.loads(r)
    info=json.loads(i)
    row={'tag':tag,'frame':info['frame'],'sha256':{k:digest(raw) for k,raw in zip(
        ('wram','vram','cgram','regs','ppuw','info','raster'),(w,v,c,r,p,i,raster))}}
    if len(w)!=131072 or len(v)!=65536 or len(c)!=512:
        raise ValueError('unexpected memory size')
    if w[0xce]!=index-1 or w[0x313]!=1:
        return dict(row,status='wrong_or_inactive_course',track=w[0xce],active=w[0x313])
    ident=decoded_course_identity(w,rom_bytes,index)
    cw,ch=read_world_shape(w)
    live=(raw_word(w,0x4f1),raw_word(w,0x4f3))
    width,height=cw*4,ch*4
    bg=regs['ppu']['bg'][0]
    camx,camy=raw_word(w,0x419),raw_word(w,0x41d)
    sx,sy=int(bg['hofs']),int(bg['vofs'])
    row.update(identity=ident,grid_cells=[width,height],camera=[camx,camy],
               decoded_coarse_shape=[cw,ch],live_coarse_words=list(live),
               live_matches_decoded=live==(cw,ch),
               scroll=[sx,sy],bg1=bg,hdma_stable=source_scanline_scroll_stable(p,info['frame']))
    # The verified full payload defines a separate, bounded header-indexed
    # oracle. Do not assume the live fields are equivalent on Bounder.
    # Report the disagreement even if the header-indexed centre registers.
    def decoded_tile(x,y):
        if not (0<=x<width and 0<=y<height):
            return None
        record=raw_word(w,0x1000f+2*((y//4)*cw+x//4))
        if record>=ident['fine_record_count']:
            return None
        return raw_word(w,0x1800f+32*record+2*((y%4)*4+x%4))
    tile=decoded_tile
    row['oracle']='full_payload_header_indexed'
    if live==(cw,ch):
        # Cross-check independently implemented lookup for the same shape
        # at all cells used in calibration and the eventual edge test.
        def tile(x,y):
            a=decoded_tile(x,y)
            b=source_course_tile(w,x,y)
            if a!=b:
                raise ValueError('header and established live lookup disagree')
            return a
    if regs['ppu']['bgmode']!=1 or bg['tile16']!=1 or bg['scsize']!=0 or not row['hdma_stable']:
        return dict(row,status='unsupported_or_visible_scroll_change')
    base=int(bg['scbase'],16)
    # Use the same phase convention as the established original margin oracle.
    # Calibrate only from in-grid centre cells, never from disputed edge cells.
    # Require at least 32 distinct control cells, 8 nonzero, all exact, unique origin.
    anchors=[]
    best_control=None
    for ax in sorted({camx,camx-65536} if camx>=32768 else {camx}):
      for ay in sorted({camy,camy-65536} if camy>=32768 else {camy}):
       fx=(sx-ax)%16
       fy=(sy+1-ay)%16
       for dx in range(fx-32,fx+33,16):
        for dy in range(fy-16,fy+17,16):
         ox,oy=ax+dx,ay+dy
         cells={}
         for y in range(224):
          for x in range(256):
           cx,cy=(ox+x)//16,(oy+y)//16
           px,py=((sx+x)&511)//16,((sy+y+1)&511)//16
           cells[(cx,cy)]=raw_word(v,2*((base+px+py*32)&0x7fff))
         inside=[(tile(x,y),live) for (x,y),live in cells.items()
                 if 0<=x<width and 0<=y<height]
         valid=sum(a is not None for a,b in inside)
         nonzero=sum(a not in (None,0) for a,b in inside)
         matches=sum(a==b for a,b in inside)
         score=(matches,nonzero,valid)
         if best_control is None or score>tuple(best_control['score']):
          best_control={'origin':[ox,oy],'score':list(score),'total':len(inside)}
         if len(inside)>=32 and nonzero>=8 and valid==len(inside) and matches==len(inside):
          anchors.append((ox,oy,cells,inside))
    row['best_inbounds_control']=best_control
    row['calibration_count']=len(anchors)
    row['candidate_origins']=[[x,y,len(inside)] for x,y,_,inside in anchors]
    if len(anchors)!=1:
        return dict(row,status='ambiguous_or_unmatched_inbounds_origin')
    ox,oy,cells,inside=anchors[0]
    edge=[(tile(x%width,y),live) for (x,y),live in cells.items()
          if (x<0 or x>=width) and 0<=y<height]
    if any(a is None for a,b in edge):
        return dict(row,status='edge_contains_invalid_header_record')
    row.update(origin=[ox,oy],inbounds_controls=len(inside),
               inbounds_nonzero=sum(a!=0 for a,b in inside),
               visible_xedge_cells=len(edge),wrapped_matches=sum(a==b for a,b in edge),
               blank_matches=sum(b==0 for a,b in edge),
               discriminating_wrapped_matches=sum(a==b and a!=0 for a,b in edge),
               discriminating_blank_matches=sum(a!=0 and b==0 for a,b in edge),
               other_edge_cells=sum(a!=b and b!=0 for a,b in edge),
               margin_x_interval=[ox-43,ox+298],
               status='visible_xedge_observed' if edge else 'no_visible_xedge')
    return row

results={}
for name,index in [('last-one',16),('plinkey',19)]:
    rows=[]
    for tag in ('entry','settled','left60','left120','right120','right240'):
        try:
            rows.append(inspect(root/name,tag,index))
        except (ValueError,KeyError,OSError,TypeError) as e:
            rows.append({'tag':tag,'status':'capture_or_validation_error','detail':str(e)})
    results[name]=rows
report={'source_sha':os.environ['UR_EXPERIMENT_SOURCE_SHA'],'rom_sha256':digest(rom_bytes),
        'scope':'actual original USA stock-menu input; independent header-indexed registration with live geometry diagnostics; no native raster comparison',
        'results':results,'usa_course_credit':0,'windows_credit':0,
        'clip_note':'production rejects out-of-range cells; blank is a comparison hypothesis, not proof of final native compositing'}
(out/'edge-observation.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({name:[(row['tag'],row['status'],row.get('visible_xedge_cells')) for row in rows] for name,rows in results.items()}))
