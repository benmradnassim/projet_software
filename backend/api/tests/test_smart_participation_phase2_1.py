import hashlib
import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from api.components.participation_intelligente.ml.synthetic.phase2_1 import (
    SEEDS,
    _aggregate_metrics,
    _metrics_attendance,
    _metrics_capacity,
    _metrics_insights,
    _metrics_qr,
    _split,
    generate,
    run_phase21,
)


class Phase21Tests(SimpleTestCase):
    def test_five_seeds_are_fixed_and_generator_is_reproducible(self):
        self.assertEqual(len(SEEDS), 5)
        self.assertEqual(generate(SEEDS[0]), generate(SEEDS[0]))

    def test_data_contracts_keep_unknown_separate_and_do_not_encode_fraud(self):
        datasets = generate(SEEDS[0])
        self.assertEqual(set(datasets), {
            "attendance", "capacity", "qr_security", "organizer_insights"
        })
        attendance = datasets["attendance"]
        self.assertTrue(any(row["label"] is None for row in attendance))
        self.assertTrue(all(row["label"] in (None, 0, 1) for row in attendance))
        self.assertTrue(all(row["synthetic"] is True for rows in datasets.values() for row in rows))
        self.assertTrue(all("fraud" not in row for row in datasets["qr_security"]))
        forbidden = {"email", "phone", "telephone", "cin", "address", "first_name", "last_name"}
        for rows in datasets.values():
            for row in rows:
                self.assertFalse(forbidden.intersection(row))
                self.assertFalse(forbidden.intersection(row["features"]))

    def test_temporal_partitions_are_disjoint_by_group(self):
        rows = generate(SEEDS[0])["capacity"]
        train, validation, test = _split(rows, "event_group", "event_at")
        groups = [{row["event_group"] for row in part} for part in (train, validation, test)]
        self.assertFalse(groups[0] & groups[1])
        self.assertFalse(groups[0] & groups[2])
        self.assertFalse(groups[1] & groups[2])
        self.assertLess(max(row["event_at"] for row in train), min(row["event_at"] for row in validation))
        self.assertLess(max(row["event_at"] for row in validation), min(row["event_at"] for row in test))

    def test_four_pipelines_execute_and_report_valid_partitions(self):
        datasets = generate(SEEDS[0])
        outputs = (
            _metrics_attendance(datasets["attendance"]),
            _metrics_capacity(datasets["capacity"]),
            _metrics_qr(datasets["qr_security"]),
            _metrics_insights(datasets["organizer_insights"]),
        )
        for result in outputs:
            self.assertEqual(set(result["partitions"]), {"train", "validation", "test"})
            self.assertTrue(all(part["rows"] > 0 for part in result["partitions"].values()))
        self.assertEqual(set(outputs[0]["models"]), {
            "LogisticRegression", "RandomForestClassifier", "HistGradientBoostingClassifier"
        })
        self.assertEqual(set(outputs[1]["models"]), {"PoissonRegressor", "RandomForestRegressor"})
        self.assertIn("IsolationForest", outputs[2]["models"])
        self.assertIn("LocalOutlierFactor_novelty", outputs[2]["models"])
        self.assertIn("chosen_k_validation", outputs[3])
        self.assertIn("baseline_fixed_k3", outputs[3])
        self.assertTrue(outputs[2]["scenario_labels_are_synthetic_not_fraud"])

    def test_aggregates_keep_per_seed_values_and_population_standard_deviation(self):
        runs = [
            {"models": {"PoissonRegressor": {"mae": 2.0}}},
            {"models": {"PoissonRegressor": {"mae": 4.0}}},
        ]
        aggregate = _aggregate_metrics("capacity", runs)
        self.assertEqual(aggregate["PoissonRegressor.mae"]["mean"], 3.0)
        self.assertEqual(aggregate["PoissonRegressor.mae"]["std_population"], 1.0)
        self.assertEqual(aggregate["PoissonRegressor.mae"]["per_seed"], [2.0, 4.0])
        insights = _aggregate_metrics("organizer_insights", [{
            "test_silhouette": 0.42,
            "baseline_fixed_k3": {"test_silhouette": 0.31},
        }])
        self.assertEqual(insights["test_silhouette"]["mean"], 0.42)
        self.assertEqual(insights["baseline_fixed_k3.test_silhouette"]["mean"], 0.31)

    def test_runner_persists_all_four_models_and_hashes_in_isolated_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve() / "smart_participation"
            run_id = "run-phase21-test"
            output, manifest = run_phase21(root, run_id, seeds=(SEEDS[0],))
            self.assertEqual(output, root / "experimental" / "synthetic" / "phase2_1" / run_id)
            self.assertEqual(manifest["origin"], "synthetic")
            self.assertFalse(manifest["activation_allowed"])
            self.assertEqual(len(manifest["artifacts"]), 4)
            for artifacts in manifest["artifacts"].values():
                self.assertEqual(len(artifacts), 1)
                artifact_path = output / artifacts[0]["file"]
                self.assertEqual(hashlib.sha256(artifact_path.read_bytes()).hexdigest(), artifacts[0]["sha256"])
            for model_name in ("attendance", "capacity", "qr_security", "organizer_insights"):
                model_manifest = json.loads((output / "manifests" / f"{model_name}.json").read_text(encoding="utf-8"))
                self.assertFalse(model_manifest["activation_allowed"])
                self.assertEqual(model_manifest["origin"], "synthetic")
            self.assertTrue((output / "aggregate_report.json").is_file())
            with self.assertRaises(FileExistsError):
                run_phase21(root, run_id, seeds=(SEEDS[0],))
            self.assertTrue((output / "manifest.json").is_file())
