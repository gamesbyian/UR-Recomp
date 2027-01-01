#!/usr/bin/env python3
"""Retrieve one existing Windows export and run the fixed Zoo durability probe."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile
from assemble_baldosa_windows_candidate import EXE

REPO = "gamesbyian/UR-Recomp"
ZIP = "UR-Recomp-Baldosa-Windows-x64-ROMLESS.zip"
FIXTURE = "ur-baldosa-modern-profile-fixture.exe"
COHORT = {ZIP, FIXTURE, EXE, "source-commit.txt", "SHA256SUMS"}
BINDING = {"candidate-binding.json"}
IDS = {"run_id", "cohort_id", "binding_id"}
HASHES = {"cohort_sha256", "binding_sha256", "zip_sha256", "exe_sha256", "fixture_sha256"}
FIELDS = IDS | HASHES | {"source_sha"}
LIMIT = 64 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate manifest key")
        result[key] = value
    return result


def manifest(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 4096:
        raise ValueError("invalid cohort manifest file")
    value = json.loads(path.read_bytes(), object_pairs_hook=unique)
    if not isinstance(value, dict) or set(value) != FIELDS:
        raise ValueError("invalid cohort manifest fields")
    for key in IDS:
        if type(value[key]) is not int or not 0 < value[key] < 2**63:
            raise ValueError("invalid artifact locator")
    if value["cohort_id"] == value["binding_id"]:
        raise ValueError("cohort and binding must be separate artifacts")
    for key in HASHES | {"source_sha"}:
        size = 40 if key == "source_sha" else 64
        if not isinstance(value[key], str) or not re.fullmatch("[0-9a-f]{%d}" % size, value[key]):
            raise ValueError("invalid immutable identity")
    return value


def api(suffix):
    # No shell or request-supplied endpoint. GH_TOKEN is scoped to fetch step.
    return subprocess.run(["gh", "api", "repos/" + REPO + suffix],
                          check=True, stdout=subprocess.PIPE, timeout=120).stdout


def verify_run(run, m):
    if (run["id"] != m["run_id"] or run["head_sha"] != m["source_sha"]
            or run["repository"]["full_name"] != REPO
            or run["head_repository"]["full_name"] != REPO
            or run["conclusion"] != "success"
            or run["path"].split("@", 1)[0] not in {
                ".github/workflows/agent-bounded-experiments.yml",
                ".github/workflows/baldosa-windows-native-bridge.yml"}):
        raise ValueError("not a successful exact-source producer run")


def verify_artifact(a, m, kind, name):
    run = a["workflow_run"]
    if (a["id"] != m[kind + "_id"] or a["name"] != name or a["expired"]
            or run["id"] != m["run_id"] or run["head_sha"] != m["source_sha"]
            or run["repository_id"] != run["head_repository_id"]
            or a["digest"] != "sha256:" + m[kind + "_sha256"]
            or not 0 < a["size_in_bytes"] <= LIMIT):
        raise ValueError("artifact provenance mismatch")


def unpack(data, expected_sha, names, destination):
    if len(data) > LIMIT or digest(data) != expected_sha:
        raise ValueError("outer archive digest or size mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members = z.infolist()
        if (len(members) != len(names) or {i.filename for i in members} != names
                or any(i.is_dir() or (i.external_attr >> 16) & 0o170000 == 0o120000
                       for i in members)
                or sum(i.file_size for i in members) > LIMIT):
            raise ValueError("unexpected archive member")
        destination.mkdir(parents=True, exist_ok=False)
        for member in members:
            (destination / member.filename).write_bytes(z.read(member))


def fetch(m, root):
    verify_run(json.loads(api("/actions/runs/" + str(m["run_id"]))), m)
    root.mkdir(parents=True, exist_ok=False)
    for kind, name, names in (("cohort", "qa-baldosa-native-export", COHORT),
                               ("binding", "baldosa-win32-candidate-binding", BINDING)):
        endpoint = "/actions/artifacts/" + str(m[kind + "_id"])
        a = json.loads(api(endpoint))
        verify_artifact(a, m, kind, name)
        data = api(endpoint + "/zip")
        if len(data) != a["size_in_bytes"]:
            raise ValueError("artifact byte length mismatch")
        unpack(data, m[kind + "_sha256"], names, root / kind)


def run(m, root, out):
    here = Path(__file__).resolve().parent
    cohort = root / "cohort"
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in {"GH_TOKEN", "GITHUB_TOKEN", "ACTIONS_RUNTIME_TOKEN"}
           and not k.upper().startswith("ACTIONS_ID_TOKEN_")}
    subprocess.run([
        sys.executable, str(here / "run_baldosa_packaged_zoo_cut.py"),
        "--zip", str(cohort / ZIP), "--binding", str(root / "binding" / "candidate-binding.json"),
        "--fixture", str(cohort / FIXTURE),
        "--rom", str(here.parent / "reference/roms/retail/Uniracers_USA.sfc"),
        "--out", str(out), "--source-sha", m["source_sha"],
        "--zip-sha256", m["zip_sha256"], "--exe-sha256", m["exe_sha256"],
        "--fixture-sha256", m["fixture_sha256"],
        "--candidate-run-id", str(m["run_id"]),
        "--package-artifact-id", str(m["cohort_id"]),
        "--fixture-artifact-id", str(m["cohort_id"]),
        "--binding-artifact-id", str(m["binding_id"]),
    ], check=True, env=env, timeout=1800)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("fetch", "run"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    m = manifest(args.manifest)
    if args.operation == "fetch":
        fetch(m, args.root)
    elif args.out is not None:
        run(m, args.root, args.out)
    else:
        parser.error("--out is required for run")



# Experiment-local alternate entry point: exact successful PR package, no fixture.
PR_RUN = 53184704240
PR_HEAD = "35cb490dd34c9444a28a221af95b4731aacffbd0"
PR_SOURCE = "92865e5f59d7d6dc317f992d9dd55c04224e4b1b"
PR_BASE = "22381f24ec387c4cc2d16baaef9ada711507f92c"
PR_TREE = "09db09ff59728ff2be1eed6fed2661c9e7846273"
PACKAGE_ID = 18421177196
BINDING_ID = 18420594471
PACKAGE_OUTER = "dc79c2b59a77f7fd75d1cfb177e6c18756b5daad0f5bc2a60b21045a1dd97337"
BINDING_OUTER = "76d4684129de7f7e889498a58511da6ee41c52de30aa65fe7080fc225d6a87a3"


def fetch_career(root):
    run_info = json.loads(api("/actions/runs/" + str(PR_RUN)))
    verify_run(run_info, {"run_id": PR_RUN, "source_sha": PR_HEAD})
    assert run_info["event"] == "pull_request"
    assert run_info["path"].split("@", 1)[0] == ".github/workflows/baldosa-windows-native-bridge.yml"
    # GitHub can clear a merged PR run's association list. Require the
    # exact merged PR and tested synthetic checkout, not merely a run ID.
    links = run_info["pull_requests"]
    if links:
        assert any(link["number"] == 3624 and link["head"]["sha"] == PR_HEAD
                   and link["base"]["sha"] == PR_BASE for link in links)
    pr = json.loads(api("/pulls/3624"))
    assert pr["number"] == 3624 and pr["merged"] is True
    assert pr["head"]["sha"] == PR_HEAD and pr["base"]["sha"] == PR_BASE
    assert pr["head"]["repo"]["full_name"] == pr["base"]["repo"]["full_name"] == REPO
    assert pr["merge_commit_sha"] == "588ccc9fe0dd10fcf0d1cd70d3ab31a7b66795dd"
    source = json.loads(api("/git/commits/" + PR_SOURCE))
    assert source["sha"] == PR_SOURCE and source["tree"]["sha"] == PR_TREE
    assert [p["sha"] for p in source["parents"]] == [PR_BASE, PR_HEAD]
    root.mkdir(parents=True, exist_ok=False)
    for kind, ident, name, sha, names in (
        ("package", PACKAGE_ID, "baldosa-modern-windows-x64-romless-candidate",
         PACKAGE_OUTER, {ZIP, ZIP + ".sha256"}),
        ("binding", BINDING_ID, "baldosa-win32-candidate-binding",
         BINDING_OUTER, BINDING),
    ):
        endpoint = "/actions/artifacts/" + str(ident)
        a = json.loads(api(endpoint))
        verify_artifact(a, {"run_id": PR_RUN, "source_sha": PR_HEAD,
                            "pr_id": ident, "pr_sha256": sha}, "pr", name)
        data = api(endpoint + "/zip")
        assert len(data) == a["size_in_bytes"]
        unpack(data, sha, names, root / kind)


def career_main():
    parser = argparse.ArgumentParser(description="Exact PR Career continuation diagnostic")
    parser.add_argument("operation", choices=("fetch", "run"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    assert not args.manifest.is_symlink() and args.manifest.stat().st_size < 4096
    assert json.loads(args.manifest.read_bytes(), object_pairs_hook=unique) == {
        "schema": "ur-experiment-career-pr-package/1", "run_id": PR_RUN,
        "source_sha": PR_SOURCE, "head_sha": PR_HEAD,
        "package_id": PACKAGE_ID, "binding_id": BINDING_ID,
        "package_outer_sha256": PACKAGE_OUTER, "binding_outer_sha256": BINDING_OUTER,
    }
    if args.operation == "fetch":
        fetch_career(args.root)
        # Separately pinned, previously audited codec fixture. No old game is executed.
        fixture_manifest = {"source_sha":"83b70ae20908de4bb05eb880ac41fcdbecdd7cf4","run_id":53145921373,"cohort_id":18406731752,"binding_id":18406726606,"cohort_sha256":"61a933c5c03d11f8f3d30d4a80ea64d00a07c613c283f73a90aaae460179db8c","binding_sha256":"f961397582ca9069447a28ccf2bb9c0ea3b62e655f804dfbe571ac5a08e89cec","zip_sha256":"7bf64bea9fa3773f269c51d054b84bacc1f7efd2e48f447441df7146cea6e6a1","exe_sha256":"7de9f50512ddece2dde81a082c548064e93356b90b55e6bfef1f0777880294c4","fixture_sha256":"b00cc11ba049ddb0b5e96fa073ea2b28c2f6ff63fd249797cc8df448794802f2"}
        fetch(fixture_manifest, args.root / 'codec-source')
        assert digest((args.root / 'codec-source' / 'cohort' / FIXTURE).read_bytes()) == fixture_manifest['fixture_sha256']
    else:
        assert args.out is not None
        env = {k: v for k, v in os.environ.items()
               if k.upper() not in {"GH_TOKEN", "GITHUB_TOKEN", "ACTIONS_RUNTIME_TOKEN"}
               and not k.upper().startswith("ACTIONS_ID_TOKEN_")}
        subprocess.run([sys.executable, str(Path(__file__).with_name("run_career_pr_package.py")),
                        str(args.root), str(args.out)], check=True, env=env, timeout=1800)


if __name__ == "__main__":
    career_main()
