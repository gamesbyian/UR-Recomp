#!/usr/bin/env python3
"""Stage exact no-gap P1 words in the existing native diagnostic script.

The parser operates only on the pristine pinned host (canonical LF bytes).
The separate witness stage observes the existing completed-frame mapped word.
Ordinary scripts and player controller filtering are unchanged. Neither the
parser controls nor a diagnostic script certify a physical or release gate.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

HOST_BLOB = "7936a495cd25cf18bbf766f11468bb21c8b5af41"

def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("host anchor missing or ambiguous: " + old)
    return source.replace(old, new, 1)

def canonical_host(raw):
    # Windows Git checkout may use CRLF. Admit only the exact canonical blob.
    raw = raw.replace(b"\r\n", b"\n")
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if digest != HOST_BLOB:
        raise ValueError("expected pristine pinned host source")
    return raw

def patch(raw):
    s = canonical_host(raw).decode("utf-8")
    s = once(s, "  int hold_frames;  // frames to hold mask (0 = release)",
        "  int hold_frames;  // frames to hold mask (0 = release)\n"
        "  uint8 exact_word_hold; // explicit holdword, no implicit release frame")
    s = once(s, "  uint8 cond_ne;      // 0: ==, 1: !=",
        "  uint8 cond_ne;      // 0: ==, 1: !=\n"
        "  uint8 cond_order;   // 0: equality, 1: <=, 2: >=")
    s = once(s, "static int g_script_count;\n",
        "static int g_script_count;\n"
        "static bool g_script_exact_word_witness;\n")
    s = once(s, "  g_script_count = 0;\n",
        "  g_script_count = 0;\n  g_script_exact_word_witness = false;\n")
    s = once(s, "static void LoadScript(const char *path) {", r"""/* Explicit opt-in P1 word; exactly three hex digits, a positive bounded
 * decimal duration, no signs, prefixes or trailing tokens. No guest writes. */
static int ParseExactWordHold(const char *line, uint32 *mask, int *duration) {
  const char *p = line + strspn(line, " \t\r\n");
  if (strncmp(p, "holdword", 8) || !p[8] || !strchr(" \t", p[8])) return 0;
  p += 8; p += strspn(p, " \t");
  unsigned word = 0;
  for (int i = 0; i < 3; i++) {
    if (!*p) return 0;
    int n = HexNibble(*p++);
    if (n < 0) return 0;
    word = (word << 4) | (unsigned)n;
  }
  if (!*p || !strchr(" \t", *p)) return 0;
  p += strspn(p, " \t");
  if (*p < '0' || *p > '9') return 0;
  unsigned frames = 0;
  do {
    unsigned digit = (unsigned)(*p++ - '0');
    if (frames > (36000u - digit) / 10u) return 0;
    frames = frames * 10u + digit;
  } while (*p >= '0' && *p <= '9');
  if (!frames || p[strspn(p, " \t\r\n")]) return 0;
  *mask = word; *duration = (int)frames;
  return 1;
}

/* Read-only controller hold until a bounded unsigned LE WRAM observation.
 * Strict tokens prevent overflow, partial input and ambiguous comparisons. */
static int ParseConditionalWord(const char *line, uint32 *word, uint32 *addr,
                                uint16 *value, uint8 *order, int *timeout) {
  char cmd[64], w[64], a[64], op[64], v[64], n[64];
  int consumed = 0;
  if (sscanf(line, " %63s %63s %63s %63s %63s %63s %n",
             cmd, w, a, op, v, n, &consumed) != 6 ||
      strcmp(cmd, "holduntil16") || line[consumed] ||
      strlen(w) != 3 || strlen(a) != 5 || strlen(v) != 4 ||
      strspn(w, "0123456789abcdefABCDEF") != 3 ||
      strspn(a, "0123456789abcdefABCDEF") != 5 ||
      strspn(v, "0123456789abcdefABCDEF") != 4 ||
      !n[0] || strspn(n, "0123456789") != strlen(n) ||
      strlen(n) > 5) return 0;
  unsigned long address = strtoul(a, NULL, 16), frames = strtoul(n, NULL, 10);
  if (address > 0x1fffeu || frames == 0 || frames > 36000u) return 0;
  if (!strcmp(op, "<=")) *order = 1;
  else if (!strcmp(op, ">=")) *order = 2;
  else return 0;
  *word = (uint32)strtoul(w, NULL, 16);
  *addr = (uint32)address;
  *value = (uint16)strtoul(v, NULL, 16);
  *timeout = (int)frames;
  return 1;
}

