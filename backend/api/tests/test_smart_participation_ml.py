import hashlib
import json
from io import StringIO
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from api.components.evenement.models import Evenement
from api.components.provenance import DataProvenance
from api.components.participation_intelligente.ml import attendance, capacity, organizer_insights, qr_security
from api.components.participation_intelligente.ml.common import load_signed_artifact, save_signed_artifact
from api.components.participation_intelligente.models import (
    EventAttendanceClosure,
    EventRegistrationClosure,
    QRObservationGroup,
    QRObservationGroupReview,
    QRValidationAttempt,
)


User = get_user_model()


class SmartParticipationPipelineGateTests(TestCase):
    def test_attendance_dataset_uses_explicit_closed_outcomes_only(self):
        dataset = attendance.extract_dataset()
        self.assertEqual(dataset["samples"], [])
        estimator, report = attendance.evaluate_and_train(dataset)
        self.assertIsNone(estimator)
        self.assertFalse(report["validated"])
        self.assertIn("100 labels", report["reason"])

    def test_capacity_needs_closed_resolved_events_and_does_not_substitute_acceptances(self):
        samples = capacity.extract_dataset()
        self.assertEqual(samples, [])
        estimator, report = capacity.evaluate_and_train(samples)
        self.assertIsNone(estimator)
        self.assertFalse(report["validated"])
        self.assertIn("événements clôturés", report["reason"])

    def test_qr_pipeline_excludes_unknown_and_demo_provenance(self):
        unknown = QRValidationAttempt.objects.create(
            scanner=None, scanner_is_demo=None, participant_is_demo=None,
            target_type=QRValidationAttempt.TargetType.UNKNOWN, qr_fingerprint="f" * 64,
            succeeded=False, reason=QRValidationAttempt.Reason.MALFORMED,
        )
        dataset = qr_security.extract_dataset()
        self.assertEqual(dataset["attempts"], 0)
        self.assertEqual(dataset["groups"], 0)
        self.assertEqual(unknown.scanner_is_demo, None)
        candidate, report = qr_security.fit_candidate(dataset)
        self.assertIsNone(candidate)
        self.assertFalse(report["validated"])

    def test_insights_report_is_descriptive_and_clustering_waits_for_events(self):
        samples = organizer_insights.extract_dataset()
        report = organizer_insights.descriptive_report(samples)
        self.assertEqual(report["kind"], "descriptive_only")
        self.assertFalse(report["predictions_available"])
        estimator, evaluation = organizer_insights.evaluate_and_train(samples)
        self.assertIsNone(estimator)
        self.assertFalse(evaluation["validated"])

    def test_artifact_must_be_validated_and_signed_before_loading(self):
        from sklearn.dummy import DummyRegressor

        tiny_model = DummyRegressor(strategy="constant", constant=1).fit([[0]], [1])

        with tempfile.TemporaryDirectory() as folder:
            with patch("api.components.participation_intelligente.ml.common.ARTIFACT_DIR", Path(folder)):
                with self.assertRaises(ValueError):
                    save_signed_artifact("capacity", tiny_model, {"validated": False, "evaluation": {}})
                metadata = {"validated": True, "evaluation": {"mae": 0.1}, "version": "test"}
                save_signed_artifact("capacity", tiny_model, metadata)
                model, state = load_signed_artifact("capacity")
                self.assertTrue(state["active"])
                self.assertEqual(model.predict([[0]]).tolist(), [1.0])
                manifest_path = Path(folder) / "capacity.json"
                manifest = manifest_path.read_text(encoding="utf-8").replace('"validated": true', '"validated": false')
                manifest_path.write_text(manifest, encoding="utf-8")
                rejected, state = load_signed_artifact("capacity")
                self.assertIsNone(rejected)
                self.assertFalse(state["active"])


