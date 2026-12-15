"""Static safety contract for the opt-in changed-workflow zizmor audit."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ZizmorHygieneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = (ROOT / ".github/workflows/repo-hygiene.yml").read_text()

    def test_existing_hygiene_runner_remains_single_job(self):
        self.assertEqual(self.workflow.count("  hygiene:\n"), 1)
        self.assertIn("Validate changed workflow files with actionlint", self.workflow)
        self.assertIn("Advisory offline zizmor security scan of changed workflow files", self.workflow)
        self.assertNotIn("  zizmor:\n", self.workflow)

    def test_scanned_checkout_is_exact_upstream_pin_and_no_persisted_token(self):
        self.assertIn(
            "uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
            self.workflow)
        self.assertIn("persist-credentials: false", self.workflow)
        self.assertIn("permissions:\n  contents: read\n  pull-requests: read", self.workflow)
        self.assertNotIn("uses: actions/checkout@v4", self.workflow)

    def test_security_pilot_is_advisory_and_only_on_pull_requests(self):
        section = self.workflow.split(
            "      - name: Advisory offline zizmor security scan of changed workflow files\n", 1)[1]
        self.assertIn("if: github.event_name == 'pull_request'", section)
        self.assertIn("continue-on-error: true", section)
        self.assertIn("grep -E '^\\.github/workflows/[^/]+\\.ya?ml$'", section)
        self.assertIn('if [[ -f "$path" ]]', section)

    def test_exact_upstream_release_hash_and_no_online_security_audit(self):
        section = self.workflow.split("      - name: Advisory offline zizmor", 1)[1]
        self.assertIn("version=1.31.1", section)
        self.assertIn("d185f726bdaf92df78273217dfdd24ebcd6b0ef48cf3ce776ff5762b6e138c99", section)
        self.assertIn("sha256sum --check --status", section)
        self.assertIn("--offline --min-severity high", section)
        self.assertNotIn("--fix", section)
        self.assertNotIn("pip install", section)
        self.assertNotIn("sudo ", section)

    def test_github_pr_file_discovery_fails_explicitly_before_filter(self):
        actionlint = self.workflow.split(
            "      - name: Validate changed workflow files with actionlint", 1)[1]
        actionlint, advisory = actionlint.split(
            "      - name: Advisory offline zizmor", 1)
        self.assertIn("set -euo pipefail", actionlint)
        self.assertLess(actionlint.index("--jq '.[].filename' >"),
                        actionlint.index("grep -E '^\\.github/workflows"))
        self.assertIn("gh api --paginate", actionlint)
        census = 'pr_files="$RUNNER_TEMP/actionlint-pr-files.txt"'
        self.assertIn(census, actionlint)
        self.assertIn(census, advisory)
        self.assertIn("set -euo pipefail", advisory)
        self.assertLess(advisory.index('test -f "$pr_files"'),
                        advisory.index("grep -E '^\\.github/workflows"))
        self.assertNotIn("gh api", advisory)


if __name__ == "__main__":
    unittest.main()