static void LoadScript(const char *path) {""")
    s = once(s, "  int pending_wait = 0;\n  while (fgets(line, sizeof(line), f)) {",
        "  int pending_wait = 0;\n  unsigned exact_word_frames = 0;\n"
        "  while (memset(line, 0xff, sizeof(line)), fgets(line, sizeof(line), f)) {\n"
        "    size_t raw_len = strlen(line);\n"
        "    bool embedded_nul = memchr(line+raw_len+1, 0, sizeof(line)-raw_len-1) != NULL;\n"
        "    bool truncated = raw_len == sizeof(line)-1 && line[raw_len-1] != '\\n';")
    s = once(s, '    if (sscanf(line, "%63s %63s %d", cmd, arg1, &n) < 1) continue;\n'
                '    if (strcmp(cmd, "wait") == 0) {',
        r"""    if (sscanf(line, "%63s %63s", cmd, arg1) < 1) continue;
    if (strcmp(cmd, "holduntil16") == 0) {
      uint32 word = 0, address = 0; uint16 value = 0; uint8 order = 0; int timeout = 0;
      if (truncated || embedded_nul ||
          !ParseConditionalWord(line, &word, &address, &value, &order, &timeout) ||
          (unsigned)timeout > 36000u - exact_word_frames) {
        fprintf(stderr, "script: invalid or excessive holduntil16\n");
        g_script_failed = g_script_quit = 1;
        g_script_count = 0;
        break;
      }
      exact_word_frames += (unsigned)timeout;
      ScriptEntry *e = NewScriptEntry(&cap);
      e->mask = kScriptUntil | word;
      e->poke_addr = address;
      e->cond_width = 2;
      e->cond_value = value;
      e->cond_order = order;
      e->cond_timeout = timeout;
      e->wait_frames = pending_wait;
      g_script_controllers |= 1u;
      pending_wait = 0;
    } else if (strcmp(cmd, "holdword") == 0) {
      uint32 word = 0; int duration = 0;
      if (truncated || embedded_nul || !ParseExactWordHold(line, &word, &duration) ||
          (unsigned)duration > 36000u - exact_word_frames) {
        fprintf(stderr, "script: invalid or excessive holdword\n");
        g_script_failed = g_script_quit = 1;
        g_script_count = 0; // no prefix can execute after a malformed word
        break;
      }
      exact_word_frames += (unsigned)duration;
      const char *witness = getenv("UR_NOGAP_GUEST_WITNESS");
      g_script_exact_word_witness = witness && !strcmp(witness, "1");
      ScriptEntry *e = NewScriptEntry(&cap);
      e->mask = word;
      e->hold_frames = duration;
      e->wait_frames = pending_wait;
      e->exact_word_hold = 1;
      g_script_controllers |= 1u; // explicit zero still connects P1
      pending_wait = 0;
    } else if (strcmp(cmd, "wait") == 0) {""")
    s = once(s, "  return (v == e->cond_value) != (e->cond_ne != 0);",
        "  if (e->cond_order == 1) return v <= e->cond_value;\n"
        "  if (e->cond_order == 2) return v >= e->cond_value;\n"
        "  return (v == e->cond_value) != (e->cond_ne != 0);")
    s = once(s, "          g_script_quit = 1;\n        }\n        return 0;\n      }\n",
        "          g_script_quit = 1;\n"
        "          return 0;\n"
        "        }\n"
        "        return e->mask & 0xfffu; // ordinary until still emits neutral\n"
        "      }\n")
    s = once(s, "    // hold done — advance\n    g_script_index++;",
        "    // Hold done: only explicit exact-word entries omit the release.\n"
        "    const bool exact_word_hold = e->exact_word_hold != 0;\n"
        "    g_script_index++;")
    s = once(s, "      g_script_counter = e->wait_frames;\n    }\n    return 0;\n  }\n  return 0;\n  }\n}",
        "      g_script_counter = e->wait_frames;\n    }\n"
        "    if (exact_word_hold) continue;\n"
        "    return 0;\n  }\n  return 0;\n  }\n}")
    s = once(s, " *   press <buttons> [N]     hold a+b+... for N frames (default 1)",
        " *   holdword HHH N          explicit P1 word (000..fff), N=1..36000,\n"
        " *                           no implicit release, 36000 total word frames\n"
        " *   holduntil16 HHH AAAAA <=|>= VVVV N  read-only unsigned LE word condition,\n"
        " *                           hold P1 until true, fail at N, shared frame budget\n"
        " *   press <buttons> [N]     hold a+b+... for N frames (default 1)")
    s = once(s, " * the same per-frame meaning: every hold-type entry is followed by one idle\n"
                " * frame, and until/dump/quit consume no frames. */",
        " * the same legacy per-frame meaning: legacy hold-type entries are followed\n"
        " * by one idle frame; holdword is a native extension with no release.\n"
        " * until/dump/quit consume no frames. */")
    s = once(s, '  fprintf(stderr, "script f=%u dump %s %s\\n", frame, tag, rc ? "partial" : "ok");',
        '  fprintf(stderr, "script f=%u dump %s %s\\n", frame, tag, rc ? "partial" : "ok");\n'
        '  if (g_script_exact_word_witness) fflush(stderr);')
    return s

def add_witness(source):
    # Only after the existing execution seam has defined the actual mapped
    # controller word. Match the main completed-frame boundary, not runahead.
    if source.count("    uint32 resolved_guest_word = 0;") != 1 or source.count(
            ".resolved_controller_word = resolved_guest_word,") != 1:
        raise ValueError("missing existing completed-frame controller source")
    if source.count("static bool g_script_exact_word_witness;") != 1:
        raise ValueError("exact script parser not staged")
    anchor = "\n    frameCtr++;\n    g_present_frame = frameCtr;"
    return once(source, anchor, anchor +
        '\n    if (g_script_exact_word_witness && frameCtr <= 36000u)\n'
        '      fprintf(stderr, "UR_NOGAP_GUEST frame=%u word=%08x\\n",\n'
        '              frameCtr, (unsigned)resolved_guest_word);')

STUBS = r"""
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t uint32; typedef uint16_t uint16; typedef uint8_t uint8;
static uint8 g_ram[0x20000];
static unsigned snes_frame_counter;
static bool g_turbo;
static struct { bool native_widescreen; } game, *g_game=&game;
static int g_snes_width=256,g_snes_height=224,g_ws_extra;
static void *g_my_pixels;
static int HexNibble(char c) {
  if(c>='0' && c<='9') return c-'0';
  if(c>='a' && c<='f') return c-'a'+10;
  if(c>='A' && c<='F') return c-'A'+10;
  return -1;
}
static int snes_state_dump(const char *d,const char *t,void *p,int pitch,int e,int h,unsigned f) {
  (void)d;(void)t;(void)p;(void)pitch;(void)e;(void)h;(void)f; return 0;
}
enum { kSaveLoad_Load };
static void RtlSaveLoad(int x,int y){(void)x;(void)y;abort();}
static void GameReset(void){abort();}
static void ConsoleReset(void){abort();}
"""
DRIVER = r"""
int main(int argc,char **argv) {
  if(argc!=2) return 99;
  LoadScript(argv[1]);
  if(g_script_failed || g_script_quit) {
    if(TickScript()!=0 || g_ram[0x100]!=0) return 97;
    return 3;
  }
  printf("ports=%u\n",g_script_controllers);
  for(unsigned i=0;i<36020;i++) {
    /* Synthetic observations for extracted-function regression only. */
    g_ram[0x411]=(uint8)i; g_ram[0x412]=(uint8)(i>>8);
    unsigned descending=i<100?100-i:0;
    g_ram[0x415]=(uint8)descending; g_ram[0x416]=(uint8)(descending>>8);
    uint32 word=TickScript();
    if(g_script_quit) return g_script_failed?3:0;
    printf("%03x\n",word);
    snes_frame_counter++;
  }
  return 98;
}
"""
def selftest(raw, cc="cc"):
    original = canonical_host(raw).decode("utf-8")
    candidate = patch(raw)
    def slice_source(s):
        start=s.index("// --- Scripted input ---")
        end=s.index("void NORETURN Die", start)
        return s[start:end]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        bins={}
        for tag, source in (("stock",original),("candidate",candidate)):
            c=root/(tag+".c"); exe=root/tag
            c.write_text(STUBS+slice_source(source)+DRIVER, encoding="utf-8")
            subprocess.run([cc,"-std=c11","-O2",str(c),"-o",str(exe)],check=True)
            bins[tag]=exe
        def run(tag, script):
            p=root/"route.script";p.write_text(script,encoding="ascii")
            r=subprocess.run([str(bins[tag]),str(p)],capture_output=True,text=True,timeout=10)
            return r.returncode,r.stdout.splitlines()
        legacy=[
            "press b 2\npress a 1\nquit\n",
            "wait 2\npress right 1\nwait 1\npress b 2\ndump sample\nquit\n",
            "press p2:b 1\npress a+p2:right 2\nquit\n",
            "wait 3\nquit\n",
        ]
        for route in legacy:
            a,b=run("stock",route),run("candidate",route)
            assert a==b and a[0]==0,(route,a,b)
        assert run("stock",legacy[0])==(0,["ports=1","001","001","000","100","000"])
        cases=[
            ("holdword 001 2\nholdword 100 1\nholdword 000 2\nholdword fff 1\nquit\n",
             ["001","001","100","000","000","fff"]),
            ("holdword 000 1\nquit\n",["000"]),
            ("press b 1\nholdword 100 2\npress x 1\nquit\n",
             ["001","000","100","100","200","000"]),
            ("holdword 001 1\nwait 2\nholdword 100 1\nquit\n",
             ["001","000","000","100"]),
            ("holdword AbC 1 # allowed comment\nquit\n",["abc"]),
            ("holduntil16 080 00411 >= 0003 3\nholdword 040 1\nquit\n",
             ["080","080","080","040"]),
            ("holduntil16 040 00415 <= 0062 2\nholdword 080 1\nquit\n",
             ["040","040","080"]),
            ("holduntil16 080 00411 >= 0000 1\nholdword 040 1\nquit\n",
             ["040"]),
            ("holduntil16 000 00411 >= 0002 2\nquit\n",["000","000"]),
        ]
        for route, expected in cases:
            assert run("candidate",route)==(0,["ports=1"]+expected),route
        invalid=[
            "holdword\n","holdword 001\n","holdword 001 0\n",
            "holdword 001 -1\n","holdword 001 +1\n","holdword 001 1 extra\n",
            "holdword 1000 1\n","holdword 0x1 1\n","holdword 00g 1\n",
            "holdword 01 1\n","holdword 001 36001\n","holdword 001 999999999999999999999\n",
            "holdword 001 36000\nholdword 002 1\n",
            "holdword 001 1"+" "*256+"extra\n",
            "holdword 001 1\0extra\n",
        ]
        invalid += [
            "holduntil16", "holduntil16 080 00411 >= 0001 0",
            "holduntil16 080 1ffff >= 0001 1",
            "holduntil16 080 00411 == 0001 1",
            "holduntil16 +80 00411 >= 0001 1",
            "holduntil16 080 00411 >= 10000 1",
            "holduntil16 080 00411 >= 0001 -1",
            "holduntil16 080 00411 >= 0001 36001",
            "holduntil16 080 00411 >= 0001 1 extra",
            "holduntil16 080 00411 >= 0001 1\0extra",
            "holdword 080 36000\nholduntil16 040 00411 >= 0001 1",
        ]
        for line in invalid:
            # Terminate each malformed command before the sentinel. Otherwise a\n            # bare command becomes an unrelated ignored token, or a valid\n            # duration is accidentally corrupted by the appended sentinel.\n            script = line.rstrip("\n") + "\nquit\n"\n            actual = run("candidate",script)\n            assert actual == (3,[]),(line,actual)
        assert run("candidate","holduntil16 080 00411 >= 0003 2\nquit\n")==(
            3,["ports=1","080","080"])
        assert run("candidate","holdword 001 36000\nquit\n")==(
            0,["ports=1"]+["001"]*36000)
        # A malformed command after a valid hold must fail at load, not
        # partially execute the prefix.
        assert run("candidate","holdword 001 2\nholdword 000 0\nquit\n")==(3,[])
        assert run("candidate","poke 100 ff\nholdword 000 0\nquit\n")==(3,[])
    print("actual pinned host parser/ticker: stock legacy exact, no-gap and explicit idle, bounds, fail-closed negatives passed")
    print("Scope: extracted actual functions, not full host/guest execution or shipping acceptance")

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host",type=Path,required=True)
    ap.add_argument("--apply",action="store_true")
    ap.add_argument("--selftest",action="store_true")
    ap.add_argument("--witness", action="store_true", help="stage after the existing execution seam")
    args=ap.parse_args()
    if args.witness and (args.apply or args.selftest):
        ap.error("--witness must follow other host staging")
    if not (args.apply or args.selftest or args.witness):
        ap.error("select --selftest, --apply or --witness")
    raw=args.host.read_bytes()
    if args.selftest: selftest(raw)
    if args.apply: args.host.write_bytes(patch(raw).encode("utf-8"))
    if args.witness:
        args.host.write_bytes(add_witness(raw.decode("utf-8").replace("\r\n", "\n")).encode("utf-8"))

if __name__=="__main__":
    main()