class SmartParticipationExperimentCommandTests(TestCase):
    def test_real_command_exports_only_isolated_experimental_outputs(self):
        from sklearn.dummy import DummyRegressor

        candidate = DummyRegressor(strategy="constant", constant=1).fit([[0]], [1])
        attendance_data = {"samples": [], "summary": {"labeled": 0}}
        qr_data = {"samples": [], "attempts": 0, "groups": 0, "reviewed_groups": 0}

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "experimental" / "real"
            production_dir = Path(folder) / "production"
            with (
                patch("api.management.commands.train_smart_participation.EXPERIMENTAL_ROOT", root),
                patch("api.components.participation_intelligente.ml.common.ARTIFACT_DIR", production_dir),
                patch.object(attendance, "extract_dataset", return_value=attendance_data),
                patch.object(attendance, "evaluate_and_train", return_value=(candidate, {"validated": False, "reason": "test candidate only"})),
                patch.object(capacity, "extract_dataset", return_value=[]),
                patch.object(capacity, "evaluate_and_train", return_value=(None, {"validated": False, "reason": "insufficient"})),
                patch.object(qr_security, "extract_dataset", return_value=qr_data),
                patch.object(qr_security, "fit_candidate", return_value=(None, {"validated": False, "reason": "insufficient"})),
                patch.object(organizer_insights, "extract_dataset", return_value=[]),
                patch.object(organizer_insights, "evaluate_and_train", return_value=(None, {"validated": False, "reason": "insufficient"})),
                patch.object(organizer_insights, "extract_retrospective_dataset", return_value=[]),
            ):
                command_output = StringIO()
                call_command("train_smart_participation", stdout=command_output, verbosity=0)

            run_dirs = list(root.iterdir())
            self.assertEqual(len(run_dirs), 1)
            run_dir = run_dirs[0]
            manifest_path = run_dir / "manifest.json"
            manifest_bytes = manifest_path.read_bytes()
            manifest = json.loads(manifest_bytes)
            self.assertTrue(manifest["training_performed"])
            self.assertFalse(manifest["activation_performed"])
            self.assertFalse(manifest["artifacts_installed_in_application"])
            self.assertIn("attendance", manifest["candidate_artifacts"])
            self.assertFalse(manifest["candidate_artifacts"]["attendance"]["validated"])
            self.assertTrue((run_dir / "attendance.joblib").is_file())
            self.assertEqual(
                (run_dir / "manifest.sha256").read_text(encoding="ascii").strip(),
                hashlib.sha256(manifest_bytes).hexdigest(),
            )
            self.assertEqual(manifest["datasets"]["attendance"]["rows"], 0)
            self.assertFalse(production_dir.exists())


