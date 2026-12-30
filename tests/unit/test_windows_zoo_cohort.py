import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import windows_zoo_cohort as c


def example():
    return dict(source_sha="a"*40, run_id=1, cohort_id=2, binding_id=3,
                **{k: "b"*64 for k in c.HASHES})


def archive(names):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name in names:
            z.writestr(name, b"data")
    return b.getvalue()


class CohortTests(unittest.TestCase):
    def test_manifest_and_refusals(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"request.json"
            m = example()
            p.write_text(json.dumps(m))
            self.assertEqual(c.manifest(p), m)
            for key, value in (("run_id", True), ("source_sha", "main"),
                               ("cohort_id", 3), ("exe_sha256", "x"*64),
                               ("extra", "arbitrary command")):
                p.write_text(json.dumps(dict(m, **{key: value})))
                with self.assertRaises(ValueError):
                    c.manifest(p)
            p.write_text(json.dumps(m).replace('"run_id": 1', '"run_id": 1, "run_id": 2'))
            with self.assertRaises(ValueError):
                c.manifest(p)

    def test_same_run_exact_artifact(self):
        m = example()
        a = dict(id=2, name="qa-baldosa-native-export", expired=False,
                 digest="sha256:"+m["cohort_sha256"], size_in_bytes=100,
                 workflow_run=dict(id=1, head_sha=m["source_sha"],
                                   repository_id=10, head_repository_id=10))
        c.verify_artifact(a, m, "cohort", a["name"])
        for key, value in (("id", 3), ("expired", True), ("digest", "sha256:wrong"),
                           ("size_in_bytes", c.LIMIT+1), ("name", "different")):
            with self.assertRaises(ValueError):
                c.verify_artifact(dict(a, **{key: value}), m, "cohort", a["name"])
        for key, value in (("id", 9), ("head_sha", "c"*40), ("head_repository_id", 11)):
            with self.assertRaises(ValueError):
                c.verify_artifact(dict(a, workflow_run=dict(a["workflow_run"], **{key: value})),
                                  m, "cohort", a["name"])

    def test_successful_producer(self):
        m = example()
        r = dict(id=1, head_sha=m["source_sha"], repository={"full_name": c.REPO},
                 head_repository={"full_name": c.REPO}, conclusion="success",
                 path=".github/workflows/agent-bounded-experiments.yml")
        c.verify_run(r, m)
        for key, value in (("conclusion", "failure"), ("head_sha", "c"*40),
                           ("path", ".github/workflows/other.yml"),
                           ("head_repository", {"full_name": "other/repo"})):
            with self.assertRaises(ValueError):
                c.verify_run(dict(r, **{key: value}), m)

    def test_closed_pr_origin_and_refusals(self):
        run = {"pull_requests": [], "head_branch": "fidelity/native-practice-result-repeat-20261229"}
        pr = {"number": 3576, "merged": True,
              "head": {"sha": c.PR_HEAD, "ref": run["head_branch"], "repo": {"full_name": c.REPO}},
              "base": {"ref": "main", "repo": {"full_name": c.REPO}},
              "merge_commit_sha": "2422f48186ec54196d8b409de8f1195392d6cb89"}
        commit = {"sha": c.PR_SOURCE, "parents": [
            {"sha": "8bcca130d0cabcb45968b5e0998ab10b8639dbd7"}, {"sha": c.PR_HEAD}],
            "tree": {"sha": "98b4a4a6257888d8fac11cc4821ac1bde6224d5c"}}
        def verify(p, s):
            with patch.object(c, "api", side_effect=[json.dumps(p).encode(), json.dumps(s).encode()]):
                c.verify_pr_origin(run)
        verify(pr, commit)
        for bad in (dict(pr, merged=False), dict(pr, merge_commit_sha="0"*40),
                    dict(pr, head=dict(pr["head"], sha="0"*40))):
            with self.assertRaises(ValueError):
                verify(bad, commit)
        for bad in (dict(commit, parents=commit["parents"][::-1]),
                    dict(commit, tree={"sha": "0"*40})):
            with self.assertRaises(ValueError):
                verify(pr, bad)
        with patch.object(c, "api") as api:
            with self.assertRaises(ValueError):
                c.verify_pr_origin(dict(run, pull_requests=[{"number": 999}]))
            api.assert_not_called()
        with patch.object(c, "api") as api:
            c.verify_pr_origin(dict(run, pull_requests=[{
                "number": 3576, "head": {"sha": c.PR_HEAD},
                "base": {"sha": "afbf5574db2bc927264a8cb7c7a7ae56a93e055c"}}]))
            api.assert_not_called()

    def test_archive_exact_set_and_digest(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            data = archive(c.BINDING)
            c.unpack(data, c.digest(data), c.BINDING, root/"good")
            self.assertEqual((root/"good"/"candidate-binding.json").read_bytes(), b"data")
            with self.assertRaises(ValueError):
                c.unpack(data, "0"*64, c.BINDING, root/"wrong-hash")
            for names in (["../outside"], ["candidate-binding.json", "extra"],
                          ["candidate-binding.json", "candidate-binding.json"], []):
                bad = archive(names)
                with self.assertRaises(ValueError):
                    c.unpack(bad, c.digest(bad), c.BINDING, root/"bad")
            self.assertFalse((root/"bad").exists())


if __name__ == "__main__":
    unittest.main()
