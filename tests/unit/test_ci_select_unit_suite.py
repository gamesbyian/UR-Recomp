"""Only bounded, complete, exact-path PRs may bypass the full tooling suite."""
import unittest

from tools.ci_select_unit_suite import (
    BOUNDED_RESEARCH_WORKFLOWS, FOCUSED_TEST_MODULES, OPERATIONS_ONLY,
    OPS_CONTEXT_DOCS, HP_SCIENCE_OBSERVATION_DOCS,
    classify, classify_paged, github_mode,
)


def f(path, status="modified"):
    return {"filename": path, "status": status}


class UnitSuiteSelectorTests(unittest.TestCase):
    def test_only_exact_isolated_operations_paths_choose_fast_suite(self):
        for path in sorted(OPERATIONS_ONLY):
            with self.subTest(path=path):
                self.assertEqual(classify([f(path)]), "ops")
        self.assertEqual(classify([f("tools/agent_control.py"),
                                   f("tests/unit/test_agent_control.py")]), "ops")
        self.assertEqual(classify([f("tools/report_ci_runtime.py"),
                                   f("tests/unit/test_report_ci_runtime.py")]), "ops")
        self.assertEqual(classify([f("tools/hp_compute_watch.py"),
                                   f("tests/unit/test_hp_compute_watch.py")]), "ops")
        self.assertIn("tests.unit.test_hp_compute_watch", FOCUSED_TEST_MODULES)
        for module in (
            "tests.unit.test_hp_science_archive_audit",
            "tests.unit.test_hp_seeded_2p_research",
            "tests.unit.test_stage_windows_smoke_romfree_exe",
        ):
            self.assertIn(module, FOCUSED_TEST_MODULES)
        self.assertIn("tests.unit.test_agent_control", FOCUSED_TEST_MODULES)
        self.assertIn("tests.unit.test_ci_trigger_policy", FOCUSED_TEST_MODULES)
        self.assertIn("tests.unit.test_ci_playtest_request_guard", FOCUSED_TEST_MODULES)
        self.assertIn("tests.unit.test_verify_baldosa_playtest_release", FOCUSED_TEST_MODULES)
        self.assertEqual(classify([f("docs/playtest/REQUEST-WINDOWS-PLAYTEST.md")]), "full")

    def test_resume_tool_changes_are_focused_but_mixed_product_is_full(self):
        changes = [f("tools/agent_execution_checkpoint.py"),
                   f("tests/unit/test_agent_execution_checkpoint.py"),
                   f("docs/EXECUTION-FIRST-OPERATING-MODEL.md")]
        self.assertEqual(classify(changes), "ops")
        self.assertIn("tests.unit.test_agent_execution_checkpoint", FOCUSED_TEST_MODULES)
        self.assertEqual(classify([*changes, f("native/product/example.cpp")]), "full")
        self.assertEqual(classify([*changes, f("docs/RELEASE-QUALITY-LEDGER.json")]), "full")

    def test_read_only_navigation_changes_use_focused_regressions(self):
        for name, test in (
            ("agent_action_handoff", "agent_action_handoff"),
            ("agent_release_control", "agent_release_control"),
            ("build_agent_context", "build_agent_context"),
            ("select_three_project_reuse", "three_project_reuse"),
        ):
            changes = [f("tools/" + name + ".py"), f("tests/unit/test_" + test + ".py")]
            self.assertEqual(classify(changes), "ops")
            self.assertIn("tests.unit.test_" + test, FOCUSED_TEST_MODULES)
            self.assertEqual(classify([*changes, f("docs/RELEASE-QUALITY-LEDGER.json")]), "full")
            self.assertEqual(classify([*changes, f("native/product/example.cpp")]), "full")

    def test_romfree_science_archive_audit_is_isolated_but_producer_is_full(self):
        pair = [f("tools/hp_science_archive_audit.py"),
                f("tests/unit/test_hp_science_archive_audit.py")]
        self.assertEqual(classify(pair), "ops")
        self.assertEqual(classify(pair[:1]), "ops")
        self.assertEqual(classify(pair[1:]), "ops")
        self.assertEqual(classify([*pair, f("tools/hp_compute_watch.py")]), "ops")
        self.assertEqual(HP_SCIENCE_OBSERVATION_DOCS,
                         {"docs/HP-UNATTENDED-2P-RESEARCH.md"})
        self.assertEqual(classify([*pair,
                                  f("docs/HP-UNATTENDED-2P-RESEARCH.md")]), "ops")
        self.assertEqual(classify([f("docs/HP-UNATTENDED-2P-RESEARCH.md")]), "ops")
        for sensitive in (
            "tools/hp_seeded_2p_research.py",
            "tools/qa02_native_2p_seeded_endurance.py",
            "tools/ci/stage_windows_smoke_romfree_exe.py",
            "tests/unit/test_hp_seeded_2p_research.py",
            "tests/unit/test_stage_windows_smoke_romfree_exe.py",
            ".github/workflows/owner-hp-seeded-2p-research.yml",
            ".github/workflows/windows-native-smoke.yml",
            ".github/workflows/tooling-unit-tests.yml",
            "tools/assemble_windows_package.py",
            "docs/RELEASE-QUALITY-LEDGER.json",
            "native/product/uniracers_modern_host.cpp",
        ):
            with self.subTest(sensitive=sensitive):
                self.assertEqual(classify([*pair, f(sensitive)]), "full")
        for status in ("renamed", "removed", "copied", "changed", None):
            with self.subTest(status=status):
                self.assertEqual(classify([f(pair[0]["filename"], status)]), "full")
        self.assertEqual(classify([pair[0], pair[0]]), "full")

    def test_hp_watch_isolated_but_product_or_workflow_changes_remain_full(self):
        watcher = f("tools/hp_compute_watch.py")
        test = f("tests/unit/test_hp_compute_watch.py")
        self.assertEqual(classify([watcher]), "ops")
        self.assertEqual(classify([test]), "ops")
        self.assertEqual(classify([watcher, test]), "ops")
        for sensitive in (
            "tools/hp_seeded_2p_research.py",
            "tools/qa02_native_2p_seeded_endurance.py",
            ".github/workflows/owner-hp-seeded-2p-research.yml",
            ".github/workflows/ops-live-snapshot.yml",
            ".github/workflows/tooling-unit-tests.yml",
            "tests/unit/test_hp_seeded_2p_research.py",
            "native/product/uniracers_modern_host.cpp",
        ):
            with self.subTest(sensitive=sensitive):
                self.assertEqual(classify([watcher, f(sensitive)]), "full")
        for status in ("removed", "renamed", "copied"):
            with self.subTest(status=status):
                self.assertEqual(classify([test, f("tools/hp_compute_watch.py", status)]),
                                 "full")

    def test_exact_non_product_agent_context_docs_are_focused_with_ops(self):
        expected = {
            "docs/AGENT-COORDINATION.md",
            "docs/EXECUTION-FIRST-OPERATING-MODEL.md",
            "docs/HOURLY-AGENT-LINES.md",
            "docs/WORK-QUEUE.md",
        }
        expected.add("AGENTS.md")
        self.assertEqual(OPS_CONTEXT_DOCS, expected)
        for context in expected:
            with self.subTest(context=context):
                self.assertEqual(classify([f("tools/ops_live_status.py"),
                                           f("tests/unit/test_ops_live_status.py"),
                                           f(context)]), "ops")
        self.assertEqual(classify([f("tools/agent_control.py"),
                                   f("docs/HOURLY-AGENT-LINES.md"),
                                   f("native/product/modern_root_menu.hpp")]), "full")
        self.assertEqual(classify([f("tools/agent_control.py"),
                                   f("docs/AGENT-COORDINATION.md", "removed")]), "full")
        for context in expected:
            for status in ("renamed", "copied", "removed", "changed"):
                with self.subTest(context=context, status=status):
                    self.assertEqual(classify([f("tools/ops_live_status.py"),
                                               f(context, status)]), "full")

    def test_any_mixed_or_indirect_change_uses_complete_original_suite(self):
        for path in (
            "tools/ci_select_unit_suite.py",
            "tools/strict_vault_manifest.py",
            "tools/hp_seeded_2p_research.py",
            "tools/qa02_native_2p_seeded_endurance.py",
            ".github/workflows/owner-hp-seeded-2p-research.yml",
            ".github/workflows/ops-live-snapshot.yml",
            ".github/workflows/tooling-unit-tests.yml",
            "docs/RELEASE-QUALITY-LEDGER.json",
            "docs/playtest/REQUEST-WINDOWS-PLAYTEST.md",
            "docs/qa01/REQUEST-ZOO-CAUSAL.md",
            ".github/workflows/manual-romfree-windows-playtest.yml",
            "tools/ci_playtest_request_guard.py",
            "native/product/modern_root_menu.hpp",
            "analysis/agent-context-lanes.json",
            "docs/operations/MAIN-HISTORY-BACKUP.md",
        ):
            with self.subTest(path=path):
                self.assertEqual(classify([f("tools/agent_control.py"), f(path)]),
                                 "full")


    def test_exact_bounded_research_workflow_only_changes_are_fast(self):
        self.assertEqual(len(BOUNDED_RESEARCH_WORKFLOWS), 7)
        self.assertTrue(all(x.startswith(".github/workflows/qa01-rf")
                            and x.endswith(".yml") for x in BOUNDED_RESEARCH_WORKFLOWS))
        for path in sorted(BOUNDED_RESEARCH_WORKFLOWS):
            with self.subTest(path=path):
                self.assertEqual(classify([f(path)]), "ops")
        self.assertEqual(classify([f(x) for x in sorted(BOUNDED_RESEARCH_WORKFLOWS)]),
                         "ops")

    def test_research_ci_fast_path_refuses_any_mixed_or_sensitive_change(self):
        allowed = sorted(BOUNDED_RESEARCH_WORKFLOWS)[0]
        for changed in (
            "tools/agent_control.py",
            "AGENTS.md",
            "tests/unit/test_qa01_rf066_rf062_full_raw_crosswalk.py",
            ".github/workflows/qa01-event-campaign.yml",
            ".github/workflows/qa01-original-stack-producer-compile.yml",
            ".github/workflows/tooling-unit-tests.yml",
            ".github/workflows/repo-hygiene.yml",
            ".github/workflows/manual-romfree-windows-playtest.yml",
            "native/product/modern_root_menu.hpp",
        ):
            with self.subTest(changed=changed):
                self.assertEqual(classify([f(allowed), f(changed)]), "full")
        for changed in (
            ".github/workflows/qa01-event-campaign.yml",
            ".github/workflows/tooling-unit-tests.yml",
            ".github/workflows/qa01-rf999-new-unreviewed.yml",
            "tools/qa01_rf071_getter_vs_script_dump.py",
        ):
            self.assertEqual(classify([f(changed)]), "full")
        for state in ("removed", "renamed", "copied", None):
            self.assertEqual(classify([f(allowed, state)]), "full")
        self.assertEqual(classify([f(allowed), f(allowed)]), "full")

    def test_bounded_workflows_are_real_and_separate_from_release_gates(self):
        from pathlib import Path
        for filename in BOUNDED_RESEARCH_WORKFLOWS:
            with self.subTest(filename=filename):
                file = Path(filename)
                self.assertTrue(file.is_file())
                text = file.read_text(encoding="utf-8")
                self.assertIn("pull_request:", text)
                self.assertNotIn("release-quality-ledger", text.lower())
                self.assertNotIn("RELEASE-QUALITY-LEDGER.json", text)


    def test_deleted_renamed_copied_or_unexpected_status_is_never_fast(self):
        for status in ("removed", "renamed", "copied", "changed", None, ""):
            with self.subTest(status=status):
                self.assertEqual(classify([f("tools/agent_control.py", status)]),
                                 "full")
        self.assertEqual(classify([]), "full")
        self.assertEqual(classify([f("tools/agent_control.py")] * 2), "full")
        self.assertEqual(classify([{"status": "modified"}]), "full")
        self.assertEqual(classify([None]), "full")

    def test_full_page_requires_a_second_complete_short_page(self):
        entries = [f("tools/agent_control.py") for _ in range(100)]
        calls = []
        def fetch(page):
            calls.append(page)
            return entries if page == 1 else []
        # One hundred repeated paths are not credible and cannot be fast,
        # even when the next page is empty.
        self.assertEqual(classify_paged(fetch), "full")
        self.assertEqual(calls, [1, 2])
        self.assertEqual(classify_paged(lambda _: entries), "full")

    def test_partial_page_and_invalid_api_response_are_fail_closed(self):
        for payload in (None, {}, {"message": "rate limited"}, "bad",
                        [f("tools/agent_control.py")] * 101):
            with self.subTest(payload=repr(payload)[:35]):
                self.assertEqual(classify_paged(lambda _: payload), "full")

    def test_failed_auth_manual_mode_or_untrusted_repository_defaults_full(self):
        valid = lambda _: [f("tools/agent_control.py")]
        for repo, number, token in (
            ("gamesbyian/UR-Recomp", "", "token"),
            ("gamesbyian/UR-Recomp", "0", "token"),
            ("gamesbyian/UR-Recomp", "1234", ""),
            ("user/other/segments", "1234", "token"),
            ("github.com/a/b", "1234", "token"),
        ):
            with self.subTest(repo=repo, pr=number):
                self.assertEqual(github_mode(repo, number, token, fetch=valid),
                                 "full")
        self.assertEqual(github_mode("gamesbyian/UR-Recomp", "1234", "token",
                                     fetch=valid), "ops")

    def test_transport_denial_chooses_full_with_no_retry(self):
        seen = []
        def denied(page):
            seen.append(page)
            raise ValueError("HTTP 403")
        self.assertEqual(github_mode("gamesbyian/UR-Recomp", "1234",
                                      "token", fetch=denied), "full")
        self.assertEqual(seen, [1])

    def test_same_required_unit_check_has_focused_and_full_execution(self):
        from pathlib import Path
        workflow = Path(".github/workflows/tooling-unit-tests.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("id: unit-scope", workflow)
        self.assertIn("if: steps.unit-scope.outputs.mode == 'ops'", workflow)
        self.assertIn("if: steps.unit-scope.outputs.mode != 'ops'", workflow)
        self.assertIn("python3 tools/ci_select_unit_suite.py", workflow)
        self.assertIn("python3 tools/partition_unit_tests.py", workflow)
        narrow, full = workflow.split(
            "- name: Execute complete operations regression on exactly scoped PRs",
            1,
        )[1].split(
            "- name: Run full dependency-free Python unit tests in timing-balanced shards",
            1,
        )
        self.assertIn("unit-shard0.log", narrow)
        self.assertIn("unit-shard$i.log", full)
        for module in FOCUSED_TEST_MODULES:
            with self.subTest(module=module):
                self.assertIn(module, narrow)

    def test_allowlist_is_only_exact_py_source_and_its_test_modules(self):
        self.assertIn("tools/agent_execution_checkpoint.py", OPERATIONS_ONLY)
        self.assertIn("tests/unit/test_agent_execution_checkpoint.py", OPERATIONS_ONLY)
        self.assertEqual(len(FOCUSED_TEST_MODULES), len(set(FOCUSED_TEST_MODULES)))
        self.assertTrue(all(
            p.endswith(".py") for p in
            OPERATIONS_ONLY - OPS_CONTEXT_DOCS - HP_SCIENCE_OBSERVATION_DOCS))
        self.assertTrue(all((p.startswith("docs/") or p == "AGENTS.md") and p.endswith(".md")
                            for p in OPS_CONTEXT_DOCS))


if __name__ == "__main__":
    unittest.main()
