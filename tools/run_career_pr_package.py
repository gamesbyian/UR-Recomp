#!/usr/bin/env python3
"""Run career continuation on the exact repaired PR game and pinned codec verifier."""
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
from baldosa_native_first_racer_real_run_probe import run as run_tour
from windows_zoo_cohort import FIXTURE
from windows_zoo_cohort import (ZIP, PR_RUN, PR_SOURCE, PR_HEAD, PACKAGE_ID,
                                BINDING_ID, PACKAGE_OUTER, BINDING_OUTER)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(root, out):
    assert os.name == "nt" and __debug__
    out.mkdir(parents=True, exist_ok=False)
    result = {"scope": "exact native Career Resume/Restart and Zoo continuation; no physical or formal credit",
              "source_sha": PR_SOURCE, "head_sha": PR_HEAD, "producer_run": PR_RUN,
              "package_id": PACKAGE_ID, "binding_id": BINDING_ID,
              "package_outer_sha256": PACKAGE_OUTER, "binding_outer_sha256": BINDING_OUTER,
              "passed": False, "cases": {}, "probe_blob": "eb3252a24da62d6b3edbd1f7b09346824cebf7e0", "release_gate_credit": 0}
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
        assert zip_hash == "1e13d5b7b31f287873298a3b09fd7f47de3a7d0d7523dcaf093d01d7df071669"
        assert exe_hash == "f83221b0bc3fcd26bd8a038fe06255cc0303ad592f49863a7b7d1363229dfa64"
        fixture = root / "codec-source" / "cohort" / FIXTURE
        fixture_hash = digest(fixture.read_bytes())
        assert fixture_hash == "b00cc11ba049ddb0b5e96fa073ea2b28c2f6ff63fd249797cc8df448794802f2"
        result.update(codec_fixture_sha256=fixture_hash, codec_fixture_source="83b70ae20908de4bb05eb880ac41fcdbecdd7cf4",
                      codec_fixture_run=53145921373, codec_fixture_artifact=18406731752)
        retain()
        with tempfile.TemporaryDirectory(prefix="ur-career-pr-") as tmp:
            private = Path(tmp)
            exe = private / EXE
            exe.write_bytes(image)
            os.environ["UR_BALDOSA_EARNED_TOUR_TRACE"] = "1"
            for label, kwargs in (("resume_restart_cancel", {"tour_actions": True}),
                                  ("resume_zoo_earned_and_cold", {"second_event": True})):
                work = private / label
                case = {"passed": False}
                result["cases"][label] = case
                retain()
                try:
                    case["report"] = run_tour(exe, rom, fixture, work, video="windows",
                                              timeout=180, earned_tour=True, **kwargs)
                    case["passed"] = True
                finally:
                    case["log_sha256"] = {p.parent.name: digest(p.read_bytes()) for p in work.glob("*/log.txt")}
                    for filename in ("tour-snapshots.json", "zoo-snapshots.json"):
                        p = work / filename
                        if p.is_file():
                            case[filename + "_sha256"] = digest(p.read_bytes())
                    retain()
            assert len(result["cases"]) == 2
            assert digest(exe.read_bytes()) == exe_hash
        result["passed"] = True
    except Exception as exc:
        result["failure_type"] = type(exc).__name__
        result["failure_line"] = traceback.extract_tb(exc.__traceback__)[-1].lineno
        raise RuntimeError("Career diagnostic failed; inspect bounded receipt") from None
    finally:
        retain()


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
