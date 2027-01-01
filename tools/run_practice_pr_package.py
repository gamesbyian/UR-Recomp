#!/usr/bin/env python3
"""Run the omitted Practice pause/Restart/Options probes on the exact PR package."""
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
from baldosa_native_practice_courses_probe import (run_native, verify_restart, verify_pause_options,
    RESTART_ENV, pause_options_env)
from windows_zoo_cohort import (ZIP, PR_RUN, PR_SOURCE, PR_HEAD, PACKAGE_ID,
                                BINDING_ID, PACKAGE_OUTER, BINDING_OUTER)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(root, out):
    assert os.name == "nt" and __debug__
    out.mkdir(parents=True, exist_ok=False)
    result = {"scope": "exact native Practice pause, Restart and Options transaction; no physical or formal credit",
              "source_sha": PR_SOURCE, "head_sha": PR_HEAD, "producer_run": PR_RUN,
              "package_id": PACKAGE_ID, "binding_id": BINDING_ID,
              "package_outer_sha256": PACKAGE_OUTER, "binding_outer_sha256": BINDING_OUTER,
              "passed": False, "cases": {}, "probe_blob": "04ab5343b06fb93cd50cb369bb59f71d4edf92a8", "release_gate_credit": 0}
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
        assert zip_hash == "cfe5f3ab04fd4b4a6d322d1090fda71aaad4b57cf2425f35ed47ed51556d362f"
        assert exe_hash == "0dafc77e59ac28f5f32798e985c64c7050425b8330ff067e22b880c8bdd0cc75"
        with tempfile.TemporaryDirectory(prefix="ur-practice-pr-") as tmp:
            private = Path(tmp)
            exe = private / EXE
            exe.write_bytes(image)
            for label, mode, extra in (
                    ("restart_in_practice", 0, RESTART_ENV),
                    ("pause_options_sdl_keys", 1, pause_options_env(1)),
                    ("pause_options_p1_pad_semantic", 2, pause_options_env(2))):
                user = private / (label + "-user")
                (user / "saves").mkdir(parents=True)
                work = private / label
                case = {"mode": mode, "passed": False}
                result["cases"][label] = case
                retain()
                log = run_native(exe, rom, user, work, 0, "windows", 240, extra)
                case["log_sha256"] = digest(log.encode("utf-8"))
                case["published_files"] = sum(
                    1 for p in user.rglob("*") if p.is_file() and
                    p.suffix.lower() in {".urrun", ".urghost", ".urmatch"})
                retain()
                assert log.count("practice_entered=1 course=0 original_course=1 race=1 source_identity=verified") == 1
                assert log.count("practice_sram_sandbox=1 bytes=8192") == 1
                assert case["published_files"] == 0
                assert "practice_rejected=" not in log
                if mode == 0:
                    verify_restart(log)
                    case["rewound_sram_equal"] = True
                else:
                    verify_pause_options(log, mode)
                    if mode == 1:
                        assert log.count("UR_BALDOSA_MODAL_PAD_RELEASE direction_cleared=1 face_preserved=1 neutral=1 ready=1") == 1
                        case["virtual_sdl_release_verified"] = True
                    config = (work / "config.ini").read_text(encoding="utf-8")
                    assert re.search(r"(?m)^Volume\s*=\s*90\s*$", config)
                    case["durable_volume"] = 90
                    case["still_paused_and_resumed"] = True
                    if mode == 2:
                        case["keyboard_transaction_ownership_verified"] = True
                case["scratch_restored"] = True
                case["passed"] = True
                retain()
            assert len(result["cases"]) == 3
            assert digest(exe.read_bytes()) == exe_hash
        result["passed"] = True
    except Exception as exc:
        result["failure_type"] = type(exc).__name__
        result["failure_line"] = traceback.extract_tb(exc.__traceback__)[-1].lineno
        raise RuntimeError("Practice diagnostic failed; inspect bounded receipt") from None
    finally:
        retain()


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
