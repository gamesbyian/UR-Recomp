#!/usr/bin/env python3
"""Disposable original/native P1 bus-read observer; no extra register reads."""
import argparse
from pathlib import Path

ORIGINAL = """\t\t\t#endif
\t\t\t\treturn (Memory.FillRAM[Address]);

\t\t\tdefault:
\t\t\t\tif (Settings.SPC7110"""
NATIVE = "      return joypad_auto_read_reg_addr(snes, adr);"
FRONTEND = "        p_retro_run();"
STAMP = "URPADREAD"

def replace_once(source, marker, replacement):
    if source.count(marker) != 1 or STAMP in source or "URPADHOST" in source:
        raise ValueError("controller observer marker absent/ambiguous/already installed")
    return source.replace(marker, replacement, 1)

def original(source):
    return replace_once(source, ORIGINAL, r"""			#endif
				if (Address == 0x4218 || Address == 0x4219)
				{
					static const bool enabled = getenv("UR_QA_PAD_READ_TRACE") != nullptr;
					static unsigned count = 0;
					if (enabled && count++ < 100000)
						fprintf(stderr, "URPADREAD f=%u v=%u h=%u addr=%04X value=%02X phase=%02X menu=%02X\n",
							(unsigned)ICPU.Frame, (unsigned)CPU.V_Counter, (unsigned)CPU.Cycles,
							(unsigned)Address, (unsigned)Memory.FillRAM[Address],
							(unsigned)Memory.RAM[0x0300], (unsigned)Memory.RAM[0x009F]);
					else if (enabled && count == 100001)
						fprintf(stderr, "URPADOVERFLOW\n");
				}
				return (Memory.FillRAM[Address]);

			default:
				if (Settings.SPC7110""")

def native(source):
    return replace_once(source, NATIVE, r"""    {
      uint8_t value = joypad_auto_read_reg_addr(snes, adr);
      if (adr == 0x4218 || adr == 0x4219) {
        static int enabled = -1;
        static unsigned count = 0;
        if (enabled < 0) enabled = getenv("UR_QA_PAD_READ_TRACE") != NULL;
        if (enabled && count++ < 100000)
          fprintf(stderr, "URPADREAD f=%u v=%u h=%u addr=%04X value=%02X phase=%02X menu=%02X\n",
                  (unsigned)snes_frame_counter, (unsigned)snes->vPos, (unsigned)snes->hPos,
                  (unsigned)adr, (unsigned)value, (unsigned)snes->ram[0x0300],
                  (unsigned)snes->ram[0x009F]);
        else if (enabled && count == 100001)
          fprintf(stderr, "URPADOVERFLOW\n");
      }
      return value;
    }""")

def frontend(source):
    return replace_once(source, FRONTEND, r"""        if (getenv("UR_QA_PAD_READ_TRACE"))
            fprintf(stderr, "URPADHOST f=%u mask=%03x\n", g_frame, (unsigned)g_scripted_mask);
        p_retro_run();""")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--original", type=Path, required=True)
    p.add_argument("--native", type=Path, required=True)
    p.add_argument("--frontend", type=Path, required=True)
    args = p.parse_args()
    # Validate all three markers before altering any disposable source.
    changes = [(args.original, original(args.original.read_text())),
               (args.native, native(args.native.read_text())),
               (args.frontend, frontend(args.frontend.read_text()))]
    for path, content in changes:
        path.write_text(content)

if __name__ == "__main__":
    main()
