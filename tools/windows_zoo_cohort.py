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


# The PR run's API head identifies the PR commit, while its immutable
# package manifest identifies the actual tested synthetic merge checkout.
PR_RUN = 52613902980
PR_HEAD = "7b5eb128765854d955337dfd0b0b1e438764f403"
PR_SOURCE = "90821daee9dc64c06c915072033db1d952f1f78b"
PR_ZIP = "685c920f64ffe1ec87890246463852c9791fed6dea495139353004aee6858193"
PR_EXE = "5566d9cfc052674e18137346e8223a165e849b3ff801f34eb8678364a7184f34"
PR_PACKAGE_ID = 18186236420
PR_BINDING_ID = 18186875502

# Closed PRs can lose their Actions run association. In that case verify
# the exact merged PR and immutable synthetic checkout instead; the PR base
# metadata is not necessarily the first parent of the tested checkout.
def verify_pr_origin(run):
    links = run["pull_requests"]
    if links:
        if not any(pr["number"] == 3576 and pr["head"]["sha"] == PR_HEAD
                   and pr["base"]["sha"] == "afbf5574db2bc927264a8cb7c7a7ae56a93e055c"
                   for pr in links):
            raise ValueError("unexpected producer PR association")
        return
    pr = json.loads(api("/pulls/3576"))
    if (pr["number"] != 3576 or pr["merged"] is not True
            or pr["head"]["sha"] != PR_HEAD
            or pr["head"]["ref"] != run["head_branch"]
            or pr["head"]["repo"]["full_name"] != REPO
            or pr["base"]["repo"]["full_name"] != REPO
            or pr["base"]["ref"] != "main"
            or pr["merge_commit_sha"] != "2422f48186ec54196d8b409de8f1195392d6cb89"):
        raise ValueError("unexpected merged producer PR")
    source = json.loads(api("/git/commits/" + PR_SOURCE))
    if (source["sha"] != PR_SOURCE
            or [p["sha"] for p in source["parents"]] != [
                "8bcca130d0cabcb45968b5e0998ab10b8639dbd7", PR_HEAD]
            or source["tree"]["sha"] != "98b4a4a6257888d8fac11cc4821ac1bde6224d5c"):
        raise ValueError("unexpected tested synthetic checkout")


def fetch_pr_package(root):
    run = json.loads(api("/actions/runs/" + str(PR_RUN)))
    assert run["event"] == "pull_request" and run["id"] == PR_RUN
    assert run["head_sha"] == PR_HEAD and run["conclusion"] == "success"
    assert run["repository"]["full_name"] == run["head_repository"]["full_name"] == REPO
    assert run["path"].split("@", 1)[0] == ".github/workflows/baldosa-windows-native-bridge.yml"
    verify_pr_origin(run)
    for kind, ident, name, sha, names in (
        ("pr-package", PR_PACKAGE_ID, "baldosa-modern-windows-x64-romless-candidate",
         "6fe1725e5c0dd983d67c436df1cf7ffc9d36233d901bd1ed657ea7d80197d75e", {ZIP, ZIP + ".sha256"}),
        ("pr-binding", PR_BINDING_ID, "baldosa-win32-candidate-binding",
         "b07838f39b36e1c53c13d3a5e8db555cacd0f0d8574f6051670729148215dc9e", BINDING)):
        endpoint = "/actions/artifacts/" + str(ident)
        a = json.loads(api(endpoint))
        verify_artifact(a, {"run_id": PR_RUN, "source_sha": PR_HEAD,
                            "pr_id": ident, "pr_sha256": sha}, "pr", name)
        data = api(endpoint + "/zip")
        assert len(data) == a["size_in_bytes"]
        unpack(data, sha, names, root / kind)

def run(m, root, out):
    here = Path(__file__).resolve().parent
    cohort = root / "cohort"
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in {"GH_TOKEN", "GITHUB_TOKEN", "ACTIONS_RUNTIME_TOKEN"}
           and not k.upper().startswith("ACTIONS_ID_TOKEN_")}
    subprocess.run([
        sys.executable, str(here / "run_baldosa_packaged_zoo_cut.py"),
        "--zip", str(root / "pr-package" / ZIP), "--binding", str(root / "pr-binding" / "candidate-binding.json"),
        "--fixture", str(cohort / FIXTURE),
        "--rom", str(here.parent / "reference/roms/retail/Uniracers_USA.sfc"),
        "--out", str(out), "--source-sha", PR_SOURCE,
        "--zip-sha256", PR_ZIP, "--exe-sha256", PR_EXE,
        "--fixture-sha256", m["fixture_sha256"],
        "--candidate-run-id", str(PR_RUN),
        "--package-artifact-id", str(PR_PACKAGE_ID),
        "--fixture-artifact-id", str(m["cohort_id"]),
        "--binding-artifact-id", str(PR_BINDING_ID),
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
        fetch_pr_package(args.root)
    elif args.out is not None:
        run(m, args.root, args.out)
    else:
        parser.error("--out is required for run")


if __name__ == "__main__":
    main()
