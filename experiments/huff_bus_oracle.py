"""Execute the five actual emitted operand expressions against a counted C bus."""
import re
import sys
import subprocess
import tempfile
from pathlib import Path
def extract(text):
    rows={}
    fn=label=""
    for line in text.splitlines():
        m=re.match(r"RecompReturn (\w+)\(CpuState \*cpu\)",line)
        if m: fn,label=m[1],""
        m=re.match(r"  L_(\w+):",line)
        if m: label=m[1]
        if fn.startswith("Decomp_BuildHuffTable") and label=="BB10_M0X0":
            if "_ur_huff_ptr" in line or re.match(r"\s*uint16 _v\d+ = cpu_read16_paced",line):
                rows.setdefault(fn,[]).append(line)
    assert len(rows)==5
    return rows
a,b=[extract(Path(p).read_text()) for p in sys.argv[1:]]
assert a.keys()==b.keys()
c=[r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef struct {uint16 D,Y;} CpuState;
static uint16 ptrbase;
static uint32 ptr;
static unsigned reads, addresses[16];
static uint8 cpu_read8_paced(CpuState *cpu,uint8 bank,uint16 addr){
    if(reads>=16) abort();
    addresses[reads++]=((uint32)bank<<16)|addr;
    if(bank==0) for(unsigned i=0;i<3;i++)
        if(addr==(uint16)(ptrbase+i)) return (ptr>>(8*i))&255;
    return (uint8)(bank^addr^(addr>>8));
}
static uint16 cpu_read16_paced(CpuState *cpu,uint8 bank,uint16 addr){
    uint16 lo=cpu_read8_paced(cpu,bank,addr);
    return lo|((uint16)cpu_read8_paced(cpu,bank,(uint16)(addr+1))<<8);
}
"""]
for i,key in enumerate(a):
    for prefix,rows in (("old",a),("fixed",b)):
        body=rows[key]
        assert len(body)==(1 if prefix=="old" else 4),(key,body)
        v=re.search(r"uint16 (_v\d+) =",body[-1])[1]
        c.append(f"static uint16 {prefix}{i}(CpuState *cpu) {{\n"+"\n".join(body)+f"\nreturn {v};\n}}")
c.append(r"""
typedef uint16 (*fn)(CpuState*);
static void check(fn old,fn fixed){
    const uint16 ds[]={0,1,0xff77,0xff78,0xffff};
    const uint16 ys[]={0,1,0xff,0xffff};
    const uint32 ps[]={0x128000,0x12ffff,0xffffff,0xff0000};
    for(unsigned i=0;i<5;i++) for(unsigned j=0;j<4;j++) for(unsigned k=0;k<4;k++){
        CpuState cpu={ds[i],ys[j]};
        ptrbase=(uint16)(cpu.D+0x88); ptr=ps[k];
        uint32 addr=(ptr+cpu.Y)&0xffffff;
        reads=0; uint16 x=old(&cpu);
        if(reads!=8) abort();
        reads=0; uint16 y=fixed(&cpu);
        if(reads!=5 || x!=y) abort();
        for(unsigned n=0;n<3;n++) if(addresses[n]!=(uint16)(ptrbase+n)) abort();
        if(addresses[3]!=addr || addresses[4]!=((addr&0xff0000)|((addr+1)&0xffff))) abort();
    }
}
int main(void){
""")
c.extend(f"check(old{i},fixed{i});" for i in range(5))
c.append('puts("400 compiled BB10 operand cases: 8 baseline reads, 5 fixed, identical data and exact address order"); return 0;}')
with tempfile.TemporaryDirectory() as tmp:
    src=Path(tmp)/"oracle.c"
    binary=Path(tmp)/"oracle"
    source="\n".join(c)
    src.write_text(source)
    subprocess.run(["cc","-std=c11","-O2",str(src),"-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
    token=" += (uint32)cpu->Y;"
    assert token in source
    src.write_text(source.replace(token,token+"\n(void)cpu_read8_paced(cpu,0,ptrbase);",1))
    subprocess.run(["cc","-std=c11","-O2",str(src),"-o",str(binary)],check=True)
    result=subprocess.run(["bash","-c",'ulimit -c 0; exec "$1"',"oracle",str(binary)],capture_output=True)
    assert result.returncode!=0
    print("Extra-read mutation rejected")
