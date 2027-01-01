from datetime import date, timedelta
import uuid
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from api.models import (
    Campagne,
    DemandeParticipationCampagne,
    DemandeParticipationEvenement,
    Evenement,
    Utilisateur,
)
from api.components.participation_intelligente.models import QRValidationAttempt
from api.components.participation_intelligente.rules import classify_qr_attempt
from api.components.participation_intelligente.services import purge_expired_qr_attempts, qr_fingerprint


class QRRuleTests(TestCase):
    def test_technical_and_unusual_rules_are_distinct_and_explainable(self):
        malformed = classify_qr_attempt(QRValidationAttempt.Reason.MALFORMED)
        unauthorized = classify_qr_attempt(QRValidationAttempt.Reason.WRONG_ORGANIZER)
        repeated = classify_qr_attempt(QRValidationAttempt.Reason.SUCCESS, repeated=True)
        self.assertEqual(malformed.classification, QRValidationAttempt.Classification.TECHNICAL)
        self.assertEqual(unauthorized.classification, QRValidationAttempt.Classification.UNUSUAL)
        self.assertEqual(repeated.category, "repeated_attempt")
        self.assertTrue(repeated.explanation)

    def test_fingerprint_is_stable_and_does_not_equal_raw_code(self):
        raw = "qr-secret-example"
        self.assertEqual(qr_fingerprint(raw), qr_fingerprint(raw))
        self.assertNotEqual(qr_fingerprint(raw), raw)
        self.assertEqual(len(qr_fingerprint(raw)), 64)


class QRValidationAuditAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organizer = Utilisateur.objects.create_user(
            email="qr-organizer@example.test", password="TestPassword2026!", role=Utilisateur.Role.ORGANISATEUR
        )
        self.other_organizer = Utilisateur.objects.create_user(
            email="qr-other@example.test", password="TestPassword2026!", role=Utilisateur.Role.ORGANISATEUR
        )
        self.citizen = Utilisateur.objects.create_user(
            email="qr-citizen@example.test", password="TestPassword2026!", role=Utilisateur.Role.CITOYEN
        )
        self.other_citizen = Utilisateur.objects.create_user(
            email="qr-citizen-2@example.test", password="TestPassword2026!", role=Utilisateur.Role.CITOYEN
        )
        self.campaign = Campagne.objects.create(
            organisateur=self.organizer,
            titre="QR campaign",
            description="Test",
            categorie="education",
            date_debut=date.today(),
            date_fin=date.today() + timedelta(days=10),
            objectif_montant=100,
            statut=Campagne.Statut.EN_COURS,
        )
        self.event = Evenement.objects.create(
            organisateur=self.organizer,
            titre="QR event",
            description="Test",
            date_evenement=timezone.now() - timedelta(days=3),
            lieu="Tunis",
            ville="Tunis",
            capacite=5,
            statut=Evenement.Statut.PLANIFIE,
        )
        self.accepted_event = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citizen,
            evenement=self.event,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            date_traitement=timezone.now(),
            code_qr=uuid.uuid4(),
        )
        self.accepted_campaign = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citizen,
            campagne=self.campaign,
            statut=DemandeParticipationCampagne.Statut.ACCEPTEE,
            date_traitement=timezone.now(),
        )

    def authenticate(self, user=None):
        self.client.force_authenticate(user or self.organizer)

    def test_success_and_duplicate_are_logged_without_overwriting_presence(self):
        self.authenticate()
        endpoint = "/api/participation-intelligente/verify-qr/"
        first = self.client.post(endpoint, {"code_qr": str(self.accepted_event.code_qr)}, format="json")
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.data)
        self.accepted_event.refresh_from_db()
        arrival = self.accepted_event.date_arrivee

        duplicate = self.client.post(endpoint, {"code_qr": str(self.accepted_event.code_qr)}, format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)
        self.accepted_event.refresh_from_db()
        self.assertEqual(self.accepted_event.date_arrivee, arrival)
        self.assertEqual(QRValidationAttempt.objects.count(), 2)
        self.assertEqual(QRValidationAttempt.objects.filter(succeeded=True).count(), 1)
        anomaly = QRValidationAttempt.objects.get(reason=QRValidationAttempt.Reason.ALREADY_USED)
        self.assertEqual(anomaly.anomaly_category, "qr_already_used_repeated")
        self.assertNotIn(str(self.accepted_event.code_qr), anomaly.qr_fingerprint)
        success = QRValidationAttempt.objects.get(reason=QRValidationAttempt.Reason.SUCCESS)
        self.assertEqual(success.participation_evenement, self.accepted_event)
        self.assertFalse(success.scanner_is_demo)
        self.assertFalse(success.participant_is_demo)

    def test_event_qr_is_rejected_before_configured_window_and_keeps_provenance(self):
        from django.test import override_settings

        self.event.date_evenement = timezone.now() + timedelta(minutes=20)
        self.event.save(update_fields=["date_evenement"])
        self.authenticate()
        with override_settings(QR_CHECKIN_EARLY_MINUTES=15):
            response = self.client.post(
                "/api/participation-intelligente/verify-qr/",
                {"code_qr": str(self.accepted_event.code_qr)},
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], QRValidationAttempt.Reason.TOO_EARLY)
        self.assertIn("trop anticipé", response.data["detail"])
        self.accepted_event.refresh_from_db()
        self.assertIsNone(self.accepted_event.date_arrivee)
        attempt = QRValidationAttempt.objects.get(reason=QRValidationAttempt.Reason.TOO_EARLY)
        self.assertEqual(attempt.participation_evenement, self.accepted_event)
        self.assertFalse(attempt.scanner_is_demo)
        self.assertFalse(attempt.participant_is_demo)

    def test_event_qr_is_allowed_at_the_exact_start_time(self):
        start = timezone.now()
        self.event.date_evenement = start
        self.event.save(update_fields=["date_evenement"])
        self.authenticate()
        with patch("api.components.participation_intelligente.services.timezone.now", return_value=start):
            response = self.client.post(
                "/api/participation-intelligente/verify-qr/",
                {"code_qr": str(self.accepted_event.code_qr)},
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_event_qr_is_allowed_inside_configured_early_window(self):
        from django.test import override_settings

        self.event.date_evenement = timezone.now() + timedelta(minutes=10)
        self.event.save(update_fields=["date_evenement"])
        self.authenticate()
        with override_settings(QR_CHECKIN_EARLY_MINUTES=15):
            response = self.client.post(
                "/api/participation-intelligente/verify-qr/",
                {"code_qr": str(self.accepted_event.code_qr)},
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_demo_scanner_does_not_erase_historical_presence_but_is_snapshotted(self):
        self.organizer.is_demo = True
        self.organizer.save(update_fields=["is_demo"])
        self.authenticate()
        response = self.client.post(
            "/api/participation-intelligente/verify-qr/",
            {"code_qr": str(self.accepted_event.code_qr)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.accepted_event.refresh_from_db()
        self.assertIsNotNone(self.accepted_event.date_arrivee)
        attempt = QRValidationAttempt.objects.get(reason=QRValidationAttempt.Reason.SUCCESS)
        self.assertTrue(attempt.scanner_is_demo)
        self.assertFalse(attempt.participant_is_demo)

    def test_demo_participant_presence_is_kept_but_marked_for_dataset_exclusion(self):
        demo_citizen = Utilisateur.objects.create_user(
            email="qr-demo-citizen@example.test",
            password="TestPassword2026!",
            role=Utilisateur.Role.CITOYEN,
            is_demo=True,
        )
        participation = DemandeParticipationEvenement.objects.create(
            utilisateur=demo_citizen,
            evenement=self.event,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            code_qr=uuid.uuid4(),
        )
        self.authenticate()
        response = self.client.post(
            "/api/participation-intelligente/verify-qr/",
            {"code_qr": str(participation.code_qr)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        participation.refresh_from_db()
        attempt = QRValidationAttempt.objects.get(participation_evenement=participation)
        self.assertIsNotNone(participation.date_arrivee)
        self.assertFalse(attempt.scanner_is_demo)
        self.assertTrue(attempt.participant_is_demo)

    def test_invalid_unknown_nonaccepted_and_wrong_organizer_are_logged(self):
        self.authenticate()
        endpoint = "/api/participation-intelligente/verify-qr/"
        malformed = self.client.post(endpoint, {"code_qr": "not-a-uuid"}, format="json")
        unknown = self.client.post(endpoint, {"code_qr": "11111111-1111-4111-8111-111111111111"}, format="json")
        pending = DemandeParticipationCampagne.objects.create(
            utilisateur=self.other_citizen,
            campagne=self.campaign,
            statut=DemandeParticipationCampagne.Statut.REFUSEE,
        )
        nonaccepted = self.client.post(endpoint, {"code_qr": str(pending.code_qr)}, format="json")

        foreign_event = Evenement.objects.create(
            organisateur=self.other_organizer,
            titre="Other event",
            description="Test",
            date_evenement=timezone.now() + timedelta(days=4),
            lieu="Sfax",
            ville="Sfax",
            capacite=5,
            statut=Evenement.Statut.PLANIFIE,
        )
        foreign = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citizen,
            evenement=foreign_event,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            date_traitement=timezone.now(),
            code_qr=uuid.uuid4(),
        )
        unauthorized = self.client.post(endpoint, {"code_qr": str(foreign.code_qr)}, format="json")

        self.assertEqual(malformed.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(unknown.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(nonaccepted.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(unauthorized.status_code, status.HTTP_403_FORBIDDEN)
        reasons = set(QRValidationAttempt.objects.values_list("reason", flat=True))
        self.assertTrue({"malformed", "unknown", "not_accepted", "wrong_organizer"}.issubset(reasons))

    def test_existing_campaign_and_event_routes_use_the_same_audit_service(self):
        self.authenticate()
        event = self.client.post(
            "/api/participations/evenements/verify-qr/", {"code_qr": str(self.accepted_event.code_qr)}, format="json"
        )
        campaign = self.client.post(
            "/api/participations/campagnes/verify-qr/", {"code_qr": str(self.accepted_campaign.code_qr)}, format="json"
        )
        self.assertEqual(event.status_code, status.HTTP_200_OK, event.data)
        self.assertEqual(campaign.status_code, status.HTTP_200_OK)
        self.assertEqual(QRValidationAttempt.objects.filter(succeeded=True).count(), 2)

    def test_attempt_api_is_scoped_to_owner_and_denies_citizens(self):
        self.authenticate()
        self.client.post("/api/participation-intelligente/verify-qr/", {"code_qr": "bad"}, format="json")
        own = self.client.get("/api/participation-intelligente/qr-attempts/")
        self.assertEqual(own.status_code, status.HTTP_200_OK)

        self.authenticate(self.other_organizer)
        other = self.client.get("/api/participation-intelligente/qr-attempts/")
        self.assertEqual(other.status_code, status.HTTP_200_OK)
        self.assertEqual(other.data["count"], 0)

        self.authenticate(self.citizen)
        denied = self.client.get("/api/participation-intelligente/qr-attempts/")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

    @override_settings(QR_ATTEMPT_RETENTION_DAYS=30)
    def test_retention_cleanup_uses_configured_days(self):
        old = QRValidationAttempt.objects.create(
            scanner=self.organizer,
            qr_fingerprint="a" * 64,
            succeeded=False,
            reason=QRValidationAttempt.Reason.UNKNOWN,
            attempted_at=timezone.now() - timedelta(days=31),
        )
        recent = QRValidationAttempt.objects.create(
            scanner=self.organizer,
            qr_fingerprint="b" * 64,
            succeeded=False,
            reason=QRValidationAttempt.Reason.UNKNOWN,
        )
        self.assertGreaterEqual(purge_expired_qr_attempts(), 1)
        self.assertFalse(QRValidationAttempt.objects.filter(pk=old.pk).exists())
        self.assertTrue(QRValidationAttempt.objects.filter(pk=recent.pk).exists())
