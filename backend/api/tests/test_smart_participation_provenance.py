from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from api.components.campagne.models import Campagne
from api.components.evenement.models import Evenement
from api.components.participation_evenement.models import DemandeParticipationEvenement
from api.components.participation_campagne.models import DemandeParticipationCampagne
from api.components.provenance import DataProvenance, provenance_of
from api.components.participation_intelligente.attendance_dataset import (
    capture_attendance_feature_snapshot,
    extract_attendance_outcomes,
)
from api.components.participation_intelligente.ml import capacity, organizer_insights, qr_security
from api.components.participation_intelligente.models import (
    AttendanceDecision,
    AttendanceFeatureSnapshot,
    EventAttendanceClosure,
    EventRegistrationClosure,
    QRBehaviorReview,
    QRValidationAttempt,
)


User = get_user_model()


class SmartParticipationProvenanceTests(TestCase):
    def make_user(self, label, role, *, demo=False, provenance=None):
        fields = {"email": f"{label}@provenance.example.test", "password": "TestPass123!", "role": role}
        if demo:
            return User.objects.create_demo_user(**fields)
        if provenance is not None:
            fields["data_provenance"] = provenance
            return User.objects.create_user(**fields)
        return User.objects.create_real_user(**fields)

    def make_event(self, organizer, title, *, offset_days= -10):
        return Evenement.objects.create(
            organisateur=organizer,
            titre=title,
            date_evenement=timezone.now() + timedelta(days=offset_days),
            lieu="Lieu de test",
            ville="Tunis",
            capacite=20,
        )

    def add_accepted_participation(self, citizen, event, *, present):
        row = DemandeParticipationEvenement.objects.create(
            utilisateur=citizen,
            evenement=event,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            date_arrivee=(event.date_evenement + timedelta(hours=1)) if present else None,
        )
        AttendanceFeatureSnapshot.objects.create(
            participation=row,
            captured_at=event.date_evenement - timedelta(days=1),
            event_date_at_acceptance=event.date_evenement,
            event_weekday=event.date_evenement.weekday(),
            event_month=event.date_evenement.month,
            event_hour=event.date_evenement.hour,
            event_capacity=event.capacite,
            event_city=event.ville,
            campaign_category="",
            has_campaign=False,
            days_from_request_to_event=Decimal("2.000"),
            prior_verified_attendances=0,
        )
        return row

    def add_closure(self, event, organizer):
        return EventAttendanceClosure.objects.create(
            event=event,
            closed_by=organizer,
            event_date_at_close=event.date_evenement,
            closed_at=event.date_evenement + timedelta(hours=3),
        )

    def add_successful_attempt(self, organizer, citizen, event, participation):
        return QRValidationAttempt.objects.create(
            scanner=organizer,
            scanner_is_demo=organizer.is_demo,
            participant_is_demo=citizen.is_demo,
            target_type=QRValidationAttempt.TargetType.EVENEMENT,
            evenement=event,
            participation_evenement=participation,
            qr_fingerprint=("a" * 63) + str(participation.pk % 10),
            succeeded=True,
            reason=QRValidationAttempt.Reason.SUCCESS,
            attempted_at=event.date_evenement + timedelta(hours=1),
        )

    def test_new_records_capture_related_provenance_and_preserve_immutability(self):
        organizer = self.make_user("real-organizer", User.Role.ORGANISATEUR)
        citizen = self.make_user("real-citizen", User.Role.CITOYEN)
        demo = self.make_user("demo-organizer", User.Role.ORGANISATEUR, demo=True)
        unknown = self.make_user(
            "unknown-organizer", User.Role.ORGANISATEUR, provenance=DataProvenance.UNKNOWN
        )

        campaign = Campagne.objects.create(
            organisateur=organizer, titre="Campagne", description="Test", categorie="Éducation",
            date_debut=timezone.localdate(), date_fin=timezone.localdate() + timedelta(days=10),
            objectif_montant=100,
        )
        campaign_participation = DemandeParticipationCampagne.objects.create(
            utilisateur=citizen,
            campagne=campaign,
            statut=DemandeParticipationCampagne.Statut.ACCEPTEE,
        )
        real_event = self.make_event(organizer, "Événement réel")
        demo_event = self.make_event(demo, "Événement démo")
        unknown_event = self.make_event(unknown, "Événement inconnu")
        participation = self.add_accepted_participation(citizen, real_event, present=False)
        closure = self.add_closure(real_event, organizer)
        decision = AttendanceDecision.objects.create(
            participation=participation,
            action=AttendanceDecision.Action.ABSENCE_CONFIRMED,
            reason=AttendanceDecision.Reason.ORGANIZER_CONFIRMATION,
            decided_by=organizer,
        )
        attempt = self.add_successful_attempt(organizer, citizen, real_event, participation)
        review = QRBehaviorReview.objects.create(
            attempt=attempt, decision=QRBehaviorReview.Decision.EXPECTED, reviewed_by=organizer
        )

        self.assertEqual(campaign.data_provenance, DataProvenance.REAL)
        self.assertEqual(campaign_participation.data_provenance, DataProvenance.REAL)
        self.assertEqual(real_event.data_provenance, DataProvenance.REAL)
        self.assertEqual(demo_event.data_provenance, DataProvenance.DEMO)
        self.assertEqual(unknown_event.data_provenance, DataProvenance.UNKNOWN)
        self.assertEqual(participation.data_provenance, DataProvenance.REAL)
        self.assertEqual(closure.data_provenance, DataProvenance.REAL)
        self.assertEqual(decision.data_provenance, DataProvenance.REAL)
        self.assertEqual(attempt.data_provenance, DataProvenance.REAL)
        self.assertEqual(review.data_provenance, DataProvenance.REAL)

        real_event.data_provenance = DataProvenance.DEMO
        with self.assertRaisesRegex(ValueError, "immuable"):
            real_event.save()

        with self.assertRaisesRegex(ValueError, "immuable"):
            Evenement.objects.filter(pk=real_event.pk).update(data_provenance=DataProvenance.DEMO)
        real_event.data_provenance = DataProvenance.DEMO
        with self.assertRaisesRegex(ValueError, "immuable"):
            Evenement.objects.bulk_update([real_event], ["data_provenance"])

    def test_explicit_real_provenance_cannot_override_demo_or_unknown_source(self):
        demo = self.make_user("explicit-demo-source", User.Role.ORGANISATEUR, demo=True)
        unknown = self.make_user(
            "explicit-unknown-source", User.Role.ORGANISATEUR, provenance=DataProvenance.UNKNOWN
        )
        for organizer, title in ((demo, "Fausse provenance démo"), (unknown, "Fausse provenance inconnue")):
            with self.assertRaisesRegex(ValueError, "source réelle établie"):
                Evenement.objects.create(
                    organisateur=organizer,
                    titre=title,
                    date_evenement=timezone.now() - timedelta(days=1),
                    lieu="Lieu",
                    ville="Tunis",
                    capacite=10,
                    data_provenance=DataProvenance.REAL,
                )

    def test_generic_user_creation_is_unknown_and_real_creation_is_explicit(self):
        generic = User.objects.create_user(
            email="generic@provenance.example.test", password="TestPass123!", role=User.Role.CITOYEN
        )
        trusted = User.objects.create_real_user(
            email="registration@provenance.example.test", password="TestPass123!", role=User.Role.CITOYEN
        )
        self.assertEqual(generic.data_provenance, DataProvenance.UNKNOWN)
        self.assertEqual(trusted.data_provenance, DataProvenance.REAL)
        self.assertEqual(provenance_of(SimpleNamespace(is_demo=False)), DataProvenance.UNKNOWN)

        generic.is_demo = True
        generic.save(update_fields=["is_demo"])
        self.assertEqual(generic.data_provenance, DataProvenance.UNKNOWN)
        event = self.make_event(generic, "Objet créé après le passage en démo")
        self.assertEqual(event.data_provenance, DataProvenance.DEMO)

        trusted.is_demo = True
        trusted.save(update_fields=["is_demo"])
        self.assertEqual(trusted.data_provenance, DataProvenance.REAL)
        self.assertEqual(self.make_event(trusted, "Objet après changement de drapeau").data_provenance, DataProvenance.DEMO)

    def test_provenance_migration_keeps_preexisting_rows_unknown(self):
        migration = import_module(
            "api.migrations.0024_attendancedecision_data_provenance_and_more"
        ).Migration
        additions = [
            operation for operation in migration.operations
            if getattr(operation, "name", None) == "data_provenance"
        ]
        self.assertEqual(len(additions), 10)
        self.assertTrue(all(operation.field.default == DataProvenance.UNKNOWN for operation in additions))

    def test_seed_commands_create_demo_accounts_at_insert(self):
        from django.core.management import call_command

        call_command("seed_demo", verbosity=0)
        call_command("seed_publications", verbosity=0)

        nour = User.objects.get(email="nour.saada@example.tn")
        extra_seed = User.objects.get(email="sana.kefi@example.tn")
        self.assertTrue(nour.is_demo)
        self.assertTrue(extra_seed.is_demo)
        self.assertEqual(nour.data_provenance, DataProvenance.DEMO)
        self.assertEqual(extra_seed.data_provenance, DataProvenance.DEMO)

    def test_demo_and_unknown_sources_are_excluded_from_all_real_extractors(self):
        real_organizer = self.make_user("real-orga", User.Role.ORGANISATEUR)
        demo_organizer = self.make_user("demo-orga", User.Role.ORGANISATEUR, demo=True)
        unknown_organizer = self.make_user(
            "unknown-orga", User.Role.ORGANISATEUR, provenance=DataProvenance.UNKNOWN
        )
        real_citizen = self.make_user("real-person", User.Role.CITOYEN)
        real_absent_citizen = self.make_user("real-absent-person", User.Role.CITOYEN)
        demo_citizen = self.make_user("demo-person", User.Role.CITOYEN, demo=True)
        unknown_citizen = self.make_user(
            "unknown-person", User.Role.CITOYEN, provenance=DataProvenance.UNKNOWN
        )

        real_event = self.make_event(real_organizer, "Événement réel")
        demo_event = self.make_event(demo_organizer, "Événement démo")
        unknown_event = self.make_event(unknown_organizer, "Événement origine inconnue")
        events = ((real_event, real_organizer, real_citizen),
                  (demo_event, demo_organizer, demo_citizen),
                  (unknown_event, unknown_organizer, unknown_citizen))

        for event, organizer, citizen in events:
            participation = self.add_accepted_participation(citizen, event, present=True)
            self.add_closure(event, organizer)
            attempt = self.add_successful_attempt(organizer, citizen, event, participation)
            if event == real_event:
                QRBehaviorReview.objects.create(
                    attempt=attempt,
                    decision=QRBehaviorReview.Decision.UNUSUAL,
                    reviewed_by=demo_organizer,
                )

        real_absent = self.add_accepted_participation(real_absent_citizen, real_event, present=False)
        AttendanceDecision.objects.create(
            participation=real_absent,
            action=AttendanceDecision.Action.ABSENCE_CONFIRMED,
            reason=AttendanceDecision.Reason.ORGANIZER_CONFIRMATION,
            decided_by=real_organizer,
            decided_at=real_event.date_evenement + timedelta(hours=4),
        )
        EventRegistrationClosure.objects.create(
            event=real_event,
            closed_by=real_organizer,
            closed_at=real_event.date_evenement - timedelta(days=1),
            event_date_at_close=real_event.date_evenement,
            capacity_at_close=real_event.capacite,
            city_at_close=real_event.ville,
            campaign_category_at_close="",
            has_campaign_at_close=False,
            accepted_count_at_close=2,
            accepted_real_count_at_close=2,
            accepted_demo_count_at_close=0,
            accepted_unknown_count_at_close=0,
        )

        attendance = extract_attendance_outcomes()
        capacity_rows = capacity.extract_dataset()
        qr_rows = qr_security.extract_dataset()
        insight_event = self.make_event(real_organizer, "Future insight event", offset_days=10)
        insight_rows = organizer_insights.extract_dataset()

        self.assertEqual(len(attendance["samples"]), 2)
        self.assertEqual({row["label"] for row in attendance["samples"]}, {0, 1})
        self.assertEqual(len(capacity_rows), 1)
        self.assertEqual(capacity_rows[0]["event_group"], real_event.pk)
        self.assertEqual(qr_rows["attempts"], 1)
        self.assertEqual(qr_rows["samples"][0]["target_id"], real_event.pk)
        self.assertEqual(qr_rows["reviewed_groups"], 0)
        self.assertEqual([row["event_id"] for row in insight_rows], [insight_event.pk])

    def test_prior_attendance_feature_requires_real_linked_qr_provenance(self):
        organizer = self.make_user("history-organizer", User.Role.ORGANISATEUR)
        citizen = self.make_user("history-citizen", User.Role.CITOYEN)
        unknown_citizen = self.make_user(
            "history-unknown", User.Role.CITOYEN, provenance=DataProvenance.UNKNOWN
        )
        old_event = self.make_event(organizer, "Ancien événement", offset_days=-10)
        verified = self.add_accepted_participation(citizen, old_event, present=True)
        self.add_successful_attempt(organizer, citizen, old_event, verified)
        unproven = self.add_accepted_participation(unknown_citizen, old_event, present=True)
        self.add_successful_attempt(organizer, unknown_citizen, old_event, unproven)

        upcoming = self.make_event(organizer, "Événement futur", offset_days=10)
        current = DemandeParticipationEvenement.objects.create(
            utilisateur=citizen,
            evenement=upcoming,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
        )
        snapshot = capture_attendance_feature_snapshot(current, captured_at=timezone.now())

        self.assertEqual(snapshot.prior_verified_attendances, 1)

    def test_review_cannot_be_replaced_across_provenance_boundaries(self):
        organizer = self.make_user("review-real-organizer", User.Role.ORGANISATEUR)
        demo_reviewer = self.make_user("review-demo-organizer", User.Role.ORGANISATEUR, demo=True)
        event = self.make_event(organizer, "Revue QR")
        attempt = QRValidationAttempt.objects.create(
            scanner=organizer,
            scanner_is_demo=False,
            participant_is_demo=False,
            target_type=QRValidationAttempt.TargetType.EVENEMENT,
            evenement=event,
            qr_fingerprint="b" * 64,
            succeeded=False,
            reason=QRValidationAttempt.Reason.ALREADY_USED,
        )
        original = qr_security.review_attempt(
            attempt=attempt, reviewer=organizer, decision=QRBehaviorReview.Decision.EXPECTED
        )

        with self.assertRaisesRegex(ValueError, "autre provenance"):
            qr_security.review_attempt(
                attempt=attempt, reviewer=demo_reviewer, decision=QRBehaviorReview.Decision.UNUSUAL
            )

        original.refresh_from_db()
        self.assertEqual(original.decision, QRBehaviorReview.Decision.EXPECTED)
        self.assertEqual(original.data_provenance, DataProvenance.REAL)

    def test_real_history_of_an_account_now_marked_demo_is_excluded_from_all_extractors(self):
        organizer = self.make_user("converted-real-organizer", User.Role.ORGANISATEUR)
        citizen = self.make_user("converted-real-citizen", User.Role.CITOYEN)
        event = self.make_event(organizer, "Événement dont l'accès a changé")
        participation = self.add_accepted_participation(citizen, event, present=True)
        self.add_closure(event, organizer)
        self.add_successful_attempt(organizer, citizen, event, participation)
        EventRegistrationClosure.objects.create(
            event=event,
            closed_by=organizer,
            closed_at=event.date_evenement - timedelta(days=1),
            event_date_at_close=event.date_evenement,
            capacity_at_close=event.capacite,
            city_at_close=event.ville,
            campaign_category_at_close="",
            has_campaign_at_close=False,
            accepted_count_at_close=1,
            accepted_real_count_at_close=1,
            accepted_demo_count_at_close=0,
            accepted_unknown_count_at_close=0,
        )

        citizen.is_demo = True
        citizen.save(update_fields=["is_demo"])

        self.assertEqual(extract_attendance_outcomes()["samples"], [])
        self.assertEqual(capacity.extract_dataset(), [])
        self.assertEqual(qr_security.extract_dataset(organizer=organizer)["attempts"], 0)
