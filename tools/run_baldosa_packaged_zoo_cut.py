#!/usr/bin/env python3
"""Exact packaged Win32 Zoo Circuit durability probe; public output is hashes and bounded receipts only."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import itertools
import argparse
import ctypes
from ctypes import wintypes
import io
import tempfile
import traceback
import zipfile
import time

from assemble_baldosa_windows_candidate import EXE, PREFIX, MANIFEST, LAUNCHER, README
import probe_original_event_complete as p
import extract_historical_smv_scene_window as movie
from baldosa_windows_native_pause_route import verify_named_profile_boot_bytes

def actual_image(child):
    # Query the original Popen handle, not a mutable PID lookup.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    query = kernel.QueryFullProcessImageNameW
    query.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                      ctypes.POINTER(wintypes.DWORD))
    query.restype = wintypes.BOOL
    buf = ctypes.create_unicode_buffer(32768)
    size = wintypes.DWORD(len(buf))
    if not query(int(child._handle), 0, buf, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(buf.value).resolve(strict=True)


def execute(exe, rom, root, out, fixture):
    # Distinct product journey: an actual completed isolated Practice race,
    # followed by the stock result continuation and same-course retry.
    profile = "native-ci-rider"
    sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    receipt = {"scope": "named native Practice Dragster result, stock continuation observation, and fresh root same-course repeat; no tour or Records publication", "passed": False, "attempts": {}}
    def retain():
        (out / "practice-repeat.json").write_text(json.dumps(receipt, indent=2) + "\n")
    retain()
    archive = movie.ARCHIVE
    assert sha(rom) == p.entry.USA_ROM_SHA256
    raw = archive.read_bytes()
    assert hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == "100be190913ca5aa5fe7eca49cdc329fd8448a3e"
    data, _ = movie.read_movie(archive)
    meta = json.loads(movie.METADATA.read_text())
    entry, duration, tail = 794, 2080, 0
    window = movie.window(data, meta, entry, duration + tail)
    offset = meta["controller_data_offset"] + entry * 2
    raw_window = data[offset:offset + (duration + tail) * 2]
    words = [movie.translate_mask(v[0]) for v in struct.iter_unpack("<H", raw_window)]
    assert len(words) == duration + tail and hashlib.sha256(raw_window).hexdigest() == window["raw_controller_window_sha256"]
    receipt.update(reference_run=52072117536, source_movie_entry=entry,
                   source_movie_result=entry + duration, source_window_sha256=hashlib.sha256(raw_window).hexdigest(),
                   input_frames=len(words))
    retain()
    encoded = "".join(f"holdword {word:03x} {len(list(group))}\n" for word, group in itertools.groupby(words))
    seed = root / "seed.srm"
    subprocess.run([sys.executable, str(p.ROOT / "tools/extract_smv_input.py"), str(archive),
                    "--input-out", str(root / "movie.input"), "--sram-out", str(seed),
                    "--sram-size", "8192", "--json-out", str(root / "movie-meta.json")],
                   check=True, capture_output=True, timeout=30)
    assert sha(seed) == meta["emitted_sram_sha256"]
    user = root / "user"; user.mkdir()
    subprocess.run([str(fixture), str(user), str(seed)], check=True, capture_output=True, timeout=30)
    save = user / "saves" / ("profile-" + profile)
    disk = save / "save.srm"
    typed = save / "host-profile.txt"
    assert sha(disk) == sha(seed) and typed.is_file()
    def archives():
        return {str(x.relative_to(user)): sha(x) for x in user.rglob("*")
                if x.is_file() and x.suffix in (".urrun", ".urghost", ".urmatch")}
    def identity():
        return {"raw": sha(disk), "typed": sha(typed), "archives": archives()}
    def verify_typed():
        v = subprocess.run([str(fixture), str(user), profile, "--verify-native-save"],
                           capture_output=True, text=True, timeout=30)
        assert v.returncode == 0 and f"VERIFIED profile={profile} sram=8192" in v.stdout
        assert not (save / "native-sram-checkpoint.pending").exists()
    def run(name, script, smoke):
        work = root / name; work.mkdir()
        dump = work / "dump"; dump.mkdir()
        route = work / "route.script"; route.write_text(script, encoding="ascii")
        config = work / "config.ini"; config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n", encoding="ascii")
        env = dict(os.environ, SNESRECOMP_USER_DATA_DIR=str(user), UR_EXECUTION_MODE="modern",
                   UR_BALDOSA_MODERN_ROOT="1", UR_BALDOSA_MODERN_ROOT_KEY_SMOKE=smoke,
                   UR_BALDOSA_PRACTICE_TEST_STEPS="0", UR_BALDOSA_MODERN_PROFILE_SELECT="1",
                   UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1", UR_BALDOSA_MODERN_INPUT="1",
                   UR_BALDOSA_PAUSE_SMOKE="0", UR_BALDOSA_EARNED_TOUR_TRACE="1",
                   UR_NOGAP_GUEST_WITNESS="1", SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="windows",
                   SNESRECOMP_DUMP_DIR=str(dump), SNESRECOMP_FRAMEDUMP_PIXELS="0")
        boot = disk.read_bytes()
        proc = subprocess.run([str(exe), "--no-launcher", "--config", str(config), "--script", str(route), str(rom)],
                              cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              encoding="utf-8", errors="replace", timeout=600)
        log = proc.stdout
        (out / (name + ".log")).write_text(log)
        samples = {}
        for tag in ("entry-1", "after-drive-1", "result-1", "after-stock-continue", "entry-2", "after-drive-2", "result-2", "cold-main"):
            file = dump / (tag + ".wram.bin")
            if file.is_file():
                w = file.read_bytes()
                samples[tag] = {"menu": w[0x9f], "active": w[0x313], "track": w[0xce],
                                "frame": p.observed_dump_frame(log, tag)}
        observed = [(int(f), int(w, 16)) for f, w in re.findall(r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$", log, re.M)]
        exact_inputs = {}
        for n in (1, 2):
            first, last = samples.get(f"entry-{n}"), samples.get(f"after-drive-{n}")
            if first and last:
                start, finish = first["frame"], last["frame"]
                actual = [(f, w) for f, w in observed if start < f <= finish]
                exact_inputs[str(n)] = finish - start == len(words) and actual == [(start + i + 1, 0x40000000 | w) for i, w in enumerate(words)]
        receipt["attempts"][name] = {"returncode": proc.returncode, "samples": samples,
            "exact_inputs": exact_inputs, "identity_after": identity(),
            "practice_entered": log.count("practice_entered=1 course=0 original_course=1 race=1 source_identity=verified"),
            "practice_restored": log.count("practice_sram_restored=1 bytes=8192"),
            "practice_rejected": "practice_rejected=" in log,
            "published_result": any(t in log for t in ("UR_BALDOSA_NATIVE_RESULT observed=1", "UR_BALDOSA_NATIVE_RUN CAPTURED=1", "UR_BALDOSA_LIVE_TOUR_SAVE", "UR_BALDOSA_LIVE_CIRCUIT_SAVE", "UR_BALDOSA_LIVE_TOUR_COMPLETION"))}
        retain()
        assert proc.returncode == 0
        verify_named_profile_boot_bytes(log, boot, profile)
        verify_typed()
        return receipt["attempts"][name]
    # Isolate the observed post-cold-launch drift from Practice. Two
    # consecutive no-Practice cold boots from the same fixture distinguish
    # normal boot writes from a Practice-dependent persistence regression.
    cold_route = "turbo on\nuntil 009F == D7 3600\ndump cold-main\nquit\n"
    expected_before = {
        "raw": "cfa44d1758b4077c397b8f520562fe0f6b0bbd86fe4eb5730850bf20237fab6b",
        "typed": "4cac29adcab107fbeb8358d56e8ffdfa1abe3176e435888a364434cd67a8d7a0",
        "archives": {},
    }
    expected_after = {
        "raw": "569e93718ca3d345537bc05ce644b85425e11b761d6b7b189aee2ceb31051e25",
        "typed": "f4a51ea559d3b947695ec7db0fd3bc9af3278aef99bd10c08ae00bf682c28c6f",
        "archives": {},
    }
    def snapshot():
        return disk.read_bytes(), typed.read_bytes()
    def difference(before, after):
        raw_before, typed_before = before
        raw_after, typed_after = after
        assert len(raw_before) == len(raw_after) == 8192
        offsets = [i for i, (a, b) in enumerate(zip(raw_before, raw_after)) if a != b]
        return {"raw_changed_count": len(offsets),
                "raw_changed_offsets_first_128": offsets[:128],
                "typed_changed": typed_before != typed_after,
                "typed_size_before": len(typed_before),
                "typed_size_after": len(typed_after)}
    receipt["scope"] = "control-only repeated cold boot; discriminate Practice-dependent save drift from ordinary startup writes; no gameplay or formal credit"
    receipt["prior_practice_run"] = 52558633442
    receipt["expected_before"] = expected_before
    receipt["expected_after"] = expected_after
    retain()
    for n in range(1, 4):
        before = snapshot()
        before_identity = identity()
        result = run(f"control-cold-{n}", cold_route, "0")
        assert result["samples"]["cold-main"]["menu"] == 0xd7
        assert result["practice_entered"] == result["practice_restored"] == 0
        assert not result["practice_rejected"] and not result["published_result"]
        assert not identity()["archives"]
        result["identity_before"] = before_identity
        result["difference"] = difference(before, snapshot())
        result["matches_prior_transition"] = before_identity == expected_before and identity() == expected_after
        retain()
    receipt["prior_transition_reproduced_without_practice"] = any(
        item["matches_prior_transition"] for item in receipt["attempts"].values())
    receipt["passed"] = True
    retain()



def verify_export_cohort(fixture, source_sha, exe_sha256, zip_sha256, fixture_sha256):
    """Bind the fixture to the existing exact-source reusable Windows export."""
    root = fixture.parent
    names = {EXE: exe_sha256,
             "ur-baldosa-modern-profile-fixture.exe": fixture_sha256,
             "UR-Recomp-Baldosa-Windows-x64-ROMLESS.zip": zip_sha256}
    expected = set(names) | {"source-commit.txt", "SHA256SUMS"}
    assert fixture.name == "ur-baldosa-modern-profile-fixture.exe"
    assert {p.name for p in root.iterdir()} == expected
    assert all((root / n).is_file() and not (root / n).is_symlink() for n in expected)
    assert (root / "source-commit.txt").read_text(encoding="ascii").splitlines() == [source_sha]
    checksums = {}
    for line in (root / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        assert match is not None and match[2] not in checksums
        checksums[match[2]] = match[1]
    assert checksums == names
    for name, expected_sha in names.items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected_sha
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in ("source-commit.txt", "SHA256SUMS")}


def main():
    if os.name != "nt" or not __debug__:
        raise RuntimeError("requires Win32 and enabled strict assertions")
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("zip","binding","fixture","rom","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    for name in ("source-sha","zip-sha256","exe-sha256","fixture-sha256"):
        parser.add_argument("--"+name,required=True)
    for name in ("candidate-run-id","package-artifact-id","binding-artifact-id","fixture-artifact-id"):
        parser.add_argument("--"+name,type=int,required=True)
    args=parser.parse_args()
    if min(args.candidate_run_id,args.package_artifact_id,args.binding_artifact_id,args.fixture_artifact_id)<1:
        raise ValueError("invalid candidate artifact locator")
    for value,length in ((args.source_sha,40),(args.zip_sha256,64),(args.exe_sha256,64),(args.fixture_sha256,64)):
        if not re.fullmatch(r"[0-9a-f]{"+str(length)+r"}",value):
            raise ValueError("invalid immutable candidate identity")
    digest=lambda data:hashlib.sha256(data).hexdigest()
    for path in (args.zip,args.binding,args.fixture,args.rom):
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing or redirected candidate input")
    archive=args.zip.read_bytes()
    receipt=json.loads(args.binding.read_text(encoding="utf-8"))
    assert digest(archive)==args.zip_sha256==receipt["zip_sha256"]
    assert receipt["source_revision"]==args.source_sha
    assert receipt["journey_and_packaged_executable_sha256"]==args.exe_sha256
    cohort_receipts=verify_export_cohort(args.fixture,args.source_sha,args.exe_sha256,args.zip_sha256,args.fixture_sha256)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(set(z.namelist()))
        manifest=json.loads(z.read(PREFIX+MANIFEST))
        assert manifest["format"]=="ur-recomp-baldosa-windows-x64-romless-candidate-v1"
        assert manifest["project_revision"]==args.source_sha
        assert manifest["rom_bundled"] is False and manifest["profile_data_bundled"] is False
        assert manifest["rom_sha256_required"]==p.entry.USA_ROM_SHA256
        listed={i["path"]:i["sha256"] for i in manifest["immutable_files"]}
        assert len(listed)==len(manifest["immutable_files"])
        assert set(listed)=={EXE,LAUNCHER,README}
        assert set(z.namelist())=={PREFIX+n for n in (*listed,MANIFEST)}
        assert listed==receipt["manifest_immutable_files"]
        for item in manifest["immutable_files"]:
            payload=z.read(PREFIX+item["path"])
            assert len(payload)==item["bytes"] and digest(payload)==item["sha256"]
        image=z.read(PREFIX+EXE)
    assert listed[EXE]==digest(image)==args.exe_sha256
    assert image[:2]==b"MZ" and image[struct.unpack_from("<I",image,0x3c)[0]:][:6]==b"PE\0\0\x64\x86"
    args.out.mkdir(parents=True,exist_ok=False)
    public={"source_sha":args.source_sha,"zip_sha256":args.zip_sha256,
            "candidate_run_id":args.candidate_run_id,"package_artifact_id":args.package_artifact_id,
            "binding_artifact_id":args.binding_artifact_id,"fixture_artifact_id":args.fixture_artifact_id,
            "exe_sha256":args.exe_sha256,"fixture_sha256":args.fixture_sha256,
            "binding_sha256":digest(args.binding.read_bytes()),
            "fixture_export_receipt_sha256":cohort_receipts,
            "usa_course_credit":0,"physical":False,"passed":False,
            "scope":"producer-side bounded diagnostic; no independent adjudication or private raw retention"}
    with tempfile.TemporaryDirectory(prefix="ur-zoo-cut-") as tmp:
        root=Path(tmp)
        raw=root/"private-scratch";raw.mkdir()
        exe=root/EXE;exe.write_bytes(image)
        try:
            execute(exe,args.rom.resolve(),root,raw,args.fixture.resolve())
            assert digest(exe.read_bytes())==args.exe_sha256
            public["passed"]=True
        except Exception as exc:
            # No raw log, input movie, SRAM, typed profile or exception data
            # enters a public artifact or CI error message.
            public["failure_type"]=type(exc).__name__
            public["failure_line"]=traceback.extract_tb(exc.__traceback__)[-1].lineno
            raise RuntimeError("Zoo cut diagnostic failed; inspect bounded receipt") from None
        finally:
            for name in ("cut-verdict","unearned-cut","earned-cut","tour-progression","resumed-bowl","resumed-switcher","resumed-dragster","monster-interrupted","next-event-interrupted","next-event-cancel","switcher-replay","final-award","practice-repeat"):
                path=raw/(name+".json")
                if path.is_file():
                    public[name]=json.loads(path.read_text(encoding="utf-8"))
            registration=raw/"source-registration.json"
            if registration.is_file():
                data=json.loads(registration.read_text(encoding="utf-8"))
                public["source_registration"]={k:v for k,v in data.items()
                    if k.endswith("sha256") or k in ("zero_input_frames","source_entry","source_result","original_entry_anchor_run")}
            # Exact byte identities are useful; raw private scratch stays local
            # to the ephemeral job, never uploaded by this tool.
            public["scratch_hashes"]={p.name:digest(p.read_bytes())
                for p in sorted(raw.iterdir()) if p.is_file() and not p.is_symlink()}
            (args.out/"zoo-cut-receipt.json").write_text(json.dumps(public,indent=2)+"\n",encoding="utf-8")

if __name__=="__main__":
    main()
