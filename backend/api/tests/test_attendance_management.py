import uuid
from datetime import date, timedelta

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from api.models import (
    AttendanceDecision,
    AttendanceFeatureSnapshot,
    Campagne,
    DemandeParticipationEvenement,
    Evenement,
    EventAttendanceClosure,
    EventRegistrationClosure,
    QRValidationAttempt,
    Utilisateur,
)
from api.components.participation_intelligente.attendance_dataset import (
    capture_attendance_feature_snapshot,
    descriptive_attendance_baseline,
    extract_attendance_outcomes,
    split_attendance_temporally,
)
from api.components.participation_intelligente.services import qr_fingerprint


class AttendanceManagementTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organizer = Utilisateur.objects.create_real_user(
            email="attendance-org@example.test", password="TestPassword2026!", role=Utilisateur.Role.ORGANISATEUR
        )
        self.other_organizer = Utilisateur.objects.create_real_user(
            email="attendance-other@example.test", password="TestPassword2026!", role=Utilisateur.Role.ORGANISATEUR
        )
        self.admin = Utilisateur.objects.create_real_user(
            email="attendance-admin@example.test", password="TestPassword2026!", role=Utilisateur.Role.ADMIN, is_staff=True
        )
        self.citizens = [
            Utilisateur.objects.create_real_user(
                email=f"attendance-citizen-{index}@example.test", password="TestPassword2026!", role=Utilisateur.Role.CITOYEN
            )
            for index in range(1, 6)
        ]
        self.demo = Utilisateur.objects.create_demo_user(
            email="attendance-demo@example.test", password="TestPassword2026!", role=Utilisateur.Role.CITOYEN, is_demo=True
        )
        self.event = self.make_event(self.organizer, days=-1)

    @staticmethod
    def make_event(organizer, days=-1, status_value=Evenement.Statut.PLANIFIE):
        return Evenement.objects.create(
            organisateur=organizer,
            titre="Attendance test event",
            description="Test event",
            date_evenement=timezone.now() + timedelta(days=days),
            lieu="Tunis",
            ville="Tunis",
            capacite=20,
            statut=status_value,
        )

    def accepted(self, event=None, citizen=None, **kwargs):
        event = event or self.event
        citizen = citizen or self.citizens[0]
        participation = DemandeParticipationEvenement.objects.create(
            utilisateur=citizen,
            evenement=event,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            date_traitement=event.date_evenement - timedelta(days=2),
            code_qr=uuid.uuid4(),
            **kwargs,
        )
        capture_attendance_feature_snapshot(participation, captured_at=participation.date_traitement)
        if participation.date_arrivee is not None:
            QRValidationAttempt.objects.create(
                scanner=self.organizer,
                scanner_is_demo=self.organizer.is_demo,
                participant_is_demo=citizen.is_demo,
                target_type=QRValidationAttempt.TargetType.EVENEMENT,
                evenement=event,
                participation_evenement=participation,
                qr_fingerprint=qr_fingerprint(participation.code_qr),
                succeeded=True,
                reason=QRValidationAttempt.Reason.SUCCESS,
                attempted_at=participation.date_arrivee,
            )
        return participation

    def auth(self, user=None):
        self.client.force_authenticate(user or self.organizer)

    def close(self, event=None):
        return self.client.post(
            f"/api/participation-intelligente/evenements/{(event or self.event).pk}/cloturer-pointage/", {}, format="json"
        )

    def test_owner_can_close_and_second_close_is_rejected(self):
        self.auth()
        first = self.close()
        second = self.close()
        closure = EventAttendanceClosure.objects.get(event=self.event)
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(closure.closed_by, self.organizer)
        self.assertIsNotNone(closure.closed_at)

    def test_registration_closure_snapshots_counts_by_provenance_and_is_immutable(self):
        event = self.make_event(self.organizer, days=5)
        self.accepted(event=event, citizen=self.citizens[0])
        self.accepted(event=event, citizen=self.demo)
        unknown = Utilisateur.objects.create_user(
            email="attendance-unknown@example.test", password="TestPassword2026!", role=Utilisateur.Role.CITOYEN
        )
        self.accepted(event=event, citizen=unknown)

        self.auth()
        endpoint = f"/api/participation-intelligente/evenements/{event.pk}/cloture-inscriptions/"
        response = self.client.post(endpoint, {}, format="json")
        closure = EventRegistrationClosure.objects.get(event=event)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(closure.accepted_count_at_close, 3)
        self.assertEqual(closure.accepted_real_count_at_close, 1)
        self.assertEqual(closure.accepted_demo_count_at_close, 1)
        self.assertEqual(closure.accepted_unknown_count_at_close, 1)
        self.assertEqual(
            closure.accepted_count_at_close,
            closure.accepted_real_count_at_close + closure.accepted_demo_count_at_close + closure.accepted_unknown_count_at_close,
        )
        self.assertFalse(EventAttendanceClosure.objects.filter(event=event).exists())

        closure.capacity_at_close = closure.capacity_at_close + 1
        with self.assertRaisesRegex(ValueError, "immuable"):
            closure.save()
        with self.assertRaisesRegex(ValueError, "immuable"):
            EventRegistrationClosure.objects.filter(pk=closure.pk).update(capacity_at_close=99)
        with self.assertRaisesRegex(ValueError, "snapshot historique"):
            EventRegistrationClosure.objects.filter(pk=closure.pk).delete()

    def test_registration_closure_blocks_later_request_and_acceptance(self):
        event = self.make_event(self.organizer, days=5)
        pending = DemandeParticipationEvenement.objects.create(utilisateur=self.citizens[0], evenement=event)
        self.auth()
        endpoint = f"/api/participation-intelligente/evenements/{event.pk}/cloture-inscriptions/"
        self.assertEqual(self.client.post(endpoint, {}, format="json").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post(endpoint, {}, format="json").status_code, status.HTTP_409_CONFLICT)

        accepted_response = self.client.post(
            f"/api/participations/evenements/{pending.pk}/traiter/", {"action": "accepter"}, format="json"
        )
        self.assertEqual(accepted_response.status_code, status.HTTP_409_CONFLICT)
        pending.refresh_from_db()
        self.assertEqual(pending.statut, DemandeParticipationEvenement.Statut.EN_ATTENTE)

        self.auth(self.citizens[1])
        created_response = self.client.post(
            "/api/participations/evenements/", {"evenement": event.pk, "motif": "Participation"}, format="json"
        )
        self.assertEqual(created_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.auth(self.organizer)
        self.assertEqual(self.client.delete(f"/api/evenements/{event.pk}/").status_code, status.HTTP_409_CONFLICT)

    def test_capacity_dataset_uses_closed_registration_snapshot_and_verified_presence_label(self):
        from api.components.participation_intelligente.ml.capacity import extract_dataset

        event = self.make_event(self.organizer, days=5)
        participant = self.accepted(event=event, citizen=self.citizens[0], date_arrivee=event.date_evenement + timedelta(hours=1))
        self.auth()
        endpoint = f"/api/participation-intelligente/evenements/{event.pk}/cloture-inscriptions/"
        self.assertEqual(self.client.post(endpoint, {}, format="json").status_code, status.HTTP_200_OK)
        EventAttendanceClosure.objects.create(
            event=event,
            closed_by=self.organizer,
            closed_at=event.date_evenement + timedelta(hours=3),
            event_date_at_close=event.date_evenement,
        )
        attempt = QRValidationAttempt.objects.get(participation_evenement=participant)
        attempt.attempted_at = event.date_evenement + timedelta(hours=1)
        attempt.save(update_fields=["attempted_at"])

        sample = next(row for row in extract_dataset(as_of=event.date_evenement + timedelta(hours=4)) if row["event_group"] == event.pk)
        self.assertEqual(sample["features"]["accepted_at_close"], 1)
        self.assertEqual(sample["accepted_real_count_at_close"], 1)
        self.assertEqual(sample["verified_presence_count"], 1)
        self.assertEqual(sample["target"], 1)
        self.assertEqual(sample["explicit_absence_count"], 0)

    def test_non_owner_cannot_close_an_event(self):
        self.auth(self.other_organizer)
        response = self.close()
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(EventAttendanceClosure.objects.filter(event=self.event).exists())

    def test_admin_can_close_but_citizen_cannot_manage_pointage(self):
        self.auth(self.admin)
        self.assertEqual(self.close().status_code, status.HTTP_200_OK)
        other_event = self.make_event(self.organizer, days=-2)
        self.auth(self.citizens[0])
        denied = self.client.post(
            f"/api/participation-intelligente/evenements/{other_event.pk}/cloturer-pointage/", {}, format="json"
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

    def test_event_status_terminated_does_not_close_pointage_automatically(self):
        event = self.make_event(self.organizer, days=2, status_value=Evenement.Statut.TERMINE)
        participant = self.accepted(event=event)
        self.auth()
        summary = self.client.get(f"/api/participation-intelligente/evenements/{event.pk}/pointage/")
        close = self.close(event)
        scan = self.client.post(
            "/api/participation-intelligente/verify-qr/", {"code_qr": str(participant.code_qr)}, format="json"
        )
        self.assertFalse(summary.data["pointage_cloture"])
        self.assertEqual(close.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(scan.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(scan.data["code"], QRValidationAttempt.Reason.TOO_EARLY)

    def test_real_acceptance_captures_only_pre_outcome_event_features(self):
        event = self.make_event(self.organizer, days=5)
        pending = DemandeParticipationEvenement.objects.create(utilisateur=self.citizens[0], evenement=event)
        self.auth(self.organizer)
        response = self.client.post(
            f"/api/participations/evenements/{pending.pk}/traiter/", {"action": "accepter"}, format="json"
        )
        pending.refresh_from_db()
        snapshot = AttendanceFeatureSnapshot.objects.get(participation=pending)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(snapshot.event_capacity, event.capacite)
        self.assertEqual(snapshot.event_date_at_acceptance, event.date_evenement)
        self.assertEqual(snapshot.event_city, event.ville)
        self.assertEqual(snapshot.captured_at, pending.date_traitement)
        names = {field.name for field in AttendanceFeatureSnapshot._meta.fields}
        self.assertFalse({"email", "nom", "prenom", "telephone", "cin", "adresse", "motif", "user_id"} & names)

    def test_closing_pointage_blocks_qr_scans_without_changing_presence(self):
        participant = self.accepted()
        self.auth()
        self.assertEqual(self.close().status_code, status.HTTP_200_OK)
        response = self.client.post(
            "/api/participation-intelligente/verify-qr/", {"code_qr": str(participant.code_qr)}, format="json"
        )
        participant.refresh_from_db()
        attempt = QRValidationAttempt.objects.get(reason=QRValidationAttempt.Reason.EVENT_CLOSED)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIsNone(participant.date_arrivee)
        self.assertEqual(attempt.evenement_id, self.event.pk)

    def test_absence_requires_closed_pointage_and_explicit_confirmation(self):
        participant = self.accepted()
        self.auth()
        endpoint = f"/api/participation-intelligente/evenements/{self.event.pk}/absences-confirmees/"
        before = self.client.post(endpoint, {"participation_ids": [participant.pk]}, format="json")
        self.assertEqual(before.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(AttendanceDecision.objects.exists())

        self.close()
        response = self.client.post(endpoint, {"participation_ids": [participant.pk]}, format="json")
        decision = AttendanceDecision.objects.get(participation=participant)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["absences_confirmees"], 1)
        self.assertEqual(decision.action, AttendanceDecision.Action.ABSENCE_CONFIRMED)
        self.assertEqual(decision.decided_by, self.organizer)

    def test_present_refused_cancelled_and_pending_rows_cannot_be_confirmed_absent(self):
        present = self.accepted(citizen=self.citizens[0], date_arrivee=timezone.now() - timedelta(hours=1))
        self.accepted(citizen=self.citizens[1])
        pending = DemandeParticipationEvenement.objects.create(utilisateur=self.citizens[2], evenement=self.event)
        refused = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citizens[3], evenement=self.event, statut=DemandeParticipationEvenement.Statut.REFUSEE
        )
        cancelled = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citizens[4], evenement=self.event, statut=DemandeParticipationEvenement.Statut.ANNULEE
        )
        self.auth()
        self.close()
        endpoint = f"/api/participation-intelligente/evenements/{self.event.pk}/absences-confirmees/"
        for participant in (present, pending, refused, cancelled):
            response = self.client.post(endpoint, {"participation_ids": [participant.pk]}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST if participant != present else status.HTTP_409_CONFLICT)
        self.assertFalse(AttendanceDecision.objects.exists())
        summary = self.client.get(f"/api/participation-intelligente/evenements/{self.event.pk}/pointage/")
        self.assertEqual(summary.data["presences_verifiees"], 1)
        self.assertEqual(summary.data["resultats_inconnus"], 1)

    def test_admin_can_correct_absence_with_an_append_only_audit_entry(self):
        participant = self.accepted()
        self.auth()
        self.close()
        self.client.post(
            f"/api/participation-intelligente/evenements/{self.event.pk}/absences-confirmees/",
            {"participation_ids": [participant.pk]},
            format="json",
        )
        original = AttendanceDecision.objects.get(participation=participant)
        self.auth(self.admin)
        response = self.client.post(
            f"/api/participation-intelligente/decisions-presence/{original.pk}/corriger-absence/", {}, format="json"
        )
        correction = AttendanceDecision.objects.get(action=AttendanceDecision.Action.ABSENCE_REVOKED)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(correction.supersedes, original)
        self.assertEqual(correction.decided_by, self.admin)
        self.assertEqual(AttendanceDecision.objects.filter(participation=participant).count(), 2)
        original.reason = AttendanceDecision.Reason.ADMINISTRATIVE_CORRECTION
        with self.assertRaisesRegex(ValueError, "append-only"):
            original.save()
        with self.assertRaisesRegex(ValueError, "append-only"):
            AttendanceDecision.objects.filter(pk=original.pk).update(reason=AttendanceDecision.Reason.ADMINISTRATIVE_CORRECTION)
        summary = self.client.get(f"/api/participation-intelligente/evenements/{self.event.pk}/pointage/")
        self.assertEqual(summary.data["resultats_inconnus"], 1)

    def test_summary_counts_reconcile_and_rate_has_a_named_denominator(self):
        present = self.accepted(citizen=self.citizens[0], date_arrivee=timezone.now() - timedelta(hours=1))
        absent = self.accepted(citizen=self.citizens[1])
        unknown = self.accepted(citizen=self.citizens[2])
        self.auth()
        self.close()
        self.client.post(
            f"/api/participation-intelligente/evenements/{self.event.pk}/absences-confirmees/",
            {"participation_ids": [absent.pk]},
            format="json",
        )
        summary = self.client.get(f"/api/participation-intelligente/evenements/{self.event.pk}/pointage/")
        self.assertEqual(summary.data["participations_acceptees"], 3)
        self.assertEqual(summary.data["presences_verifiees"], 1)
        self.assertEqual(summary.data["absences_confirmees"], 1)
        self.assertEqual(summary.data["resultats_inconnus"], 1)
        self.assertTrue(summary.data["coherent"])
        self.assertEqual(summary.data["taux_presence_resultats_qualifies"], 50.0)
        self.assertEqual(summary.data["denominateur_taux"], 2)
        self.assertIsNone(summary.data["taux_presence_final"])
        self.assertEqual({row["participation_id"] for row in summary.data["participants"]}, {present.pk, absent.pk, unknown.pk})

    @override_settings(
        ATTENDANCE_MIN_LABELED_OUTCOMES=2,
        ATTENDANCE_MIN_PER_CLASS=1,
        ATTENDANCE_MIN_COMPLETED_EVENTS=2,
    )
    def test_dataset_excludes_demo_and_unknown_and_contains_no_personal_fields(self):
        event_two = self.make_event(self.organizer, days=-3)
        present = self.accepted(citizen=self.citizens[0], date_arrivee=timezone.now() - timedelta(hours=1))
        absent = self.accepted(event=event_two, citizen=self.citizens[1])
        demo_present = self.accepted(event=event_two, citizen=self.demo, date_arrivee=timezone.now() - timedelta(hours=2))
        unknown = self.accepted(citizen=self.citizens[2])
        self.auth()
        self.close()
        self.close(event_two)
        self.client.post(
            f"/api/participation-intelligente/evenements/{event_two.pk}/absences-confirmees/",
            {"participation_ids": [absent.pk]},
            format="json",
        )
        dataset = extract_attendance_outcomes()
        self.assertEqual(dataset["summary"]["present"], 1)
        self.assertEqual(dataset["summary"]["explicitly_absent"], 1)
        self.assertEqual(dataset["summary"]["unknown_excluded"], 1)
        self.assertEqual(dataset["summary"]["users"], 2)
        self.assertEqual(dataset["summary"]["accepted_closed"], 4)
        self.assertTrue(dataset["summary"]["minimum_data_gate_passed"])
        self.assertNotIn(demo_present.pk, [sample.get("participation_id") for sample in dataset["samples"]])
        forbidden = {"email", "name", "nom", "prenom", "telephone", "cin", "adresse", "motif", "utilisateur_id"}
        for sample in dataset["samples"]:
            self.assertFalse(forbidden.intersection(sample["features"]))
            self.assertEqual(set(sample["features"]), {
                "event_weekday", "event_month", "event_hour", "event_capacity", "event_city",
                "campaign_category", "has_campaign", "days_from_request_to_event", "prior_verified_attendances",
            })
        baseline = descriptive_attendance_baseline(dataset)
        self.assertEqual(baseline["kind"], "descriptive_only")
        self.assertEqual(baseline["presence_rate"], 0.5)

    def test_dataset_excludes_demo_scanner_without_erasing_business_presence(self):
        participant = self.accepted(date_arrivee=timezone.now() - timedelta(hours=1))
        attempt = QRValidationAttempt.objects.get(participation_evenement=participant)
        attempt.scanner_is_demo = True
        attempt.save(update_fields=["scanner_is_demo"])
        self.auth()
        self.close()
        dataset = extract_attendance_outcomes()
        participant.refresh_from_db()
        self.assertIsNotNone(participant.date_arrivee)
        self.assertEqual(dataset["samples"], [])
        self.assertEqual(dataset["summary"]["presence_exclusion_reasons"], {"scanner_demo": 1})
        self.assertEqual(dataset["summary"]["unknown_results"], 1)

    def test_legacy_presence_without_qr_provenance_is_excluded(self):
        participant = self.accepted(date_arrivee=timezone.now() - timedelta(hours=1))
        QRValidationAttempt.objects.filter(participation_evenement=participant).delete()
        self.auth()
        self.close()
        dataset = extract_attendance_outcomes()
        participant.refresh_from_db()
        self.assertIsNotNone(participant.date_arrivee)
        self.assertEqual(dataset["summary"]["presence_exclusion_reasons"], {"provenance_qr_inconnue": 1})
        self.assertEqual(dataset["summary"]["reliable_presences"], 0)

    def test_scan_outside_eligible_window_is_not_a_training_presence(self):
        participant = self.accepted(date_arrivee=timezone.now() - timedelta(hours=1))
        attempt = QRValidationAttempt.objects.get(participation_evenement=participant)
        attempt.attempted_at = self.event.date_evenement - timedelta(minutes=1)
        attempt.save(update_fields=["attempted_at"])
        self.auth()
        self.close()
        dataset = extract_attendance_outcomes()
        self.assertEqual(dataset["summary"]["presence_exclusion_reasons"], {"hors_fenetre_ou_apres_cloture": 1})
        self.assertEqual(dataset["samples"], [])

    def test_absence_confirmed_by_demo_organizer_is_not_a_training_label(self):
        participant = self.accepted()
        self.auth()
        self.close()
        self.organizer.is_demo = True
        self.organizer.save(update_fields=["is_demo"])
        self.client.post(
            f"/api/participation-intelligente/evenements/{self.event.pk}/absences-confirmees/",
            {"participation_ids": [participant.pk]},
            format="json",
        )
        dataset = extract_attendance_outcomes()
        self.assertEqual(dataset["summary"]["absence_exclusions"], {"decideur_demo": 1})
        self.assertEqual(dataset["summary"]["explicitly_absent"], 0)

    def test_dataset_reports_insufficient_data_without_training(self):
        report = extract_attendance_outcomes()
        self.assertFalse(report["summary"]["minimum_data_gate_passed"])
        self.assertEqual(report["samples"], [])
        baseline = descriptive_attendance_baseline(report)
        self.assertIsNone(baseline["presence_rate"])
        self.assertFalse(baseline["minimum_data_gate_passed"])

    def test_dataset_status_endpoint_is_admin_only_and_never_claims_training(self):
        self.auth(self.organizer)
        denied = self.client.get("/api/participation-intelligente/attendance-dataset-status/")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self.auth(self.admin)
        response = self.client.get("/api/participation-intelligente/attendance-dataset-status/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["training_performed"])
        self.assertFalse(response.data["model_activated"])
        self.assertFalse(response.data["summary"]["minimum_data_gate_passed"])

    def test_temporal_split_keeps_each_event_in_one_partition(self):
        samples = []
        for index, day in enumerate((1, 2, 3, 4, 5)):
            event_date = timezone.now() - timedelta(days=day)
            samples.extend([
                {"event_group": index, "event_at": event_date, "label": 0},
                {"event_group": index, "event_at": event_date, "label": 1},
            ])
        split = split_attendance_temporally(samples, test_fraction=0.2, validation_fraction=0.2)
        self.assertTrue(split["ready"])
        groups = [{sample["event_group"] for sample in split[part]} for part in ("train", "validation", "test")]
        self.assertFalse(groups[0] & groups[1])
        self.assertFalse(groups[0] & groups[2])
        self.assertFalse(groups[1] & groups[2])
        self.assertFalse(split_attendance_temporally(samples[:2])["ready"])
