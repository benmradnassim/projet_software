import hashlib
import json
import tempfile
from datetime import datetime
from pathlib import Path

from django.test import SimpleTestCase

from api.components.participation_intelligente.ml.synthetic.phase4_dataset import (
    generate_seed,
    run_phase4_dataset,
)


class Phase4SyntheticDatasetTests(SimpleTestCase):
    @staticmethod
    def small_run(seed=20270401):
        return generate_seed(
            seed, event_count=30, attendance_event_count=12,
            participants_per_event=8, qr_group_count=60, organizer_count=12,
        )

    def test_seed_is_reproducible_and_keeps_unknown_attendance_unknown(self):
        first, _ = self.small_run()
        second, _ = self.small_run()
        self.assertEqual(first, second)
        attendance = first["attendance"]
        self.assertTrue(any(row["label"] is None for row in attendance))
        self.assertTrue(any(row["label"] == 0 for row in attendance))
        self.assertTrue(any(row["label"] == 1 for row in attendance))
        self.assertTrue(all(row["origin"] == "synthetic" for rows in first.values() for row in rows))
        self.assertTrue(all(row["label"] is None or row["label"] in (0, 1) for row in attendance))

    def test_temporal_relations_and_capacity_outcomes_are_coherent(self):
        datasets, _ = self.small_run()
        for row in datasets["attendance"]:
            event_at = datetime.fromisoformat(row["event_at"].replace("Z", "+00:00"))
            request_at = datetime.fromisoformat(row["request_at"].replace("Z", "+00:00"))
            accepted_at = datetime.fromisoformat(row["accepted_at"].replace("Z", "+00:00"))
            self.assertLess(request_at, accepted_at)
            self.assertLess(accepted_at, event_at)
            self.assertLessEqual(datetime.fromisoformat(row["features_captured_at"].replace("Z", "+00:00")), event_at)
        for row in datasets["capacity"]:
            self.assertLess(row["registration_closed_at"], row["event_at"])
            self.assertGreater(row["attendance_closed_at"], row["event_at"])
            self.assertEqual(row["target"], row["verified_presence_count"])
            self.assertLessEqual(row["target"], row["accepted_count_at_close"])
            self.assertGreaterEqual(row["unknown_result_count"], 0)
            self.assertLessEqual(
                row["verified_presence_count"] + row["explicit_absence_count"] + row["unknown_result_count"],
                row["accepted_count_at_close"],
            )
            self.assertLessEqual(row["target"], row["features"]["capacity"])
            if row["stress_test_only"]:
                self.assertEqual(row["partition"], "test")
                self.assertGreater(row["accepted_count_at_close"], row["features"]["capacity"])

    def test_entity_partitions_are_disjoint_and_relationships_remain_linked(self):
        datasets, summary = self.small_run()
        disjoint = summary["partitions"]["entity_disjointness"]
        self.assertTrue(all(disjoint.values()))
        for left, right in (("train", "validation"), ("train", "test"), ("validation", "test")):
            for key in ("citizen_id",):
                self.assertFalse(
                    {row[key] for row in datasets["attendance"] if row["partition"] == left}
                    & {row[key] for row in datasets["attendance"] if row["partition"] == right}
                )
            self.assertFalse(
                {row["synthetic_actor_group"] for row in datasets["qr_security"] if row["partition"] == left}
                & {row["synthetic_actor_group"] for row in datasets["qr_security"] if row["partition"] == right}
            )
        participation_ids = {row["participation_id"] for row in datasets["attendance"]}
        for row in datasets["qr_security"]:
            self.assertTrue(set(row["linked_participation_ids"]).issubset(participation_ids))
            self.assertNotIn("qr_code", row)
            self.assertNotIn("raw_qr", row)
            if row["scenario"] == "outside_window":
                self.assertGreater(row["excluded_out_of_window_attempts"], 0)
                self.assertEqual(row["features"]["attempts"], 0)
        self.assertTrue(all(row["event_group"].startswith("syn-") for row in datasets["capacity"]))

    def test_organizer_pre_event_and_retrospective_schemas_are_separate(self):
        datasets, _ = self.small_run()
        pre = datasets["organizer_insights_pre_event"]
        retro = datasets["organizer_insights_retrospective"]
        self.assertEqual({row["event_id"] for row in pre}, {row["event_id"] for row in retro})
        self.assertTrue(all("outcomes" not in row and row["outcome_fields_present"] is False for row in pre))
        self.assertTrue(all("outcomes" in row and row["availability"].startswith("retrospective") for row in retro))
        self.assertTrue(all("accepted_at_close" not in row["features"] for row in pre))

    def test_writer_is_isolated_and_records_hashes_and_detached_manifest_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            output, manifest = run_phase4_dataset(
                temporary, "run-test-phase4", seeds=(20270401,), event_count=30,
                attendance_event_count=12, participants_per_event=8,
                qr_group_count=60, organizer_count=12,
            )
            self.assertTrue(output.is_relative_to(Path(temporary).resolve()))
            self.assertEqual(manifest["origin"], "synthetic")
            self.assertFalse(manifest["training_performed"])
            self.assertFalse(manifest["application_activation_performed"])
            digest = hashlib.sha256((output / "manifest.json").read_bytes()).hexdigest()
            self.assertEqual((output / "manifest.sha256").read_text(encoding="ascii").split()[0], digest)
            for filename, details in manifest["file_sha256"].items():
                file_path = output / filename
                self.assertEqual(hashlib.sha256(file_path.read_bytes()).hexdigest(), details["sha256"])
                if filename.endswith(".jsonl"):
                    records = [json.loads(line) for line in file_path.read_text(encoding="utf-8").splitlines()]
                    self.assertEqual(len(records), details["records"])
            with self.assertRaises(FileExistsError):
                run_phase4_dataset(
                    temporary, "run-test-phase4", seeds=(20270401,), event_count=30,
                    attendance_event_count=12, participants_per_event=8,
                    qr_group_count=60, organizer_count=12,
                )
