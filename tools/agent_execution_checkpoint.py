#!/usr/bin/env python3
"""Small, offline contract for resumable execution-agent checkpoints.

These records are routing evidence, never automatic game QA acceptance.
Validate before publishing an agent-state branch update. Use 'show' to
print only the current next executable action.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNERS = ("fidelity", "windows")
SCHEMA = "ur-agent-resume/1"
SHA = re.compile(r"[0-9a-f]{40}\Z")
WORK_ID = re.compile(r"[A-Z][A-Z0-9-]{3,79}\Z")


def no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def parse_checkpoint(source: bytes, expected_owner: str | None = None) -> dict:
    if not 0 < len(source) < 16 * 1024:
        raise ValueError("checkpoint must be nonempty and under 16 KiB")
    item = json.loads(
        source.decode("utf-8"),
        object_pairs_hook=no_duplicate_keys,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"nonfinite {value}")),
    )
    if not isinstance(item, dict) or item.get("schema") != SCHEMA:
        raise ValueError("bad checkpoint schema")
    owner = item.get("owner")
    if owner not in OWNERS or (expected_owner and owner != expected_owner):
        raise ValueError("bad owner")
    if type(item.get("revision")) is not int or item["revision"] < 1:
        raise ValueError("revision must be a positive integer")
    if item.get("status") not in ("ready", "running", "blocked", "completed"):
        raise ValueError("bad status")
    evidence = item.get("last_confirmed")
    if not isinstance(evidence, dict) or evidence.get("result") not in (
        "diagnostic_pass", "diagnostic_fail", "causal_difference", "runtime_fix"
    ):
        raise ValueError("invalid last confirmed evidence")
    if not isinstance(evidence.get("source_sha"), str) or not SHA.fullmatch(evidence["source_sha"]):
        raise ValueError("invalid last evidence source SHA")
    run_id = evidence.get("run_id")
    if type(run_id) is not int or run_id < 1:
        raise ValueError("invalid run ID")
    expected_url = f"https://github.com/gamesbyian/UR-Recomp/actions/runs/{run_id}"
    if evidence.get("url") != expected_url:
        raise ValueError("run URL and ID disagree")
    completed = item.get("completed_run_ids")
    if not isinstance(completed, list) or not completed or run_id not in completed:
        raise ValueError("evidence run must be listed as completed")
    if any(type(n) is not int or n < 1 for n in completed) or len(set(completed)) != len(completed):
        raise ValueError("invalid or duplicate completed run ID")
    next_action = item.get("next")
    fallback = item.get("fallback")
    if not isinstance(next_action, dict) or not isinstance(fallback, dict):
        raise ValueError("missing executable action or fallback")
    if not isinstance(next_action.get("work_id"), str) or not WORK_ID.fullmatch(next_action["work_id"]):
        raise ValueError("invalid work ID")
    for field in ("action", "pass_condition", "first_move"):
        if not isinstance(next_action.get(field), str) or len(next_action[field].strip()) < 45:
            raise ValueError(f"missing concrete next {field}")
    for field in ("trigger", "action"):
        if not isinstance(fallback.get(field), str) or len(fallback[field].strip()) < 30:
            raise ValueError(f"missing concrete fallback {field}")
    attempts = item.get("no_progress_attempts")
    if type(attempts) is not int or not 0 <= attempts <= 2:
        raise ValueError("invalid no-progress attempt count")
    if (owner == "windows" and attempts >= 1) or (owner == "fidelity" and attempts >= 2):
        if next_action["work_id"] in (
            "WINDOWS-QA03-REAL-SECOND-FIXTURE", "FIDELITY-DRAGSTER-REGRESSION"
        ):
            raise ValueError("exhausted primary task; must pivot to fallback")
    acceptance = item.get("acceptance")
    if not isinstance(acceptance, dict) or set(acceptance) != {
        "usa_courses", "windows_release_gates"
    }:
        raise ValueError("missing acceptance counters")
    if any(type(value) is not int or value < 0 for value in acceptance.values()):
        raise ValueError("acceptance counters must be nonnegative integers")
    return item


def checkpoint_path(owner: str, root: Path = ROOT) -> Path:
    if owner not in OWNERS:
        raise ValueError("bad owner")
    return root / "docs" / "agent-state" / f"{owner}.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("show", "validate"))
    parser.add_argument("owner", choices=OWNERS)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    item = parse_checkpoint(checkpoint_path(args.owner, args.root).read_bytes(), args.owner)
    if args.command == "show":
        e = item["last_confirmed"]
        n = item["next"]
        print(f"{item['owner']} rev={item['revision']} status={item['status']}")
        print(f"LAST CONFIRMED: {e['url']} ({e['source_sha'][:12]}) {e['result']}")
        print(f"NEXT: {n['work_id']}")
        print(f"FIRST MOVE: {n['first_move']}")
        print(f"PASS: {n['pass_condition']}")
        print(f"FALLBACK: {item['fallback']['action']}")
    else:
        print(f"VALID checkpoint {item['owner']} rev={item['revision']}")


if __name__ == "__main__":
    main()
