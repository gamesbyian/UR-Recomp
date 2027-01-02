"""QA-01 coverage acceptance must never be inferred from static course recovery."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import audit_original_course_event_coverage as audit


class OriginalCourseCensusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(audit.CATALOG.read_text(encoding="utf-8"))
        cls.evidence = json.loads(audit.EVIDENCE.read_text(encoding="utf-8"))

    def test_all_course_families_regions_and_no_false_full_pass(self):
        report = audit.build_census(self.catalog, self.evidence)
        self.assertEqual(report["denominators"], {
            "courses_per_rom": 45,
            "primary_release_cases": 45,
            "regional_comparison_cases": 90,
            "tracked_region_course_cases": 135,
            "race_circuit_cases": 108,
            "stunt_cases": 27,
            "family_cases_per_region": 9,
        })
        self.assertEqual(report["status_counts"], {"partial": 4, "unverified": 131})
        self.assertEqual(report["primary_release_rom"], "usa-retail")
        self.assertEqual(report["by_rom"]["usa-retail"], {"partial": 4, "unverified": 41})
        for variant in audit.COMPARISON_ROMS[1:]:
            self.assertEqual(report["by_rom"][variant], {"unverified": 45})
        self.assertEqual(len(report["entries"]), len(set(
            (r["rom"], r["course_id"]) for r in report["entries"]
        )))
        for region in audit.COMPARISON_ROMS:
            entries = [r for r in report["entries"] if r["rom"] == region]
            self.assertEqual(len(entries), 45)
            for kind in audit.SLOT_KINDS:
                self.assertEqual(sum(r["event_kind"] == kind for r in entries), 9)
        self.assertEqual(
            [r["course_id"] for r in report["entries"]
             if r["status"] == "partial"],
            ["course:01", "course:02", "course:03", "course:20"],
        )

    @staticmethod
    def synthetic_product_observation():
        link = "https://github.com/gamesbyian/UR-Recomp/actions/runs/123"
        return {
            "rom": "usa-retail", "course_id": "course:01",
            "source_sha": "a" * 40, "exe_sha256": "b" * 64,
            "fixture_sha256": "c" * 64, "artifact_id": 456,
            "artifact_sha256": "d" * 64, "native_run": link,
            "evidence_section": "fixture", "scope": "synthetic control",
            "next_check": "synthetic control", "functional_review": link,
            "functional": {k: {"status": "observed", "note": "synthetic control"}
                           for k in audit.FUNCTIONAL_STEPS},
            "quality": {k: {"status": "not_assessed", "note": "synthetic control"}
                        for k in audit.QUALITY_DOMAINS},
            "reference_evidence": [link],
            "discrepancies": [{"domain": "competitive_consistency",
                "disposition": "immaterial", "note": "synthetic control",
                "evidence_ref": link, "next_check": "synthetic control"}],
        }

    def test_product_metrics_preserve_strict_admission_and_count_distinct_courses(self):
        from copy import deepcopy
        row = self.synthetic_product_observation()
        partial = deepcopy(row)
        partial["course_id"] = "course:02"
        partial["functional"]["result"]["status"] = "not_observed"
        report = audit.build_census(self.catalog, dict(self.evidence,
            product_observations=[row, partial]))
        primary = report["product_quality_metrics"]["usa-retail"]
        self.assertEqual(primary, {
            "denominator": 45,
            "functional": {"complete": 1, "partial": 1, "not_adjudicated": 43},
            "product": {"pending": 2, "not_adjudicated": 43},
            "historical_strict_passed": 0,
        })
        self.assertEqual(report["status_counts"], {"partial": 4, "unverified": 131})
        self.assertEqual(report["product_quality_metrics"]["europe-retail"]["functional"],
                         {"not_adjudicated": 45})
        actual = audit.build_census(self.catalog, self.evidence)
        self.assertEqual(sum(actual["product_quality_metrics"]["usa-retail"]["functional"].values()),45)
        self.assertEqual(sum(actual["product_quality_metrics"]["usa-retail"]["product"].values()),45)

    def test_product_migration_requires_review_and_does_not_grant_automatic_credit(self):
        from copy import deepcopy
        row = self.synthetic_product_observation()
        self.assertEqual(audit.product_admission(row), ("complete", "pending"))
        for key, bad in (("source_sha", "wrong"), ("artifact_id", True),
                         ("functional_review", ""), ("scope", "")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.product_admission(dict(row, **{key: bad}))
        altered = deepcopy(row)
        altered["functional"]["result"]["status"] = "not_observed"
        self.assertEqual(audit.product_admission(altered), ("partial", "pending"))
        altered = deepcopy(row)
        altered["functional"]["result"]["status"] = "not_applicable"
        with self.assertRaises(ValueError):
            audit.product_admission(altered)
        with self.assertRaises(ValueError):
            audit.build_census(self.catalog, dict(self.evidence,
                product_observations=[row, row]))

    def test_direct_observation_does_not_require_hosted_fixture_or_artifact(self):
        row = self.synthetic_product_observation()
        for key in ("fixture_sha256", "artifact_id", "artifact_sha256"):
            del row[key]
        row.update(input_provenance="synthetic physical-observer control",
                   evidence_ref="analysis/data/human-observer-receipt.json",
                   evidence_sha256="e" * 64,
                   native_run="analysis/data/human-observer-receipt.json")
        self.assertEqual(audit.product_admission(row), ("complete", "pending"))
        del row["evidence_sha256"]
        with self.assertRaises(ValueError):
            audit.product_admission(row)

    def test_qualification_requires_all_domains_and_resolved_discrepancies(self):
        from copy import deepcopy
        # Synthetic schema control only, never persisted as runtime evidence.
        row = self.synthetic_product_observation()
        link = row["functional_review"]
        row["qualification_review"] = link
        row["rom_sha256"] = audit.EXPECTED_ROM_SHA256[row["rom"]]
        with self.assertRaisesRegex(ValueError, "lacks sufficient"):
            audit.product_admission(row)
        row["quality"] = {k: {"status": "sufficient", "note": "synthetic control",
                              "evidence_ref": link} for k in audit.QUALITY_DOMAINS}
        self.assertEqual(audit.product_admission(row), ("complete", "qualified"))
        for disposition in ("critical", "material", "credible_latent_risk", "unresolved"):
            bad = deepcopy(row)
            bad["discrepancies"][0]["disposition"] = disposition
            with self.subTest(disposition=disposition), self.assertRaises(ValueError):
                audit.product_admission(bad)
        for key in ("reference_evidence", "rom_sha256"):
            bad = deepcopy(row)
            bad[key] = [] if key == "reference_evidence" else "0" * 64
            with self.assertRaises(ValueError):
                audit.product_admission(bad)
        bad = deepcopy(row)
        del bad["quality"]["auditory"]["evidence_ref"]
        with self.assertRaises(ValueError):
            audit.product_admission(bad)

    def test_historical_optimizer_start_x_is_never_promoted_to_runtime_spawn(self):
        report = audit.build_census(self.catalog, self.evidence)
        source = report["historical_start_probes"]
        self.assertEqual(source["classification_counts"], {
            "nonzero_numeric_disagreement": 1,
            "nonzero_numeric_match_only": 42,
            "zero_optimizer_constant_unqualified": 2,
        })
        by_name = {x["name"]: x for x in source["unqualified_and_disagreements"]}
        self.assertEqual(set(by_name), {"Zoom Zoo", "Jumps", "Hill Climb"})
        self.assertEqual(
            (by_name["Zoom Zoo"]["historical_start_x"],
             by_name["Zoom Zoo"]["header_candidate_x16"]),
            (8961, 9200),
        )
        self.assertEqual(
            (by_name["Jumps"]["historical_start_x"],
             by_name["Jumps"]["header_candidate_x16"]),
            (0, 4192),
        )
        self.assertEqual(
            (by_name["Hill Climb"]["historical_start_x"],
             by_name["Hill Climb"]["header_candidate_x16"]),
            (0, 0),
        )
        self.assertTrue(all(not row["runtime_spawn_proven"]
                            for row in by_name.values()))

    def test_zoo_independent_native_candidate_still_cannot_be_promoted(self):
        source = next(row for row in self.evidence["observations"]
                      if row["rom"] == "usa-retail" and row["course_id"] == "course:02")
        self.assertEqual(source["status"], "partial")
        self.assertEqual(source["evidence_ref"],
                         "analysis/data/qa01-rf054-independently-rehashed-four-artifact-bundle-20261018.json")
        self.assertIn("92 differing-byte occurrences", source["coverage_note"])
        self.assertIn("0/45 USA events", source["coverage_note"])
        review = json.loads((ROOT / source["evidence_ref"]).read_text())
        self.assertEqual(review["schema"], "UR-QA01-INDEPENDENT-FOUR-ARCHIVE-RF054/1")
        self.assertEqual(len(review["artifacts"]), 4)
        self.assertTrue(review["byte_recomputed_checks"][
            "all_four_downloaded_zip_sha256_match_provider"])
        self.assertEqual(review["published_producer_difference_census_recalculated_from_captured_json_not_raw_wram"][
            "differing_byte_occurrences"], 92)
        self.assertFalse(review["published_producer_difference_census_recalculated_from_captured_json_not_raw_wram"][
            "recomputed_directly_from_raw_original_native_memory_bytes"])
        self.assertEqual(review["decision"]["accepted_usa_events"], 0)
        report = audit.build_census(self.catalog, self.evidence)
        row = next(x for x in report["entries"]
                   if x["rom"] == "usa-retail" and x["course_id"] == "course:02")
        self.assertEqual(row["status"], "partial")
        self.assertEqual(report["by_rom"]["usa-retail"], {"partial": 4, "unverified": 41})
        self.assertIn("paired original/native Zoom Zoo", report["limits"][2])

    def test_bowl_scored_original_native_candidate_remains_partial(self):
        witness = next(row for row in self.evidence["observations"]
                       if row["rom"] == "usa-retail"
                       and row["course_id"] == "course:03")
        self.assertEqual(witness["status"], "partial")
        self.assertEqual(witness["evidence_ref"],
                         "analysis/data/qa01-independently-rehashed-bowl-movie-three-guest-memory-20261018.json")
        self.assertIn("3365/3364", witness["coverage_note"])
        self.assertIn("0/45", witness["coverage_note"])
        new_review = json.loads((ROOT / witness["evidence_ref"]).read_text())
        self.assertEqual(new_review["schema"],
                         "UR-QA01-INDEPENDENT-ORIGINAL-MOVIE-FRESH-THREEWAY-BOWL-RAW/1")
        self.assertTrue(new_review["independently_recomputed_from_actual_downloaded_zip"][
            "all_48_movie_snes9x_native_wram_sram_images_retained"])
        self.assertEqual(new_review["adjudication"]["accepted_usa_events"], 0)
        self.assertTrue(new_review["adjudication"][
            "fresh_original_native_timing_gap_is_actual_and_unchanged"])
        report = audit.build_census(self.catalog, self.evidence)
        self.assertEqual(report["by_rom"]["usa-retail"],
                         {"partial": 4, "unverified": 41})
        self.assertEqual(report["status_counts"],
                         {"partial": 4, "unverified": 131})
        self.assertIn("paired original/native Bowl", report["limits"][3])
        # Source witness is part of main once PR #1119 lands. Only the
        # actual scored result, tested guest agreement and *negative*
        # complete-event status may support a census entry.
        # Preserve the prior scored-Stunt baseline checks even after the
        # canonical partial row advances to independently rehashed 2026 bytes.
        evidence = json.loads((
            ROOT / "analysis/data/bowl-original-baldosa-scored-stunt-candidate-20261009.json"
        ).read_text(encoding="utf-8"))
        self.assertEqual(evidence["schema"],
                         "UR-QA01-2014-BOWL-SCORED-STUNT-PAIRED-WITNESS/1")
        self.assertEqual(evidence["paired_fresh_guest"]["course_id"], "course:03")
        self.assertEqual(evidence["paired_fresh_guest"]["event_kind"], "stunt")
        self.assertEqual(evidence["original_movie_source"]["score"], 764)
        self.assertEqual(evidence["paired_fresh_guest"]["full_route_semantic_samples"], 28)
        self.assertTrue(evidence["paired_fresh_guest"]["stable_ppu_score_rows_exactly_equal"])
        self.assertTrue(evidence["paired_fresh_guest"]["full_route_all_semantic_samples_equal"])
        self.assertEqual(evidence["paired_fresh_guest"]["reference_terminal_relative"], 3365)
        self.assertEqual(evidence["paired_fresh_guest"]["native_terminal_relative"], 3364)
        self.assertFalse(evidence["comparison"]["paired_full_event_candidate"])
        self.assertEqual(evidence["release"]["qualified_complete_usa_courses"], 0)


    def test_switcher_completed_result_is_not_yet_an_admitted_event(self):
        # Genuine original/native evidence is preserved, but the release-QA
        # owner must reconcile official census counts before any promotion.
        source = json.loads((ROOT /
            "analysis/data/switcher-original-baldosa-paired-race-b-result-20261010.json"
        ).read_text(encoding="utf-8"))
        self.assertEqual(source["schema"],
                         "UR-QA01-ORIGINAL-BALDOSA-SWITCHER-RACE-B-RESULT/1")
        self.assertEqual(source["provenance"]["course_id"], "course:04")
        original = source["original_source"]
        self.assertEqual(original["original_movie_course_entry_frame"], 12327)
        self.assertEqual(original["original_movie_result_frame"], 17030)
        paired = source["independently_observed_replay"]
        self.assertEqual(paired["active_sample_count"], 28)
        self.assertTrue(paired["sampled_active_semantic_fields_equal"])
        self.assertEqual(paired["player_one_time"], "1:08.81")
        self.assertEqual(paired["reference_result_guest_relative_frame"], 4704)
        self.assertEqual(paired["native_result_guest_relative_frame"], 4702)
        self.assertFalse(paired["terminal_guest_relative_result_frame_matched"])
        self.assertFalse(paired["full_event_parity_admitted"])
        self.assertEqual(source["release"]["qa_credit"], 0)
        report = audit.build_census(self.catalog, self.evidence)
        recorded = next(x for x in report["entries"]
                        if x["rom"] == "usa-retail" and x["course_id"] == "course:04")
        self.assertEqual(recorded["status"], "unverified")
        self.assertEqual(report["by_rom"]["usa-retail"],
                         {"partial": 4, "unverified": 41})

    def test_dragster_native_only_evidence_does_not_pass_full_course(self):
        report = audit.build_census(self.catalog, self.evidence)
        row = report["entries"][0]
        self.assertEqual(row["status"], "partial")
        self.assertIn("finish", row["expected_events"])
        self.assertIn("lap", row["expected_events"])

    def test_complete_witness_requires_all_events_and_independent_source(self):
        events = {name: "reference_matched" for name in audit.RACE_EVENTS}
        good = dict(
            reference_core="pinned-snes9x",
            candidate_sha="a" * 40,
            rom_sha256="b" * 64,
            reference_run="snes9x-log",
            native_run="native-log",
            input_script="fixture.script",
            result_compared=True,
            fresh_process=True,
            event_observations=events,
        )
        self.assertTrue(audit.validated_witness(good, "race-a"))
        for missing in audit.RACE_EVENTS:
            altered = dict(good, event_observations=dict(events))
            del altered["event_observations"][missing]
            self.assertFalse(audit.validated_witness(altered, "race-a"), missing)
        for key, bad in (("reference_core", "unspecified"),
                         ("fresh_process", False),
                         ("result_compared", False),
                         ("native_run", "")):
            self.assertFalse(audit.validated_witness(dict(good, **{key: bad}), "race-a"))
        self.assertFalse(audit.validated_witness(good, "stunt"))

    def test_digest_malformed_and_wrong_edition_cannot_admit_pass(self):
        valid = {
            "reference_core": "pinned-snes9x",
            "candidate_sha": "a" * 40,
            "rom_sha256": audit.EXPECTED_ROM_SHA256["usa-retail"],
            "reference_run": "independent-original-run",
            "native_run": "candidate-native-run",
            "input_script": "observed-input.script",
            "result_compared": True,
            "fresh_process": True,
            "event_observations": {
                event: "reference_matched" for event in audit.RACE_EVENTS
            },
        }
        self.assertTrue(audit.validated_witness(valid, "race-a", rom="usa-retail"))
        self.assertFalse(audit.validated_witness(valid, "race-a", rom="europe-retail"))
        self.assertFalse(audit.validated_witness(valid, "race-a", rom="nonexistent"))
        for field, malformed in (
            ("candidate_sha", "!" * 40),
            ("candidate_sha", "G" * 40),
            ("candidate_sha", "A" * 40),
            ("candidate_sha", "a" * 39),
            ("candidate_sha", "a" * 41),
            ("candidate_sha", True),
            ("candidate_sha", None),
            ("rom_sha256", "z" * 64),
            ("rom_sha256", "F" * 64),
            ("rom_sha256", "a" * 63 + " "),
            ("rom_sha256", "a" * 65),
            ("rom_sha256", "a" * 63),
            ("rom_sha256", False),
            ("rom_sha256", None),
        ):
            self.assertFalse(
                audit.validated_witness(dict(valid, **{field: malformed}), "race-a"),
                (field, malformed),
            )
        self.assertFalse(audit.validated_witness(None, "race-a"))

        # Passing the direct report-shape check is insufficient: the source
        # register binds the digest to its declared cartridge edition.
        for region in audit.COMPARISON_ROMS:
            valid_region = dict(valid, rom_sha256=audit.EXPECTED_ROM_SHA256[region])
            row = dict(
                self.evidence["observations"][0],
                rom=region,
                status="passed",
                **valid_region,
            )
            report = audit.build_census(
                self.catalog, {"schema_version": 1, "observations": [row]}
            )
            self.assertEqual(report["status_counts"]["passed"], 1)
            for wrong_rom in audit.COMPARISON_ROMS:
                if wrong_rom == region:
                    continue
                forged = dict(row, rom_sha256=audit.EXPECTED_ROM_SHA256[wrong_rom])
                with self.assertRaisesRegex(ValueError, "lacks independent witness"):
                    audit.build_census(
                        self.catalog,
                        {"schema_version": 1, "observations": [forged]},
                    )

    def test_fake_pass_missing_runtime_evidence_is_rejected(self):
        bad = dict(self.evidence["observations"][0], status="passed")
        with self.assertRaisesRegex(ValueError, "lacks independent witness"):
            audit.build_census(self.catalog, {"schema_version": 1, "observations": [bad]})
        bad = dict(self.evidence["observations"][0], course_id="course:46")
        with self.assertRaisesRegex(ValueError, "unknown ROM"):
            audit.build_census(self.catalog, {"schema_version": 1, "observations": [bad]})

    def test_duplicate_rows_and_missing_course_fail_closed(self):
        duplicated = [self.evidence["observations"][0]] * 2
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit.build_census(self.catalog, {"schema_version": 1, "observations": duplicated})
        with self.assertRaisesRegex(ValueError, "45 canonical"):
            audit.validate_catalog({"courses": self.catalog["courses"][:-1]})
        altered = json.loads(json.dumps(self.catalog))
        altered["courses"][2]["resources"]["ids"].append(0x24)
        with self.assertRaisesRegex(ValueError, "checkpoint family"):
            audit.validate_catalog(altered)


if __name__ == "__main__":
    unittest.main()
