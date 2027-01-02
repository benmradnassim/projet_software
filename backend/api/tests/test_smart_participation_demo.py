import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from api.components.campagne.models import Campagne
from api.components.evenement.models import Evenement
from api.components.participation_evenement.models import DemandeParticipationEvenement
from api.components.provenance import DataProvenance
from api.components.participation_intelligente.demo_models import artifact_status
from api.components.participation_intelligente.demo import (
    DEMO_MARKER,
    PRIMARY_CITIZEN_EMAIL,
    PRIMARY_ORGANIZER_EMAIL,
    import_synthetic_demo_run,
)
from api.components.participation_intelligente.ml.synthetic.phase4_dataset import run_phase4_dataset
from api.components.participation_intelligente.models import (
    AttendanceDecision,
    AttendanceFeatureSnapshot,
    EventAttendanceClosure,
    EventRegistrationClosure,
    QRObservationGroup,
    QRObservationGroupReview,
    QRValidationAttempt,
)

User = get_user_model()


class SmartParticipationDemoImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.temp_root = tempfile.TemporaryDirectory()
        cls.source_run, _ = run_phase4_dataset(
            cls.temp_root.name, "run-test-demo-import", seeds=(20270401,),
            event_count=30, attendance_event_count=12,
            participants_per_event=20, qr_group_count=120, organizer_count=12,
        )

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.temp_root.cleanup()

    def test_import_is_idempotent_and_all_inserted_objects_are_demo(self):
        legacy_demo_user = User.objects.create_demo_user(
            "phase4.smart.demo.citizen-legacy@example.test", "AI-Smart-Demo-2026!",
            first_name="Citoyen", last_name="Démo 9999", prenom="Citoyen",
            role=User.Role.CITOYEN, statut=User.Statut.ACTIF,
        )
        first = import_synthetic_demo_run(self.source_run, events_per_seed=4)
        expected_events = Evenement.objects.filter(description__contains=DEMO_MARKER).count()
        expected_participations = DemandeParticipationEvenement.objects.filter(
            evenement__description__contains=DEMO_MARKER,
        ).count()
        second = import_synthetic_demo_run(self.source_run, events_per_seed=4)
        self.assertGreater(first["objects"].get("events_created", 0), 0)
        self.assertEqual(second["created_users"], 0)
        self.assertEqual(Evenement.objects.filter(description__contains=DEMO_MARKER).count(), expected_events)
        self.assertEqual(DemandeParticipationEvenement.objects.filter(
            evenement__description__contains=DEMO_MARKER,
        ).count(), expected_participations)
        self.assertTrue(all(event.data_provenance == DataProvenance.DEMO
                            for event in Evenement.objects.filter(description__contains=DEMO_MARKER)))
        demo_events = Evenement.objects.filter(description__contains=DEMO_MARKER)
        self.assertTrue(all(not event.titre.startswith(DEMO_MARKER) for event in demo_events))
        self.assertTrue(all(len(event.titre.split()) >= 5 for event in demo_events))
        self.assertTrue(all(event.description.count(DEMO_MARKER) == 1 for event in demo_events))
        now = timezone.now()
        self.assertTrue(all(event.date_evenement <= now for event in demo_events.exclude(
            statut=Evenement.Statut.PLANIFIE,
        )))
        self.assertTrue(all(event.date_evenement > now for event in demo_events.filter(
            statut=Evenement.Statut.PLANIFIE,
        )))
        self.assertTrue(all(row.date_demande <= row.evenement.date_evenement
                            for row in DemandeParticipationEvenement.objects.filter(
                                evenement__description__contains=DEMO_MARKER,
                            ).select_related("evenement")))
        self.assertTrue(all(row.closed_at < row.event.date_evenement
                            for row in EventRegistrationClosure.objects.filter(
                                event__description__contains=DEMO_MARKER,
                            ).select_related("event")))
        self.assertTrue(all(row.closed_at > row.event.date_evenement
                            for row in EventAttendanceClosure.objects.filter(
                                event__description__contains=DEMO_MARKER,
                            ).select_related("event")))
        self.assertTrue(all(row.window_start <= row.window_end <= row.snapshot_at
                            for row in QRObservationGroup.objects.filter(
                                evenement__description__contains=DEMO_MARKER,
                            )))
        self.assertTrue(all(campaign.data_provenance == DataProvenance.DEMO
                            for campaign in Campagne.objects.filter(description__contains=DEMO_MARKER)))
        self.assertTrue(all(user.is_demo and user.data_provenance == DataProvenance.DEMO
                            for user in User.objects.filter(email__startswith="phase4.smart.demo.")))
        legacy_demo_user.refresh_from_db()
        self.assertNotEqual(legacy_demo_user.first_name, "Citoyen")
        self.assertFalse(legacy_demo_user.last_name.startswith("Démo "))
        self.assertEqual(legacy_demo_user.prenom, legacy_demo_user.first_name)
        self.assertTrue(all(user.first_name and user.last_name and user.prenom == user.first_name
                            for user in User.objects.filter(email__startswith="phase4.smart.demo.")))
        self.assertTrue(all(row.data_provenance == DataProvenance.DEMO
                            for row in DemandeParticipationEvenement.objects.filter(evenement__description__contains=DEMO_MARKER)))
        self.assertTrue(AttendanceFeatureSnapshot.objects.filter(data_provenance=DataProvenance.DEMO).exists())
        self.assertTrue(EventRegistrationClosure.objects.filter(data_provenance=DataProvenance.DEMO).exists())
        self.assertTrue(EventAttendanceClosure.objects.filter(data_provenance=DataProvenance.DEMO).exists())
        self.assertTrue(QRValidationAttempt.objects.filter(data_provenance=DataProvenance.DEMO).exists())
        self.assertTrue(QRObservationGroup.objects.filter(data_provenance=DataProvenance.DEMO).exists())
        self.assertTrue(QRObservationGroupReview.objects.filter(data_provenance=DataProvenance.DEMO).exists())
        self.assertTrue(AttendanceDecision.objects.filter(data_provenance=DataProvenance.DEMO).exists())

    def test_clean_only_removes_namespaced_demo_objects_and_can_reimport(self):
        real_user = User.objects.create_real_user(
            "phase4-real-preserve@example.test", "RealPass2026!",
            first_name="Real", last_name="Preserved", role=User.Role.ORGANISATEUR,
        )
        real_event = Evenement.objects.create(
            organisateur=real_user, titre="Événement réel à préserver",
            description="Fixture réelle du test.", date_evenement="2027-02-01T10:00:00Z",
            lieu="Tunis", ville="Tunis", capacite=30,
        )
        import_synthetic_demo_run(self.source_run, events_per_seed=4)
        before_events = Evenement.objects.filter(description__contains=DEMO_MARKER).count()
        result = import_synthetic_demo_run(self.source_run, events_per_seed=4, clean=True)
        self.assertEqual(result["cleaned"]["events"], before_events)
        self.assertTrue(Evenement.objects.filter(pk=real_event.pk, data_provenance=DataProvenance.REAL).exists())
        self.assertTrue(User.objects.filter(pk=real_user.pk, data_provenance=DataProvenance.REAL).exists())
        self.assertEqual(Evenement.objects.filter(description__contains=DEMO_MARKER).count(), before_events)

    def test_demo_endpoint_is_limited_to_demo_users_and_scoped_by_role(self):
        import_synthetic_demo_run(self.source_run, events_per_seed=4)
        organizer = User.objects.get(email=PRIMARY_ORGANIZER_EMAIL)
        citizen = User.objects.get(email=PRIMARY_CITIZEN_EMAIL)
        organizer_client = APIClient()
        organizer_client.force_authenticate(organizer)
        response = organizer_client.get("/api/participation-intelligente/demo/overview/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["demo"])
        self.assertTrue(response.data["synthetic"])
        self.assertFalse(any(module["production_active"] for module in response.data["modules"].values()))
        self.assertGreater(len(response.data["event_options"]), 0)
        # Les modèles entraînés (backend/var/, non versionné) ne sont pas présents sur toutes
        # les machines : sans eux, l'API renvoie des prédictions vides et reste utilisable.
        modeles = artifact_status()
        if modeles["attendance"]["available"]:
            self.assertTrue(any(row["probability_present"] is not None
                                for row in response.data["modules"]["attendance"]["predictions"]))
        self.assertTrue(all(" " in row["participant"]
                            for row in response.data["modules"]["attendance"]["predictions"]))
        self.assertTrue(response.data["modules"]["capacity"]["forecasts"])
        self.assertTrue(response.data["modules"]["qr_security"]["groups"])
        if modeles["organizer_pre_event"]["available"]:
            self.assertGreater(response.data["modules"]["organizer_insights"]["pre_event_clusters"], 0)
        event_id = response.data["event_options"][0]["id"]
        pointage = organizer_client.get(
            f"/api/participation-intelligente/evenements/{event_id}/pointage/"
        )
        self.assertEqual(pointage.status_code, 200)
        self.assertTrue(pointage.data["demo"])
        qr_groups = organizer_client.get("/api/participation-intelligente/ml/qr-observation-groups/")
        self.assertEqual(qr_groups.status_code, 200)
        self.assertTrue(any(row.get("demo") for row in qr_groups.data["groups"]))

        citizen_client = APIClient()
        citizen_client.force_authenticate(citizen)
        citizen_response = citizen_client.get("/api/participation-intelligente/demo/overview/")
        self.assertEqual(citizen_response.status_code, 200)
        self.assertEqual(citizen_response.data["scope"], "citizen_own_demo_participations")
        self.assertTrue(all(row["participant"] == "Vous"
                            for row in citizen_response.data["modules"]["attendance"]["predictions"]))
        event_list = citizen_client.get("/api/evenements/")
        self.assertEqual(event_list.status_code, 200)
        event_rows = event_list.data.get("results", event_list.data) if isinstance(event_list.data, dict) else event_list.data
        self.assertTrue(any(row["titre"] == "Atelier de jardinage participatif · Tunis" for row in event_rows))
        campaign_list = citizen_client.get("/api/campagnes/")
        self.assertEqual(campaign_list.status_code, 200)
        campaign_rows = campaign_list.data.get("results", campaign_list.data) if isinstance(campaign_list.data, dict) else campaign_list.data
        self.assertTrue(any(row["titre"] == "Jardins partagés pour tous · Tunis" for row in campaign_rows))

        real_user = User.objects.create_real_user(
            "phase4-real-denied@example.test", "RealPass2026!",
            first_name="Real", last_name="Denied", role=User.Role.ORGANISATEUR,
        )
        real_client = APIClient()
        real_client.force_authenticate(real_user)
        self.assertEqual(real_client.get("/api/participation-intelligente/demo/overview/").status_code, 403)

    def test_legacy_demo_account_with_unknown_account_provenance_only_sees_demo_objects(self):
        organizer = User.objects.create_user(
            email="legacy-demo-organizer@example.test",
            password="TestPass123!",
            first_name="Marwa",
            last_name="Ltifi",
            role=User.Role.ORGANISATEUR,
        )
        unknown_event = Evenement.objects.create(
            organisateur=organizer,
            titre="Événement ancien sans provenance établie",
            date_evenement=timezone.now() + timedelta(days=5),
            lieu="Sfax",
            ville="Sfax",
            capacite=20,
        )
        organizer.is_demo = True
        organizer.save(update_fields=["is_demo"])
        self.assertEqual(organizer.data_provenance, DataProvenance.UNKNOWN)
        self.assertEqual(unknown_event.data_provenance, DataProvenance.UNKNOWN)

        client = APIClient()
        client.force_authenticate(organizer)
        response = client.get("/api/participation-intelligente/demo/overview/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["demo"])
        self.assertEqual(response.data["event_options"], [])
        self.assertNotIn("Événement ancien sans provenance établie", str(response.data))
        qr_groups = client.get("/api/participation-intelligente/ml/qr-observation-groups/")
        self.assertEqual(qr_groups.status_code, 200)
        self.assertEqual(qr_groups.data["groups"], [])

    def test_production_extractors_never_return_imported_demo_rows(self):
        import_synthetic_demo_run(self.source_run, events_per_seed=4)
        from api.components.participation_intelligente.ml import attendance, capacity, organizer_insights, qr_security
        attendance_rows = attendance.extract_dataset()["samples"]
        capacity_rows = capacity.extract_dataset()
        qr_rows = qr_security.extract_dataset()["samples"]
        insights_rows = organizer_insights.extract_dataset()
        self.assertFalse(any(str(row.get("event_group", "")).startswith("syn-") for row in attendance_rows))
        self.assertFalse(any(str(row.get("event_group", "")).startswith("syn-") for row in capacity_rows))
        self.assertFalse(any(str(row.get("group_key", "")).startswith("syn-") for row in qr_rows))
        self.assertFalse(any(str(row.get("event_id", "")).startswith("syn-") for row in insights_rows))

