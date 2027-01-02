import hashlib
import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from api.components.participation_intelligente.ml.synthetic.phase2_2 import (
    SEEDS,
    _aggregate,
    _attendance_cold_split,
    generate,
    run_phase22,
)


class Phase22Tests(SimpleTestCase):
    def test_generator_is_reproducible_and_preserves_unknown_attendance(self):
        first = generate(SEEDS[0])
        self.assertEqual(first, generate(SEEDS[0]))
        self.assertTrue(any(row["label"] is None for row in first["attendance"]))
        self.assertTrue(all(row["label"] in (None, 0, 1) for row in first["attendance"]))
        self.assertTrue(all(row["synthetic"] is True for rows in first.values() for row in rows))

    def test_cold_start_partitions_have_future_events_and_unknown_citizens(self):
        known = [row for row in generate(SEEDS[0])["attendance"] if row["label"] in (0, 1)]
        train, validation, test = _attendance_cold_split(known)
        for left, right in ((train, validation), (train, test), (validation, test)):
            self.assertFalse({row["citizen_group"] for row in left} & {row["citizen_group"] for row in right})
            self.assertFalse({row["event_group"] for row in left} & {row["event_group"] for row in right})
        self.assertLess(max(row["event_order"] for row in train), min(row["event_order"] for row in validation))
        self.assertLess(max(row["event_order"] for row in validation), min(row["event_order"] for row in test))
        for row in train + validation + test:
            self.assertNotIn("citizen_group", row["features"])
            if row["citizen_cohort"] != "train":
                self.assertEqual(row["features"]["prior_verified_attendances"], 0)

    def test_capacity_snapshot_is_at_registration_close_before_event(self):
        for row in generate(SEEDS[1])["capacity"]:
            self.assertEqual(row["prediction_as_of"], row["registration_closed_at"])
            self.assertLess(row["registration_closed_at"], row["event_at"])
            self.assertLessEqual(row["features"]["accepted_at_close"], row["features"]["capacity"])
            self.assertEqual(row["target_kind"], "verified_presence_count")
            self.assertLessEqual(row["target"], row["features"]["accepted_at_close"])

    def test_qr_observation_window_and_labels_are_synthetic_behavior_only(self):
        for row in generate(SEEDS[2])["qr_security"]:
            self.assertEqual(row["as_of"], row["window_end"])
            self.assertLess(row["window_start"], row["window_end"])
            self.assertEqual(row["synthetic_behavior_class"],
                             "unusual_pattern" if row["scenario"] in {"unusual_pattern", "overlap_pattern"}
                             else "expected_or_technical")
            self.assertNotIn("fraud", row)
            self.assertNotIn("synthetic_actor_group", row["features"])

    def test_organizer_pre_event_and_retrospective_schemas_are_separate(self):
        for row in generate(SEEDS[3])["organizer_insights"]:
            pre = row["features_pre_event"]
            retrospective = row["features_retrospective"]
            self.assertNotIn("accepted_real", pre)
            self.assertNotIn("participation_rate", pre)
            self.assertIn("accepted_real", retrospective)
            self.assertIn("participation_rate", retrospective)
            self.assertNotIn("latent_profile", pre)
            self.assertNotIn("latent_profile", retrospective)

    def test_aggregator_records_population_and_sample_standard_deviation(self):
        result = _aggregate([1.0, 2.0, 3.0])
        self.assertEqual(result["mean"], 2.0)
        self.assertAlmostEqual(result["std_population"], (2 / 3) ** 0.5)
        self.assertEqual(result["std_sample"], 1.0)

    def test_runner_isolated_and_hashes_reloaded_artifacts_and_detached_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve() / "smart_participation"
            run_id = "run-phase22-test"
            output, manifest = run_phase22(root, run_id, seeds=(SEEDS[0],))
            self.assertEqual(output, root / "experimental" / "synthetic" / "phase2_2" / run_id)
            self.assertEqual(manifest["origin"], "synthetic")
            self.assertFalse(manifest["activation_allowed"])
            self.assertEqual(manifest["seeds"], [SEEDS[0]])
            self.assertIn("python", manifest["runtime"])
            self.assertIn("numpy", manifest["runtime"])
            self.assertIn("scikit_learn", manifest["runtime"])
            self.assertIn("generator", manifest["parameters"])
            self.assertIn("model_hyperparameters", manifest["parameters"])
            self.assertEqual(manifest["parameters"]["generator"]["qr_security"]["window_minutes"], 30)
            self.assertIn("phase2_2.py", " ".join(manifest["source_sha256"]))
            self.assertIn("run_smart_participation_phase2_2.py", " ".join(manifest["source_sha256"]))
            self.assertIn("test_smart_participation_phase2_2.py", " ".join(manifest["source_sha256"]))
            self.assertTrue(all(item["artifact_reloaded_before_scoring"]
                                for item in manifest["results"]["attendance"]["runs"][0]["protocols"].values()))
            self.assertTrue(all(item["artifact_reloaded_before_scoring"]
                                for item in manifest["results"]["capacity"]["runs"][0]["models"].values()))
            self.assertTrue(all(item["artifact_reloaded_before_scoring"]
                                for item in manifest["results"]["organizer_insights"]["runs"][0]["tracks"].values()))
            self.assertTrue(manifest["results"]["qr_security"]["runs"][0]["models"]["IsolationForest"]["artifact_reloaded_before_scoring"])
            for entries in manifest["results"].values():
                self.assertEqual(len(entries["runs"]), 1)
            for file_name, expected_hash in manifest["file_sha256"].items():
                self.assertEqual(hashlib.sha256((output / file_name).read_bytes()).hexdigest(), expected_hash)
            detached = (output / "manifest.sha256").read_text(encoding="ascii").split()[0]
            self.assertEqual(detached, hashlib.sha256((output / "manifest.json").read_bytes()).hexdigest())
            report = json.loads((output / "aggregate_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["results"], manifest["results"])
            self.assertEqual(set(path.name for path in (root / "experimental" / "synthetic" / "phase2_2").iterdir()),
                             {run_id})
            with self.assertRaises(FileExistsError):
                run_phase22(root, run_id, seeds=(SEEDS[0],))

