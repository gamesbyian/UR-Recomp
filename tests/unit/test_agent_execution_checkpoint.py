"""Offline checks for the durable scheduled-agent resume contract."""
import copy
import json
import unittest

from tools import agent_execution_checkpoint as checkpoint


class AgentExecutionCheckpointTests(unittest.TestCase):
    def load(self, owner):
        return checkpoint.parse_checkpoint(checkpoint.checkpoint_path(owner).read_bytes(), owner)

    def test_checked_in_checkpoints_are_valid_and_independent(self):
        fidelity = self.load("fidelity")
        windows = self.load("windows")
        self.assertNotEqual(fidelity["last_confirmed"]["run_id"], windows["last_confirmed"]["run_id"])
        self.assertNotEqual(fidelity["next"]["work_id"], windows["next"]["work_id"])
        self.assertEqual(fidelity["acceptance"], {"usa_courses": 0, "windows_release_gates": 0})
        self.assertEqual(windows["acceptance"], {"usa_courses": 0, "windows_release_gates": 0})

    def test_previous_success_remains_a_real_source_bound_provenance(self):
        f = self.load("fidelity")
        self.assertEqual(f["last_confirmed"]["run_id"], 46798773223)
        self.assertEqual(f["last_confirmed"]["source_sha"],
                         "f52186f145d61be4f2b4cd20bb29183a402fcc7c")
        self.assertIn("Dragster", f["next"]["action"])

    def test_wrong_owner_wrong_run_url_and_duplicate_keys_fail(self):
        data = self.load("windows")
        for mutation in ({"owner": "fidelity"}, {"last_confirmed": {**data["last_confirmed"], "url": "https://example.com"}}, {"revision": True}):
            bad = copy.deepcopy(data)
            bad.update(mutation)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                checkpoint.parse_checkpoint(json.dumps(bad).encode(), "windows")
        raw = json.dumps(data).replace('"revision": 1', '"revision": 1, "revision": 2')
        with self.assertRaisesRegex(ValueError, "duplicate"):
            checkpoint.parse_checkpoint(raw.encode(), "windows")

    def test_checkpoint_accepts_agent_chosen_attempt_count_and_concise_handoff(self):
        for owner in ("windows", "fidelity"):
            data = self.load(owner)
            data["no_progress_attempts"] = 8
            data["next"]["first_move"] = "Inspect pending CI."
            data["fallback"]["action"] = "Continue independent work."
            # Continuity may include substantial retained result context;
            # length and number of attempts are not execution authority.
            data["notes"] = "evidence " * 3000
            with self.subTest(owner=owner):
                parsed = checkpoint.parse_checkpoint(json.dumps(data).encode(), owner)
                self.assertEqual(parsed["next"]["work_id"], data["next"]["work_id"])
                self.assertEqual(parsed["no_progress_attempts"], 8)

    def test_empty_handoff_still_rejected(self):
        data = self.load("windows")
        data["next"]["first_move"] = "  "
        with self.assertRaisesRegex(ValueError, "next first_move"):
            checkpoint.parse_checkpoint(json.dumps(data).encode(), "windows")

    def test_invalid_evidence_cannot_grant_credit_by_accident(self):
        data = self.load("fidelity")
        for mutation in (
            {"completed_run_ids": []},
            {"last_confirmed": {**data["last_confirmed"], "source_sha": "0" * 12}},
            {"no_progress_attempts": -1},
            {"acceptance": {"usa_courses": "1", "windows_release_gates": 0}},
        ):
            bad = copy.deepcopy(data)
            bad.update(mutation)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                checkpoint.parse_checkpoint(json.dumps(bad).encode(), "fidelity")


if __name__ == "__main__":
    unittest.main()
