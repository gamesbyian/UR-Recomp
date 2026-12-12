"""Independent native raster witness parser and payload verification."""
import re
import zlib
PAT=re.compile(r"^URRASTER (qa01-frame-(\d{6})) (\d+) (\d+) (\d+) (\d+) ([01]) ([0-9a-f]{8}) ([0-9a-f]{8})$")
def parse(log):
    rows={}
    for line in log.splitlines():
        if not line.startswith("URRASTER "): continue
        m=PAT.fullmatch(line)
        if not m: raise ValueError("malformed raster witness")
        tag,f,host,stamp,gen,lines,valid,a,b=m.groups()
        f,host,stamp,gen,lines,valid=map(int,(f,host,stamp,gen,lines,valid))
        if f in rows or host!=stamp or gen<=0 or lines!=224 or valid!=1 or a!=b:
            raise ValueError("stale, incomplete, mismatched or duplicate raster witness: "+line)
        rows[f]=(host,gen,int(a,16))
    return rows
def verify(rows,acks):
    if set(rows)!=set(acks): raise ValueError("missing or extra raster witnesses")
    prev=None
    for f in sorted(rows):
        host,gen,_=rows[f]
        if host!=acks[f] or (prev is not None and gen!=prev+1):
            raise ValueError("raster generation not bound to consecutive actual ACKs")
        prev=gen
def payload(row,raw):
    if len(raw)!=256*224*4 or zlib.crc32(raw)!=row[2]:
        raise ValueError("dump bytes disagree with physical raster witness")
def selftest():
    raw=bytes(256*224*4)
    crc=f"{zlib.crc32(raw):08x}"
    a=f"URRASTER qa01-frame-000000 1017 1017 1017 224 1 {crc} {crc}"
    b=f"URRASTER qa01-frame-000001 1018 1018 1018 224 1 {crc} {crc}"
    rows=parse(a+"\n"+b)
    verify(rows,{0:1017,1:1018}); payload(rows[0],raw)
    for bad in (a+"\n"+a,a.replace("1017 1017","1017 1016",1),
                a.replace("224 1","223 1"),a.replace("224 1","224 0"),a[:-1]+"z"):
        try: parse(bad)
        except ValueError: pass
        else: raise AssertionError("bad witness accepted")
    for bad in (parse(a),parse(a+"\n"+b.replace("1018 224","1017 224"))):
        try: verify(bad,{0:1017,1:1018})
        except ValueError: pass
        else: raise AssertionError("missing or replayed generation accepted")
    for bad in (raw[:-1],b'\x01'+raw[1:]):
        try: payload(rows[0],bad)
        except ValueError: pass
        else: raise AssertionError("altered raster payload accepted")
    print("Physical raster provenance positive, stale, replay, missing, partial and mutation controls passed")
if __name__=="__main__": selftest()
