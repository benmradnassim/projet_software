import hashlib
import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from api.components.participation_intelligente.ml.synthetic.phase3_9.phase3_9 import (
    SEEDS, _aggregate, _enrich_scenarios, run_phase39,
)


class Phase39Tests(SimpleTestCase):
    def test_scenario_enrichment_is_reproducible_and_keeps_unknown_labels(self):
        first, counts = _enrich_scenarios(SEEDS[0])
        second, counts2 = _enrich_scenarios(SEEDS[0])
        self.assertEqual(first, second)
        self.assertEqual(counts, counts2)
        self.assertTrue(any(row["label"] is None for row in first["attendance"]))
        self.assertTrue({"low_participation", "high_participation", "incomplete_history"} <= set(counts["attendance"]))
        self.assertTrue({"near_saturation", "low_registration", "temporal_downturn"} <= set(counts["capacity"]))
        self.assertIn("boundary_ambiguous", counts["qr_security"])
        self.assertIn("out_of_window_excluded", counts["qr_security"])

    def test_capacity_snapshot_and_targets_remain_coherent(self):
        data, _ = _enrich_scenarios(SEEDS[1])
        for row in data["capacity"]:
            self.assertLess(row["registration_closed_at"], row["event_at"])
            self.assertLessEqual(row["features"]["accepted_at_close"], row["features"]["capacity"])
            self.assertLessEqual(row["target"], row["features"]["accepted_at_close"])
            self.assertEqual(row["target_kind"], "verified_presence_count")

    def test_qr_ambiguous_and_outside_window_data_never_become_features_or_fraud(self):
        data, _ = _enrich_scenarios(SEEDS[2])
        for row in data["qr_security"]:
            self.assertNotIn("observation_quality", row["features"])
            self.assertNotIn("fraud", row)
            if row["observation_quality"] == "out_of_window_excluded":
                self.assertGreater(row["excluded_out_of_window_attempts"], 0)

    def test_organizer_schema_separates_pre_event_and_retrospective_features(self):
        data, _ = _enrich_scenarios(SEEDS[3])
        for row in data["organizer_insights"]:
            self.assertNotIn("accepted_real", row["features_pre_event"])
            self.assertNotIn("participation_rate", row["features_pre_event"])
            self.assertIn("accepted_real", row["features_retrospective"])

    def test_aggregate_handles_empty_metric_sets(self):
        self.assertEqual(_aggregate([])["mean"], None)

    def test_runner_writes_only_new_synthetic_run_with_verified_hashes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve() / "smart_participation"
            output, manifest = run_phase39(root, "run-phase39-test", seeds=(SEEDS[0],))
            self.assertEqual(output, root / "experimental" / "synthetic" / "phase3_9" / "run-phase39-test")
            self.assertFalse(manifest["activation_allowed"])
            qr_metrics = manifest["results"]["qr_security"][0]["metrics"]["IsolationForest"]
            self.assertTrue(qr_metrics["actor_groups_disjoint"])
            self.assertTrue(qr_metrics["chronological_partitions"])
            self.assertIn("attendance.temporal_future_events.LogisticRegression.test.constant_prevalence_brier_baseline",
                          manifest["aggregates"])
            for name, digest in manifest["file_sha256"].items():
                self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), digest)
            detached = (output / "manifest.sha256").read_text(encoding="ascii").split()[0]
            self.assertEqual(detached, hashlib.sha256((output / "manifest.json").read_bytes()).hexdigest())
            report = json.loads((output / "aggregate_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["results"], manifest["results"])
            with self.assertRaises(FileExistsError):
                run_phase39(root, "run-phase39-test", seeds=(SEEDS[0],))

