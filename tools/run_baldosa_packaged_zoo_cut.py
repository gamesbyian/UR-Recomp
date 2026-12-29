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
    receipt = {"scope": "named native Practice Dragster results, real hosted Win32 X keyboard edges, same-process repeat, no tour or Records publication", "passed": False, "attempts": {}}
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
        config = work / "config.ini"; config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 0\n", encoding="ascii")
        env = dict(os.environ, SNESRECOMP_USER_DATA_DIR=str(user), UR_EXECUTION_MODE="modern",
                   UR_BALDOSA_MODERN_ROOT="1", UR_BALDOSA_MODERN_ROOT_KEY_SMOKE=smoke,
                   UR_BALDOSA_PRACTICE_TEST_STEPS="0", UR_BALDOSA_MODERN_PROFILE_SELECT="1",
                   UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1", UR_BALDOSA_MODERN_INPUT="1",
                   UR_BALDOSA_PAUSE_SMOKE="0", UR_BALDOSA_EARNED_TOUR_TRACE="1",
                   UR_NOGAP_GUEST_WITNESS="1", SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="windows",
                   SNESRECOMP_DUMP_DIR=str(dump), SNESRECOMP_FRAMEDUMP_PIXELS="0")
        boot = disk.read_bytes()
        command = [str(exe), "--no-launcher", "--config", str(config), "--script", str(route), str(rom)]
        key_edges = []
        if name != "same-session":
            proc = subprocess.run(command, cwd=work, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=600)
            log = proc.stdout
            returncode = proc.returncode
        else:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            u32.GetForegroundWindow.restype = wintypes.HWND
            u32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
            u32.GetWindowThreadProcessId.restype = wintypes.DWORD
            u32.keybd_event.argtypes = (wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
            log_path = work / "child.log"
            with log_path.open("wb") as sink:
                child = subprocess.Popen(command, cwd=work, env=env, stdout=sink, stderr=subprocess.STDOUT)
                down = False
                def await_dump(tag):
                    deadline = time.monotonic() + 240
                    path = dump / (tag + ".wram.bin")
                    while child.poll() is None and time.monotonic() < deadline:
                        if path.is_file() and path.stat().st_size >= 0x314:
                            return
                        time.sleep(0.025)
                    raise RuntimeError("missing expected live dump")
                def edge(pressed):
                    nonlocal down
                    assert child.poll() is None
                    pid = wintypes.DWORD()
                    hwnd = u32.GetForegroundWindow()
                    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    assert pid.value == child.pid, "no_keyboard_focus"
                    u32.keybd_event(0x58, 0, 0 if pressed else 2, 0)
                    down = pressed
                    key_edges.append("down" if pressed else "up")
                try:
                    assert actual_image(child) == exe.resolve()
                    await_dump("result-1")
                    edge(True)
                    await_dump("entry-2")
                    await_dump("result-2")
                    # A repeated keydown while the first physical key is still
                    # owned must not trigger another rollback.
                    edge(True)
                    time.sleep(0.35)
                    assert not (dump / "entry-3.wram.bin").exists()
                    edge(False)
                    time.sleep(0.15)
                    edge(True)
                    await_dump("entry-3")
                    edge(False)
                    child.wait(timeout=120)
                except Exception as exc:
                    receipt["input_failure"] = type(exc).__name__
                    receipt["input_failure_line"] = traceback.extract_tb(exc.__traceback__)[-1].lineno
                finally:
                    if down and child.poll() is None:
                        pid = wintypes.DWORD()
                        u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
                        if pid.value == child.pid:
                            u32.keybd_event(0x58, 0, 2, 0)
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=30)
            log = log_path.read_text(encoding="utf-8", errors="replace")
            returncode = child.returncode
        (out / (name + ".log")).write_text(log)
        samples = {}
        for tag in ("entry-1", "after-drive-1", "result-1", "entry-2", "after-drive-2", "result-2", "entry-3", "cold-main"):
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
        receipt["attempts"][name] = {"returncode": returncode, "samples": samples, "key_edges": key_edges,
            "repeat_applied": log.count("practice_repeat=applied course=0"),
            "repeat_rejected": "practice_repeat=rejected" in log,
            "exact_inputs": exact_inputs, "identity_after": identity(),
            "practice_entered": log.count("practice_entered=1 course=0 original_course=1 race=1 source_identity=verified"),
            "practice_restored": log.count("practice_sram_restored=1 bytes=8192"),
            "practice_rejected": "practice_rejected=" in log,
            "published_result": any(t in log for t in ("UR_BALDOSA_NATIVE_RESULT observed=1", "UR_BALDOSA_NATIVE_RUN CAPTURED=1", "UR_BALDOSA_LIVE_TOUR_SAVE", "UR_BALDOSA_LIVE_CIRCUIT_SAVE", "UR_BALDOSA_LIVE_TOUR_COMPLETION"))}
        retain()
        assert returncode == 0 and "input_failure" not in receipt
        verify_named_profile_boot_bytes(log, boot, profile)
        verify_typed()
        return receipt["attempts"][name]
    # Establish a same-binary stable startup baseline, without masking bytes.
    cold_route = "turbo on\nuntil 009F == D7 3600\ndump cold-main\nquit\n"
    for n in range(3):
        control = run("baseline-" + str(n), cold_route, "0")
        assert not control["published_result"] and not control["identity_after"]["archives"]
        assert control["repeat_applied"] == 0
    baseline = identity()
    assert baseline == receipt["attempts"]["baseline-1"]["identity_after"]
    receipt["baseline"] = baseline; retain()
    def result_route(n):
        return (f"turbo on\nuntil 0313 == 01 3600\ndump entry-{n}\n" + encoded +
                f"dump after-drive-{n}\nuntil 009F == 99 900\nwait 6\nturbo off\ndump result-{n}\n")
    # The wait for active race is immediately after the result dump; no
    # deliberate guest-frame advance between observed restore and next drive.
    script = result_route(1) + result_route(2) + (
        "until 0313 == 01 3600\ndump entry-3\nwait 12\nquit\n")
    # Keep real-time pacing during result wait until rollback is observed.
    script = script.replace("dump result-1\nturbo on\nuntil 0313 == 01 3600\ndump entry-2\n",
                            "dump result-1\nuntil 0313 == 01 3600\ndump entry-2\nturbo on\n")
    result = run("same-session", script, "11")
    s = result["samples"]
    assert result["practice_entered"] == result["practice_restored"] == 1
    assert not result["practice_rejected"] and not result["published_result"]
    assert not result["repeat_rejected"] and result["repeat_applied"] == 2
    assert result["key_edges"] == ["down", "down", "up", "down", "up"]
    for n in (1, 2, 3):
        assert s[f"entry-{n}"]["active"] == 1 and s[f"entry-{n}"]["track"] == 0
    for n in (1, 2):
        assert s[f"result-{n}"]["menu"] == 0x99 and s[f"result-{n}"]["active"] != 1
        assert s[f"result-{n}"]["track"] == 0
    assert result["exact_inputs"] == {"1": True, "2": True}
    assert identity() == baseline
    cold = run("cold", cold_route, "0")
    assert cold["samples"]["cold-main"]["menu"] == 0xd7 and identity() == baseline
    receipt["passed"] = True; retain()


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
    # Separate older fixture cohort: never represent it as same-source.
    cohort_receipts=verify_export_cohort(args.fixture,"09702ba8d1a585d566d69fd63385ec010ec2e7f9","023a7949d4afd0f6b442c8eb0889d5cebc230af247bdfba1584e54cb4181be45","3319a9d3baca04dd8986d2a2a4366efac8e782834f8cedf973a43cbec7c867f6",args.fixture_sha256)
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
            "fixture_producer_run_id":52487296719, "fixture_source_sha":"09702ba8d1a585d566d69fd63385ec010ec2e7f9",
            "fixture_cohort_outer_sha256":"3d4b4504b4551eb42214c70963aa10f85f098ca6e50c5a6e8839a12dae09ffb2",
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
