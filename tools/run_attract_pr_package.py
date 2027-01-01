#!/usr/bin/env python3
"""Run only the exact PR package's native demo recovery modes, retaining bounded JSON."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import traceback
import zipfile

from assemble_baldosa_windows_candidate import EXE, PREFIX, MANIFEST, LAUNCHER, README
from baldosa_windows_native_pause_route import USA_SHA256
from windows_zoo_cohort import (ZIP, PR_RUN, PR_SOURCE, PR_HEAD, PACKAGE_ID,
                                BINDING_ID, PACKAGE_OUTER, BINDING_OUTER)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(root, out):
    assert os.name == "nt" and __debug__
    out.mkdir(parents=True, exist_ok=False)
    result = {"scope": "native semantic callbacks and original guest recovery, no physical or formal credit",
              "source_sha": PR_SOURCE, "head_sha": PR_HEAD, "producer_run": PR_RUN,
              "package_id": PACKAGE_ID, "binding_id": BINDING_ID,
              "package_outer_sha256": PACKAGE_OUTER, "binding_outer_sha256": BINDING_OUTER,
              "passed": False, "routes": {}}
    def retain():
        (out / "zoo-cut-receipt.json").write_text(json.dumps(result, indent=2) + "\n",
                                                 encoding="utf-8")
    retain()
    try:
        archive = (root / "package" / ZIP).read_bytes()
        binding_raw = (root / "binding" / "candidate-binding.json").read_bytes()
        binding = json.loads(binding_raw)
        zip_hash = digest(archive)
        assert zip_hash == binding["zip_sha256"]
        assert (root / "package" / (ZIP + ".sha256")).read_text().split()[0] == zip_hash
        assert binding["source_revision"] == PR_SOURCE
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            assert z.testzip() is None and len(z.namelist()) == len(set(z.namelist()))
            manifest = json.loads(z.read(PREFIX + MANIFEST))
            assert manifest["format"] == "ur-recomp-baldosa-windows-x64-romless-candidate-v1"
            assert manifest["project_revision"] == PR_SOURCE
            assert manifest["rom_bundled"] is False and manifest["profile_data_bundled"] is False
            assert manifest["rom_sha256_required"] == USA_SHA256
            listed = {i["path"]: i["sha256"] for i in manifest["immutable_files"]}
            assert len(listed) == len(manifest["immutable_files"])
            assert set(listed) == {EXE, LAUNCHER, README}
            assert set(z.namelist()) == {PREFIX+n for n in (*listed, MANIFEST)}
            assert listed == binding["manifest_immutable_files"]
            for item in manifest["immutable_files"]:
                payload = z.read(PREFIX + item["path"])
                assert len(payload) == item["bytes"] and digest(payload) == item["sha256"]
            image = z.read(PREFIX + EXE)
        exe_hash = digest(image)
        assert exe_hash == listed[EXE] == binding["journey_and_packaged_executable_sha256"]
        assert image[:2] == b"MZ" and image[struct.unpack_from("<I", image, 0x3c)[0]:][:6] == b"PE\0\0\x64\x86"
        rom = Path(__file__).resolve().parents[1] / "reference/roms/retail/Uniracers_USA.sfc"
        assert digest(rom.read_bytes()) == USA_SHA256
        result.update(zip_sha256=zip_hash, exe_sha256=exe_hash, binding_sha256=digest(binding_raw))
        retain()
        with tempfile.TemporaryDirectory(prefix="ur-attract-pr-") as tmp:
            private = Path(tmp)
            exe = private / EXE
            exe.write_bytes(image)
            cases = [
                (52, 2200, r"root_demo_exit_ready=1 frame=2050 keyboard=0 stable=(\d+) host_confirm=0"),
                (53, 2200, r"root_demo_exit_ready=1 frame=2050 keyboard=1 stable=(\d+) host_confirm=0"),
                (35, 2200, r"rapid_start_root_ready=1 frame=1990"),
                (36, 2200, r"post_wake_start_root_ready=1 frame=1990"),
                (37, 2200, r"post_wake_keyboard_root_ready=1 frame=1990"),
                (20, 4000, r"play_rearmed=1 frame=3900 source_main=d7 stable=(\d+) guest_writes=0"),
            ]
            for mode, frames, marker in cases:
                stage = private / str(mode)
                stage.mkdir()
                home = stage / "user"
                home.mkdir()
                route = stage / "guest.route"
                route.write_text(f"wait {frames}\nquit\n", encoding="ascii")
                config = stage / "config.ini"
                config.write_text("[Sound]\nEnableAudio = 0\n", encoding="ascii")
                env = dict(os.environ, SNESRECOMP_USER_DATA_DIR=str(home),
                           UR_EXECUTION_MODE="modern", UR_BALDOSA_MODERN_ROOT="1",
                           UR_BALDOSA_MODERN_INPUT="1", UR_BALDOSA_MODERN_PROFILE_SELECT="1",
                           UR_BALDOSA_MODERN_ROOT_KEY_SMOKE=str(mode),
                           UR_BALDOSA_MODERN_TITLE_ATTRACT_PROBE="1",
                           SDL_VIDEODRIVER="windows", SDL_AUDIODRIVER="dummy")
                env.pop("UR_MODERN_TITLE_STOCK_ATTRACT_PREVIEW", None)
                p = subprocess.run([str(exe), "--no-launcher", "--config", str(config),
                                    "--script", str(route), str(rom)], cwd=stage, env=env,
                                   capture_output=True, text=True, errors="replace", timeout=180)
                log = p.stdout + "\n" + p.stderr
                matches = re.findall(r"^UR_MODERN_TITLE_STOCK_ATTRACT (" + marker + r"[^\r\n]*)$", log, re.M)
                recovered = re.findall(r"^UR_MODERN_TITLE_STOCK_ATTRACT source_main_recovered=1 frame=(\d+) menu=d7 race=([0-9a-f]+) stable=(\d+) guest_writes=0$", log, re.M)
                revealed = "UR_MODERN_TITLE_STOCK_ATTRACT source_revealed=1 frame=943" in log
                denied = re.findall(r"^UR_MODERN_TITLE_STOCK_ATTRACT play_deferred=1 frame=(\d+) source_menu=([0-9a-f]+) source_race=([0-9a-f]+) guest_writes=0$", log, re.M)
                result["routes"][str(mode)] = {"exit_code": p.returncode, "marker": bool(matches),
                    "source_revealed": revealed, "recovered": recovered, "deferred": denied,
                    "log_sha256": digest(log.encode("utf-8")), "passed": False}
                retain()
                assert p.returncode == 0 and len(matches) == 1 and revealed and len(recovered) == 1
                assert int(recovered[0][2]) >= 60 and int(recovered[0][1],16) != 1
                if mode in (52,53):
                    assert int(recovered[0][0]) <= 2050
                    assert any(int(f) == 1710 and int(r,16) == 1 for f,_,r in denied)
                if mode == 20:
                    assert any(int(f) == 1710 for f,_,_ in denied)
                    assert any(int(f) == 3770 for f,_,_ in denied)
                result["routes"][str(mode)]["passed"] = True
                retain()
            assert digest(exe.read_bytes()) == exe_hash
        result["passed"] = True
    except Exception as exc:
        result["failure_type"] = type(exc).__name__
        result["failure_line"] = traceback.extract_tb(exc.__traceback__)[-1].lineno
        raise RuntimeError("Attract diagnostic failed; inspect bounded receipt") from None
    finally:
        retain()


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