class SmartParticipationApiTests(TestCase):
    def setUp(self):
        self.organizer = User.objects.create_real_user(email="smart-orga@example.test", password="TestPass123!", role="organisateur")
        self.citizen = User.objects.create_real_user(email="smart-citizen@example.test", password="TestPass123!", role="citoyen")
        self.other = User.objects.create_real_user(email="smart-other@example.test", password="TestPass123!", role="organisateur")
        self.event = Evenement.objects.create(organisateur=self.organizer, titre="Événement IA test",
                                              date_evenement=timezone.now() + timedelta(days=10),
                                              lieu="Tunis", ville="Tunis", capacite=20)
        self.client = APIClient()

    def test_overview_requires_organizer_and_is_scoped(self):
        from api.components.participation_evenement.models import DemandeParticipationEvenement as Participation

        Participation.objects.create(
            utilisateur=self.citizen,
            evenement=self.event,
            statut=Participation.Statut.ACCEPTEE,
        )
        self.client.force_authenticate(self.citizen)
        self.assertEqual(self.client.get("/api/participation-intelligente/ml/").status_code, 403)
        self.client.force_authenticate(self.organizer)
        response = self.client.get("/api/participation-intelligente/ml/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["scope"], "organizer_owned_events")
        self.assertEqual(response.data["organizer_metrics"]["events"], 1)
        self.assertEqual(len(response.data["events"]), 1)
        self.assertEqual(response.data["events"][0]["accepted_real_participations"], 1)
        self.assertEqual(response.data["events"][0]["title"], self.event.titre)
        self.assertFalse(response.data["modules"]["attendance"]["active"])

    def test_real_organizer_overview_is_owner_scoped_and_excludes_demo_and_unknown(self):
        from api.components.participation_evenement.models import DemandeParticipationEvenement as Participation

        real_participant = User.objects.create_real_user(
            email="smart-real-participant@example.test", password="TestPass123!", role="citoyen"
        )
        demo_participant = User.objects.create_demo_user(
            email="smart-demo-participant@example.test", password="TestPass123!", role="citoyen"
        )
        unknown_participant = User.objects.create_user(
            email="smart-unknown-participant@example.test", password="TestPass123!", role="citoyen"
        )
        Participation.objects.create(
            utilisateur=real_participant, evenement=self.event, statut=Participation.Statut.ACCEPTEE
        )
        demo_row = Participation.objects.create(
            utilisateur=demo_participant, evenement=self.event, statut=Participation.Statut.ACCEPTEE
        )
        unknown_row = Participation.objects.create(
            utilisateur=unknown_participant, evenement=self.event, statut=Participation.Statut.ACCEPTEE
        )
        self.assertEqual(demo_row.data_provenance, DataProvenance.DEMO)
        self.assertEqual(unknown_row.data_provenance, DataProvenance.UNKNOWN)

        excluded_demo_event = Evenement.objects.create(
            organisateur=self.organizer, titre="Événement démo privé",
            date_evenement=timezone.now() + timedelta(days=11), lieu="Tunis", ville="Tunis", capacite=10,
            data_provenance=DataProvenance.DEMO,
        )
        excluded_unknown_event = Evenement.objects.create(
            organisateur=self.organizer, titre="Événement ancien inconnu",
            date_evenement=timezone.now() + timedelta(days=12), lieu="Tunis", ville="Tunis", capacite=10,
            data_provenance=DataProvenance.UNKNOWN,
        )
        response = self.client.force_authenticate(self.organizer) or self.client.get(
            "/api/participation-intelligente/ml/"
        )
        if response is None:
            response = self.client.get("/api/participation-intelligente/ml/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["scope"], "organizer_owned_events")
        self.assertEqual(response.data["organizer_metrics"]["events"], 1)
        self.assertEqual(len(response.data["events"]), 1)
        self.assertEqual(response.data["events"][0]["accepted_real_participations"], 1)
        self.assertEqual(response.data["events"][0]["title"], self.event.titre)
        self.assertEqual(response.data["organizer_metrics"]["accepted_real_participations"], 1)
        self.assertEqual(response.data["organizer_metrics"]["unknown_results"], 1)
        self.assertFalse(response.data["organizer_metrics"]["predictions_available"])
        self.assertEqual(
            set(response.data["modules"]),
            {"attendance", "capacity", "qr_security", "organizer_insights"},
        )
        for module in response.data["modules"].values():
            self.assertFalse(module["active"])
            self.assertFalse(module["training_performed"])
            self.assertIn(module["state"], {"awaiting_real_data", "real_model_not_validated"})
        self.assertEqual(response.data["modules"]["qr_security"]["counts"]["attempts"], 0)
        serialized = str(response.data)
        self.assertNotIn("Événement démo privé", serialized)
        self.assertNotIn("Événement ancien inconnu", serialized)
        self.assertNotIn("smart-demo-participant@example.test", serialized)
        self.assertNotIn("synthetic", serialized.lower())

    def test_demo_organizer_cannot_read_real_overview_endpoint(self):
        demo_organizer = User.objects.create_demo_user(
            email="smart-demo-organizer@example.test", password="TestPass123!", role="organisateur"
        )
        demo_event = Evenement.objects.create(
            organisateur=demo_organizer, titre="Événement de démonstration",
            date_evenement=timezone.now() + timedelta(days=5), lieu="Tunis", ville="Tunis", capacite=10,
        )
        self.client.force_authenticate(demo_organizer)
        response = self.client.get("/api/participation-intelligente/ml/")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get(
            f"/api/participation-intelligente/ml/evenements/{demo_event.pk}/attendance-prediction/"
        ).status_code, 403)
        self.assertEqual(self.client.get(
            f"/api/participation-intelligente/ml/evenements/{demo_event.pk}/capacity-forecast/"
        ).status_code, 403)
        self.assertEqual(self.client.get("/api/participation-intelligente/ml/qr-alerts/").status_code, 403)
        self.assertEqual(self.client.get(
            "/api/participation-intelligente/ml/qr-observation-groups/"
        ).status_code, 200)
    def test_prediction_endpoints_do_not_return_fake_values_without_artifacts(self):
        self.client.force_authenticate(self.organizer)
        attendance_response = self.client.get(f"/api/participation-intelligente/ml/evenements/{self.event.pk}/attendance-prediction/")
        capacity_response = self.client.get(f"/api/participation-intelligente/ml/evenements/{self.event.pk}/capacity-forecast/")
        self.assertEqual(attendance_response.status_code, 503)
        self.assertEqual(capacity_response.status_code, 503)
        self.assertEqual(attendance_response.data["predictions"], [])
        self.assertIsNone(capacity_response.data["forecast"])

    def test_organizer_cannot_read_another_organizers_prediction(self):
        other_event = Evenement.objects.create(organisateur=self.other, titre="Privé",
                                               date_evenement=timezone.now() + timedelta(days=12),
                                               lieu="Sfax", ville="Sfax", capacite=10)
        self.client.force_authenticate(self.organizer)
        response = self.client.get(f"/api/participation-intelligente/ml/evenements/{other_event.pk}/capacity-forecast/")
        self.assertEqual(response.status_code, 404)

    def test_real_prediction_endpoints_hide_non_real_owned_events(self):
        unknown_event = Evenement.objects.create(
            organisateur=self.organizer, titre="Événement sans provenance confirmée",
            date_evenement=timezone.now() + timedelta(days=12), lieu="Tunis", ville="Tunis", capacite=10,
            data_provenance=DataProvenance.UNKNOWN,
        )
        self.client.force_authenticate(self.organizer)
        for module in ("attendance-prediction", "capacity-forecast"):
            response = self.client.get(
                f"/api/participation-intelligente/ml/evenements/{unknown_event.pk}/{module}/"
            )
            self.assertEqual(response.status_code, 404)

    def test_qr_review_is_owner_scoped_and_records_explicit_human_label(self):
        from api.components.participation_evenement.models import DemandeParticipationEvenement as Participation

        participation = Participation.objects.create(
            utilisateur=self.citizen, evenement=self.event, statut=Participation.Statut.ACCEPTEE,
        )
        attempt = QRValidationAttempt.objects.create(
            scanner=self.organizer, scanner_is_demo=False, participant_is_demo=False,
            target_type=QRValidationAttempt.TargetType.EVENEMENT, evenement=self.event,
            participation_evenement=participation,
            qr_fingerprint="a" * 64, succeeded=False, reason=QRValidationAttempt.Reason.ALREADY_USED,
            classification=QRValidationAttempt.Classification.UNUSUAL,
        )
        self.client.force_authenticate(self.other)
        denied = self.client.post(f"/api/participation-intelligente/ml/qr-alerts/{attempt.pk}/review/",
                                  {"decision": "unusual"}, format="json")
        self.assertEqual(denied.status_code, 404)
        self.client.force_authenticate(self.organizer)
        response = self.client.post(f"/api/participation-intelligente/ml/qr-alerts/{attempt.pk}/review/",
                                    {"decision": "unusual", "note": "Vérifié par un humain"}, format="json")
        self.assertEqual(response.status_code, 200)
        dataset = qr_security.extract_dataset(organizer=self.organizer)
        self.assertEqual(dataset["reviewed_groups"], 1)
        self.assertEqual(dataset["samples"][0]["label"], 1)

    def test_organizer_insights_separates_pre_event_and_retrospective_datasets(self):
        from api.components.participation_evenement.models import DemandeParticipationEvenement

        accepted_at = self.event.date_evenement - timedelta(days=1)
        participant = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citizen,
            evenement=self.event,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            date_traitement=accepted_at,
            date_arrivee=self.event.date_evenement + timedelta(hours=1),
        )
        EventRegistrationClosure.objects.create(
            event=self.event,
            closed_by=self.organizer,
            closed_at=accepted_at + timedelta(hours=1),
            event_date_at_close=self.event.date_evenement,
            capacity_at_close=self.event.capacite,
            city_at_close=self.event.ville,
            campaign_category_at_close="",
            has_campaign_at_close=False,
            accepted_count_at_close=1,
            accepted_real_count_at_close=1,
            accepted_demo_count_at_close=0,
            accepted_unknown_count_at_close=0,
        )
        QRValidationAttempt.objects.create(
            scanner=self.organizer,
            scanner_is_demo=False,
            participant_is_demo=False,
            target_type=QRValidationAttempt.TargetType.EVENEMENT,
            evenement=self.event,
            participation_evenement=participant,
            qr_fingerprint="c" * 64,
            succeeded=True,
            reason=QRValidationAttempt.Reason.SUCCESS,
            attempted_at=self.event.date_evenement + timedelta(hours=1),
        )
        EventAttendanceClosure.objects.create(
            event=self.event,
            closed_by=self.organizer,
            closed_at=self.event.date_evenement + timedelta(hours=3),
            event_date_at_close=self.event.date_evenement,
        )

        pre = organizer_insights.extract_pre_event_dataset(as_of=timezone.now())
        pre_row = next(row for row in pre if row["event_id"] == self.event.pk)
        self.assertEqual(pre_row["availability"], "pre_event")
        self.assertFalse(pre_row["outcome_fields_present"])
        self.assertNotIn("accepted_count_at_close", pre_row["features"])
        self.assertNotIn("verified_presence_count", pre_row["features"])
        self.assertTrue(all(value == "real" for value in pre_row["feature_provenance"].values()))

        retrospective = organizer_insights.extract_retrospective_dataset(
            as_of=self.event.date_evenement + timedelta(hours=4)
        )
        retro_row = next(row for row in retrospective if row["event_id"] == self.event.pk)
        self.assertEqual(retro_row["availability"], "retrospective_after_attendance_closure")
        self.assertEqual(retro_row["outcomes"]["accepted_real_count_at_close"], 1)
        self.assertEqual(retro_row["outcomes"]["verified_presence_count"], 1)
        self.assertEqual(retro_row["outcomes"]["unknown_result_count"], 0)

    def test_qr_observation_group_reviews_are_private_structured_and_append_only(self):
        from api.components.participation_evenement.models import DemandeParticipationEvenement as Participation

        participation = Participation.objects.create(
            utilisateur=self.citizen, evenement=self.event, statut=Participation.Statut.ACCEPTEE,
        )
        for _ in range(2):
            QRValidationAttempt.objects.create(
                scanner=self.organizer,
                scanner_is_demo=False,
                participant_is_demo=False,
                target_type=QRValidationAttempt.TargetType.EVENEMENT,
                evenement=self.event,
                participation_evenement=participation,
                qr_fingerprint="d" * 64,
                succeeded=False,
                reason=QRValidationAttempt.Reason.ALREADY_USED,
            )
        self.client.force_authenticate(self.organizer)
        listing = self.client.get("/api/participation-intelligente/ml/qr-observation-groups/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.data["groups"]), 1)
        group_data = listing.data["groups"][0]
        self.assertEqual(group_data["attempt_count"], 2)
        self.assertEqual(group_data["failed_attempts"], 2)
        self.assertEqual(group_data["repeated_fingerprint_attempts"], 1)
        self.assertNotIn("attempt_ids", group_data)
        self.assertNotIn("qr_fingerprint", group_data)

        path = f"/api/participation-intelligente/ml/qr-observation-groups/{group_data['group_key']}/review/"
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post(path, {"decision": "expected", "reason": "normal_activity"}, format="json").status_code, 404)
        self.client.force_authenticate(self.organizer)
        first = self.client.post(path, {"decision": "expected", "reason": "technical_issue"}, format="json")
        self.assertEqual(first.status_code, 201)
        group = QRObservationGroup.objects.get(group_key=group_data["group_key"])
        first_review = QRObservationGroupReview.objects.get(pk=first.data["review_id"])
        self.assertEqual(first_review.data_provenance, "real")

        corrected = self.client.post(path, {"decision": "unusual", "reason": "repeated_validation"}, format="json")
        self.assertEqual(corrected.status_code, 201)
        correction = QRObservationGroupReview.objects.get(pk=corrected.data["review_id"])
        self.assertEqual(correction.supersedes_id, first_review.pk)
        self.assertEqual(qr_security.extract_dataset()["samples"][0]["label"], 1)

        correction.reason = QRObservationGroupReview.Reason.OTHER
        with self.assertRaisesRegex(ValueError, "append-only"):
            correction.save()
        with self.assertRaisesRegex(ValueError, "append-only"):
            QRObservationGroupReview.objects.filter(pk=correction.pk).delete()
        group.attempt_count += 1
        with self.assertRaisesRegex(ValueError, "snapshot immuable"):
            group.save()
