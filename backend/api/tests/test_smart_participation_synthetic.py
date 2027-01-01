import hashlib
import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from api.components.participation_intelligente.ml.synthetic.generator import (
    generate_attendance,
    generate_capacity,
    generate_organizer_insights,
    generate_qr_security,
)
from api.components.participation_intelligente.ml.synthetic.storage import write_experiment
from api.components.participation_intelligente.ml.synthetic.experiment import (
    _feature_frame, _structured_preprocessor,
)


class SyntheticGeneratorTests(SimpleTestCase):
    def test_numpy_feature_matrix_has_stable_numeric_then_categorical_columns(self):
        rows = [{"features": {"n1": 3, "n2": None, "category": "A"}, "label": 0},
                {"features": {"n1": 5, "n2": 2, "category": None}, "label": 1}]
        matrix = _feature_frame(rows, ["n1", "n2"], ["category"])
        self.assertEqual(matrix.shape, (2, 3))
        self.assertEqual(matrix[0, 0], 3.0)
        self.assertTrue(__import__("numpy").isnan(matrix[0, 1]))
        self.assertEqual(matrix[0, 2], "A")
        transformed = _structured_preprocessor(["n1", "n2"], ["category"]).fit_transform(matrix)
        self.assertEqual(transformed.shape[0], 2)
        self.assertEqual(rows[0]["label"], 0)
        self.assertNotIn(0, matrix)

    def test_numpy_feature_matrix_empty_rows_keeps_2d_schema(self):
        matrix = _feature_frame([], ["number"], ["category"])
        self.assertEqual(matrix.shape, (0, 2))

    def test_every_generator_is_reproducible_with_same_seed(self):
        calls = (
            (generate_attendance, {"seed": 77, "events": 4, "participants_per_event": 8}),
            (generate_capacity, {"seed": 78, "events": 12}),
            (generate_qr_security, {"seed": 79, "groups": 30}),
            (generate_organizer_insights, {"seed": 80, "events": 25}),
        )
        for generator, kwargs in calls:
            with self.subTest(generator=generator.__name__):
                self.assertEqual(generator(**kwargs), generator(**kwargs))

    def test_attendance_contract_and_unknown_is_not_absence(self):
        dataset = generate_attendance(seed=1, events=8, participants_per_event=12, unknown_rate=0.3)
        self.assertEqual(dataset["count"], 96)
        for row in dataset["rows"]:
            self.assertEqual(set(row["features"]), {
                "event_weekday", "event_month", "event_hour", "event_capacity", "event_city",
                "campaign_category", "has_campaign", "days_from_request_to_event", "prior_verified_attendances",
            })
            if row["label"] is None:
                self.assertEqual(row["outcome"], "unknown")
                self.assertIsNone(row["label_at"])
            else:
                self.assertIn(row["label"], (0, 1))
                self.assertGreater(row["label_at"], row["event_at"])
            self.assertLess(row["features_captured_at"], row["event_at"])

    def test_capacity_contract_has_verified_count_target_not_acceptance_target(self):
        dataset = generate_capacity(seed=2, events=35)
        for row in dataset["rows"]:
            self.assertEqual(set(row["features"]), {
                "weekday", "month", "hour", "capacity", "accepted_at_close", "city", "has_campaign",
            })
            self.assertEqual(row["target_kind"], "verified_presence_count")
            self.assertGreaterEqual(row["target"], 0)
            self.assertLessEqual(row["target"], row["features"]["accepted_at_close"])
            self.assertGreater(row["closed_at"], row["event_at"])

    def test_qr_contract_has_no_fraud_ground_truth(self):
        dataset = generate_qr_security(seed=3, groups=50)
        for row in dataset["rows"]:
            self.assertEqual(set(row["features"]), {
                "attempts", "failed_attempts", "successes", "distinct_qr_fingerprints",
                "repeated_fingerprint_attempts", "distinct_targets", "active_minutes", "has_event_target",
            })
            self.assertIsNone(row["human_review_label"])
            self.assertNotIn("fraud", row)
            self.assertEqual(row["features"]["attempts"], row["features"]["successes"] + row["features"]["failed_attempts"])

    def test_insights_contract_matches_clustering_features(self):
        dataset = generate_organizer_insights(seed=4, events=24)
        for row in dataset["rows"]:
            self.assertEqual(set(row["features"]), {
                "weekday", "month", "hour", "capacity", "accepted_real", "has_campaign", "city",
            })
            self.assertGreaterEqual(row["features"]["accepted_real"], 0)
            self.assertLessEqual(row["features"]["accepted_real"], row["features"]["capacity"])

    def test_synthetic_rows_have_no_real_personal_data(self):
        datasets = [generate_attendance(seed=9, events=1, participants_per_event=1),
                    generate_capacity(seed=10, events=1), generate_qr_security(seed=11, groups=1),
                    generate_organizer_insights(seed=12, events=1)]
        forbidden = {"email", "first_name", "last_name", "phone", "telephone", "cin", "address", "nom", "prenom"}
        for dataset in datasets:
            self.assertEqual(dataset["origin"], "synthetic")
            for row in dataset["rows"]:
                self.assertFalse(forbidden.intersection(row))
                self.assertFalse(forbidden.intersection(row.get("features", {})))

    def test_manifest_hashes_and_isolated_files(self):
        datasets = {
            "attendance": generate_attendance(seed=20, events=2, participants_per_event=2),
            "capacity": generate_capacity(seed=21, events=3),
            "qr_security": generate_qr_security(seed=22, groups=4),
            "organizer_insights": generate_organizer_insights(seed=23, events=5),
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "run-test"
            manifest = write_experiment(output, datasets, seed=20, parameters={"test": True})
            self.assertEqual(manifest["origin"], "synthetic")
            self.assertEqual(set(path.name for path in root.iterdir()), {"run-test"})
            for filename, info in manifest["files"].items():
                payload = (output / filename).read_bytes()
                self.assertEqual(hashlib.sha256(payload).hexdigest(), info["sha256"])
                rows = [json.loads(line) for line in payload.decode("utf-8").splitlines()]
                self.assertEqual(len(rows), info["records"])
                self.assertTrue(all(row["synthetic"] for row in rows))
            with self.assertRaises(FileExistsError):
                write_experiment(output, datasets, seed=20, parameters={})

    def test_writer_refuses_non_run_directory_and_partial_dataset_set(self):
        data = {"attendance": generate_attendance(seed=1, events=1, participants_per_event=1)}
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                write_experiment(Path(temp) / "real", data, seed=1, parameters={})
            with self.assertRaises(ValueError):
                write_experiment(Path(temp) / "run-invalid", data, seed=1, parameters={})

