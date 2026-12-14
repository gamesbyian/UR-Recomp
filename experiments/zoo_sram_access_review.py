"""Independent raw witness validator: baseline, same-binary noninterference, real byte chronology."""
import hashlib,json,sys
from pathlib import Path
BASE="c8a9787a3db9cf8608e86c3b77f175c4a58b1332172fb62f1c4ce2e01a023115"
TAGS=("record-menu-10","record-menu-30","record-menu-60","race-entered")
CASES=("earned","disk","earned-swap","disk-swap")
def manifest(root):
    files=sorted(root.glob("*/*.bin"))
    assert len(files)==72
    h=hashlib.sha256()
    for p in files:
        h.update(p.relative_to(root).as_posix().encode()+b"\0"+hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()
def trace(path,side,initial,final):
    rows=[]; value=initial
    for l in path.read_text().splitlines():
        f=l.split()
        assert len(f)==(12 if side=="ref" else 9), l
        n,op,adr,width,data,frame,pc=f[:7]
        assert int(n)==len(rows)+1 and op in ("R","W") and int(width) in (1,2)
        addr=int(adr,16); data=int(data,16)
        assert (((addr&0xff0000)>>1)|(addr&0x7fff))&0x1fff==0x10b1
        assert 0<=data<=255
        if op=="R": assert data==value, (l,value)
        else: value=data
        rows.append({"n":int(n),"op":op,"address":adr,"width":int(width),"value":data,"frame":int(frame),"pc_context":pc,"context":f[7:]})
    assert rows and any(x["op"]=="R" for x in rows) and any(x["op"]=="W" for x in rows)
    assert value==final, (path,value,final)
    return rows
def main(root):
    control=root/"control"; instrumented=root/"trace"
    report={"baseline_manifest":BASE,"control_manifest":manifest(control),"trace_manifest":manifest(instrumented),"cases":{}}
    a=json.loads((control/"report.json").read_text()); b=json.loads((instrumented/"report.json").read_text())
    assert a==b, "same-binary trace/control anchor mismatch"
    assert report["control_manifest"]==report["trace_manifest"]==BASE, "retained baseline bytes changed"
    for name in CASES:
        for side in ("ref","native"):
            key=name+"-"+side
            p=instrumented/key
            expected=1015 if side=="native" and name in ("disk","earned-swap") else 1014
            assert [b["cases"][key]["samples"][tag]["frame"] for tag in TAGS]==[754,774,804,expected]
            initial=(p/"seed.sram.bin").read_bytes()[0x10b1]
            final=(p/"race-entered.sram.bin").read_bytes()[0x10b1]
            rows=trace(p/"sram-access.txt",side,initial,final)
            assert not (control/key/"sram-access.txt").exists()
            report["cases"][key]={"initial":initial,"final":final,"entry":expected,"rows":rows}
    # Negative control: truncation, incorrect value, or nonconsecutive sequence cannot pass the parser.
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"bad.txt"
        for raw in ("","2 R 7010B1 1 01 1 808000 1 2\n","1 R 7010B1 1 03 1 808000 1 2\n"):
            p.write_text(raw)
            try: trace(p,"native",1,2)
            except AssertionError: pass
            else: raise AssertionError("bad trace accepted")
    (root/"access-adjudication.json").write_text(json.dumps(report,indent=2))
    print("72 source-baseline files and same-binary controls exact; 8 complete physical byte chronologies and 3 negatives passed.")
if __name__=="__main__": main(Path(sys.argv[1]))
