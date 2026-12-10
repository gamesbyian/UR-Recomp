"""Exact accessor regression; pre-fix negative control."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch as mock_patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baldosa_joy_word_timing_patch as repair

OLD = r'''uint16_t cpu_read16_paced(CpuState *cpu, uint8_t bank, uint16_t addr) {
    uint32_t _sp = cpu_region_speed(((uint32_t)bank << 16) | addr) +
        cpu_region_speed(((uint32_t)bank << 16) | (uint16_t)(addr + 1));
    cpu->master_cycles += _sp;
    {
        static int _pl = -1;
        if (_pl < 0) _pl = getenv("SNESRECOMP_PACELOG") ? 1 : 0;
        if (_pl) {
            extern int snes_frame_counter;
            fprintf(stderr, "[pace] f=%d r16 b=$%02X a=$%04X sp=%u\n",
                    snes_frame_counter, bank, addr, _sp);
        }
    }
    return cpu_read16(cpu, bank, addr);
}
'''
END = "\nvoid cpu_write8_paced("

TEST = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef struct { uint64_t master_cycles; uint8 open_bus; } CpuState;
static CpuState state;
int snes_frame_counter;
static struct { void *cart; } snes;
static typeof(snes) *g_snes = &snes;
static unsigned cart_calls,touches,logs,reads,words;
static uint64_t ticks[2];
static uint8 buses[2];
static int is_hw_reg(uint8 bank,uint16 addr) { return (bank&0x7f)<0x40 && addr>=0x2000 && addr<0x6000; }
static uint32_t cpu_region_speed(uint32_t adr) { return ((adr>>16)&0x7f)<0x40 ? 6 : 8; }
static void cart_note_cpu_bus(void *cart,uint8 b,uint16 a) { (void)cart;(void)b;(void)a;cart_calls++; }
static void cpu_pace_cycles_word(uint16 a) { (void)a;touches++; }
static void cpu_hw_log(uint16 a,int r,int v) { (void)a;(void)r;(void)v;logs++; }
static uint8 ReadRegOpenBus(uint16 a,uint8 bus) { assert(reads<2);ticks[reads]=state.master_cycles;buses[reads++]=bus;return (uint8)a; }
static uint16 cpu_latch_read16(CpuState *cpu,uint16 v) { cpu->open_bus=v>>8;return v; }
static uint16 cpu_read16(CpuState *cpu,uint8 bank,uint16 a) { (void)cpu;(void)bank;(void)a;words++;return 0xcafe; }
'''
MAIN=r'''
int main(void) {
  unsigned pos=0,neg=0;
  g_snes->cart=&snes;
  for(unsigned b=0;b<256;b++) for(unsigned a=0x2140;a<=0x4220;a++) {
    state.master_cycles=100; state.open_bus=0xd7;
    cart_calls=touches=logs=reads=words=0;
    unsigned v=cpu_read16_paced(&state,b,a);
    unsigned speed=cpu_region_speed((b<<16)|a);
    assert(state.master_cycles==100+2*speed);
    if ((b&0x7f)<0x40 && a>=0x4218 && a<=0x421e) {
      assert(reads==2 && words==0 && touches==1 && logs==1 && cart_calls==1);
      assert(ticks[0]==100+speed && ticks[1]==100+2*speed);
      assert(buses[0]==0xd7 && buses[1]==(uint8)a);
      assert(v==((unsigned)(uint8)(a+1)<<8 | (unsigned)(uint8)a) && state.open_bus==(uint8)(a+1));
      pos++;
    } else { assert(words==1 && reads==0 && touches==0 && logs==0 && cart_calls==0 && v==0xcafe);neg++; }
  }
  printf("auto-joy byte order positive=%u unchanged route negative=%u\n",pos,neg);
}
'''
class JoyWordTiming(unittest.TestCase):
    def test_fail_closed_and_crlf(self):
        raw = (OLD + END).encode()
        fixed, accessor = repair.patch(raw.decode())
        self.assertTrue(fixed.endswith(END))
        self.assertIn("cpu->master_cycles += hi_speed;", accessor)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "cpu_state.c"
            p.write_bytes(raw.replace(b"\n", b"\r\n"))
            with self.assertRaises(ValueError):
                repair.apply(p)
            self.assertEqual(p.read_bytes(), raw.replace(b"\n", b"\r\n"))
            with mock_patch.object(repair, "PIN", repair.git_blob(raw)):
                repair.apply(p)
                self.assertEqual(p.read_bytes(), fixed.encode())
                with self.assertRaises(ValueError):
                    repair.apply(p)
            self.assertEqual(p.read_bytes(), fixed.encode())

    @unittest.skipIf(sys.platform == "win32", "compiled regression runs on Linux; Windows qualifies actual native build")
    def test_compiled_timing_and_old_negative(self):
        cc = shutil.which("cc")
        self.assertIsNotNone(cc, "Linux C compiler required")
        with tempfile.TemporaryDirectory() as d:
            for fixed in (False, True):
                body = repair.patch(OLD+END)[1] if fixed else OLD
                source = Path(d) / "test.c"
                binary = Path(d) / "test"
                source.write_text(TEST+body+MAIN)
                subprocess.run([cc,"-std=gnu11","-Wall","-Wextra","-Werror","-Wno-unused-function","-fsanitize=undefined",str(source),"-o",str(binary)],check=True)
                run = subprocess.run([str(binary)],capture_output=True,text=True,cwd=d)
                if fixed:
                    self.assertEqual(run.returncode,0,run.stderr)
                    self.assertIn("positive=896 unchanged route negative=2153856",run.stdout)
                else:
                    self.assertNotEqual(run.returncode,0)
                    self.assertIn("reads==2",run.stderr)

if __name__ == "__main__":
    unittest.main()
