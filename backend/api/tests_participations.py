from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
from io import StringIO

from django.core.management import call_command
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from api.models import (
    Campagne,
    DemandeParticipationCampagne,
    DemandeParticipationEvenement,
    Evenement,
    Utilisateur,
)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="no-reply@moubedra.tn",
    FRONTEND_URL="http://localhost:5174",
)
class ParticipationCrudTests(APITestCase):
    def setUp(self):
        self.organisateur = Utilisateur.objects.create_user(
            email="orga@test.tn",
            password="TestPassword2026!",
            role=Utilisateur.Role.ORGANISATEUR,
        )
        self.citoyen = Utilisateur.objects.create_user(
            email="citoyen@test.tn",
            password="TestPassword2026!",
            role=Utilisateur.Role.CITOYEN,
        )
        self.autre_citoyen = Utilisateur.objects.create_user(
            email="autre@test.tn",
            password="TestPassword2026!",
            role=Utilisateur.Role.CITOYEN,
        )
        self.campagne = Campagne.objects.create(
            organisateur=self.organisateur,
            titre="Campagne test",
            description="Description test",
            categorie="education",
            date_debut=date.today(),
            date_fin=date.today() + timedelta(days=30),
            objectif_montant=1000,
            statut=Campagne.Statut.EN_COURS,
        )
        self.evenement = Evenement.objects.create(
            organisateur=self.organisateur,
            campagne=self.campagne,
            titre="Événement test",
            description="Description test",
            date_evenement=timezone.now() + timedelta(days=7),
            lieu="Tunis",
            ville="Tunis",
            capacite=2,
            statut=Evenement.Statut.PLANIFIE,
        )

    def test_create_duplicate_campaign_participation(self):
        self.client.force_authenticate(self.citoyen)
        url = "/api/participations/campagnes/"
        payload = {
            "campagne": self.campagne.id,
            "type": "benevole",
            "motif": "Je souhaite aider régulièrement.",
            "nom": "Saada",
            "prenom": "Nour",
            "telephone": "+216 22 333 444",
            "cin": "12345678",
            "adresse": "12 rue Habib Bourguiba, Tunis",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        duplicate = self.client.post(url, {**payload, "motif": "Deuxième demande complète."}, format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(DemandeParticipationCampagne.objects.count(), 1)

    def test_organizer_can_accept_and_citizen_can_cancel_event_participation(self):
        participation = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citoyen,
            evenement=self.evenement,
            type="benevole",
            motif="Disponible",
        )

        self.client.force_authenticate(self.organisateur)
        response = self.client.post(
            f"/api/participations/evenements/{participation.id}/traiter/",
            {"action": "accepter"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        participation.refresh_from_db()
        self.assertEqual(participation.statut, "acceptee")
        self.citoyen.refresh_from_db()
        self.assertEqual(self.citoyen.points, 20)
        self.assertEqual(response.data["points_gagnes"], 20)
        self.assertTrue(response.data["email_envoye"])
        self.assertEqual(response.data["email_mode"], "test")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Lieu : Tunis", mail.outbox[0].body)
        self.assertIn("http://localhost:5174/espace/participations", mail.outbox[0].body)

        duplicate = self.client.post(
            f"/api/participations/evenements/{participation.id}/traiter/",
            {"action": "accepter"},
            format="json",
        )
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)
        self.citoyen.refresh_from_db()
        self.assertEqual(self.citoyen.points, 20)
        self.assertEqual(len(mail.outbox), 1)

        self.client.force_authenticate(self.citoyen)
        cancel = self.client.delete(f"/api/participations/evenements/{participation.id}/")
        self.assertEqual(cancel.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(DemandeParticipationEvenement.objects.filter(pk=participation.pk).exists())

    def test_campaign_organizer_can_accept_participation(self):
        participation = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citoyen,
            campagne=self.campagne,
            type="benevole",
            motif="Disponible.",
        )
        self.client.force_authenticate(self.organisateur)

        response = self.client.post(
            f"/api/participations/campagnes/{participation.id}/traiter/",
            {"statut": "acceptee"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        participation.refresh_from_db()
        self.assertEqual(participation.statut, "acceptee")
        self.citoyen.refresh_from_db()
        self.assertEqual(self.citoyen.points, 20)
        self.assertTrue(response.data["email_envoye"])
        self.assertEqual(response.data["email_mode"], "test")
        self.assertIn("Campagne test", mail.outbox[0].body)
        self.assertIn("Participant :", mail.outbox[0].body)

    def test_confirmation_email_uses_console_backend_without_smtp(self):
        participation = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citoyen,
            campagne=self.campagne,
        )
        self.client.force_authenticate(self.organisateur)
        sortie = StringIO()

        with override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend"):
            with redirect_stdout(sortie):
                response = self.client.post(
                    f"/api/participations/campagnes/{participation.id}/traiter/",
                    {"statut": "acceptee"},
                    format="json",
                )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["email_envoye"])
        self.assertEqual(response.data["email_mode"], "test")
        self.assertIn("Subject: Confirmation de votre participation - Campagne test", sortie.getvalue())
        self.assertIn("Retrouvez votre espace personnel ici", sortie.getvalue())

    def test_campaign_qr_pointage_and_presence_history(self):
        participation = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citoyen,
            campagne=self.campagne,
        )

        self.client.force_authenticate(self.citoyen)
        qr_response = self.client.get(f"/api/participations/campagnes/{participation.id}/qr_code/")
        self.assertEqual(qr_response.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.force_authenticate(self.organisateur)
        accepted = self.client.post(
            f"/api/participations/campagnes/{participation.id}/traiter/",
            {"statut": "acceptee"},
            format="json",
        )
        self.assertEqual(accepted.status_code, status.HTTP_200_OK)
        self.assertIsNone(accepted.data["code_qr"])
        participation.refresh_from_db()

        self.client.force_authenticate(self.citoyen)
        qr_response = self.client.get(f"/api/participations/campagnes/{participation.id}/qr_code/")
        self.assertEqual(qr_response.status_code, status.HTTP_200_OK)
        self.assertEqual(qr_response.data["code_qr"], str(participation.code_qr))
        self.assertEqual(qr_response.data["lieu"], self.campagne.point_collecte or self.campagne.ville)
        self.client.force_authenticate(self.organisateur)
        organizer_list = self.client.get("/api/participations/campagnes/")
        organizer_row = next(row for row in organizer_list.data["results"] if row["id"] == participation.id)
        self.assertIsNone(organizer_row["code_qr"])
        self.client.force_authenticate(self.citoyen)
        self.assertEqual(
            self.client.get("/api/participations/campagnes/presences/").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(self.client.get("/api/participations/campagnes/presences/").data["count"], 0)

        other_organisateur = Utilisateur.objects.create_user(
            email="autre-org@test.tn",
            password="TestPassword2026!",
            role=Utilisateur.Role.ORGANISATEUR,
        )
        self.client.force_authenticate(other_organisateur)
        forbidden = self.client.post(
            "/api/participations/campagnes/verify-qr/",
            {"code_qr": str(participation.code_qr)},
            format="json",
        )
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.organisateur)
        checkin = self.client.post(
            "/api/participations/campagnes/verify-qr/",
            {"code_qr": str(participation.code_qr)},
            format="json",
        )
        self.assertEqual(checkin.status_code, status.HTTP_200_OK)
        self.assertTrue(checkin.data["valide"])
        self.assertTrue(checkin.data["participation"]["presence_validee"])
        self.assertIsNotNone(checkin.data["date_arrivee"])

        duplicate = self.client.post(
            "/api/participations/campagnes/verify-qr/",
            {"code_qr": str(participation.code_qr)},
            format="json",
        )
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)

        history = self.client.get(
            "/api/participations/campagnes/presences/",
            {"campagne": self.campagne.id},
        )
        self.assertEqual(history.status_code, status.HTTP_200_OK)
        self.assertEqual(history.data["count"], 1)
        self.assertEqual(history.data["results"][0]["id"], participation.id)
        self.assertTrue(history.data["results"][0]["presence_validee"])

    def test_campaign_organizer_sees_pending_participation(self):
        self.client.force_authenticate(self.citoyen)
        created = self.client.post(
            "/api/participations/campagnes/",
            {
                "campagne": self.campagne.id,
                "type": "benevole",
                "motif": "Disponible pour cette campagne.",
                "nom": "Saada",
                "prenom": "Nour",
                "telephone": "22333444",
                "cin": "12345678",
                "adresse": "12 rue Habib Bourguiba, Tunis",
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.client.force_authenticate(self.organisateur)

        response = self.client.get(
            "/api/participations/campagnes/",
            {"statut": "en_attente"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        self.assertEqual([row["id"] for row in rows], [created.data["id"]])

    def test_event_organizer_sees_pending_participation(self):
        self.client.force_authenticate(self.citoyen)
        created = self.client.post(
            "/api/participations/evenements/",
            {
                "evenement": self.evenement.id,
                "type": "benevole",
                "motif": "Disponible pour cet événement.",
                "nom": "Saada",
                "prenom": "Nour",
                "telephone": "22333444",
                "cin": "12345678",
                "adresse": "12 rue Habib Bourguiba, Tunis",
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.client.force_authenticate(self.organisateur)

        response = self.client.get(
            "/api/participations/evenements/",
            {"statut": "en_attente"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        self.assertEqual([row["id"] for row in rows], [created.data["id"]])

    def test_participation_list_filters_status_and_request_date(self):
        ancienne = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citoyen,
            evenement=self.evenement,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
        )
        recente = DemandeParticipationEvenement.objects.create(
            utilisateur=self.autre_citoyen,
            evenement=self.evenement,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
        )
        DemandeParticipationEvenement.objects.filter(pk=ancienne.pk).update(
            date_demande=timezone.make_aware(datetime(2025, 1, 1))
        )
        DemandeParticipationEvenement.objects.filter(pk=recente.pk).update(
            date_demande=timezone.make_aware(datetime(2026, 1, 1))
        )
        DemandeParticipationEvenement.objects.create(
            utilisateur=self.autre_citoyen,
            evenement=Evenement.objects.create(
                organisateur=self.organisateur,
                titre="Autre événement",
                date_evenement=timezone.now() + timedelta(days=8),
                lieu="Tunis",
                capacite=2,
            ),
            statut=DemandeParticipationEvenement.Statut.REFUSEE,
        )
        self.client.force_authenticate(self.organisateur)

        response = self.client.get(
            "/api/participations/evenements/",
            {
                "perimetre": "recues",
                "statut": "acceptee",
                "date_demande__date__gte": "2025-12-31",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([row["id"] for row in response.data["results"]], [recente.id])
        self.assertNotIn(ancienne.id, [row["id"] for row in response.data["results"]])

    def test_profile_badges_use_verified_presence_thresholds(self):
        for index in range(5):
            event = Evenement.objects.create(
                organisateur=self.organisateur,
                titre=f"Événement badge {index}",
                date_evenement=timezone.now() + timedelta(days=index + 1),
                lieu="Tunis",
                capacite=10,
            )
            DemandeParticipationEvenement.objects.create(
                utilisateur=self.citoyen,
                evenement=event,
                statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
                date_arrivee=timezone.now(),
            )

        self.client.force_authenticate(self.citoyen)
        response = self.client.get("/api/utilisateurs/moi/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["presences_validees"], 5)
        self.assertEqual(
            [badge["label"] for badge in response.data["badges"]],
            ["Bénévole actif", "Ambassadeur solidaire"],
        )

    def test_cancelled_participations_can_be_submitted_again(self):
        self.client.force_authenticate(self.citoyen)
        campaign_cancelled = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citoyen,
            campagne=self.campagne,
            statut=DemandeParticipationCampagne.Statut.ANNULEE,
        )

        payload = {
            "type": "benevole",
            "motif": "Je souhaite aider pendant cette action.",
            "nom": "Saada",
            "prenom": "Nour",
            "telephone": "22333444",
            "cin": "12345678",
            "adresse": "12 rue Habib Bourguiba, Tunis",
        }
        campaign_response = self.client.post(
            "/api/participations/campagnes/",
            {**payload, "campagne": self.campagne.id},
            format="json",
        )

        self.assertEqual(campaign_response.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(campaign_response.data["id"], campaign_cancelled.id)

    def test_cancellation_removes_requests_from_organizer_pending_lists(self):
        event_participation = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citoyen,
            evenement=self.evenement,
        )
        campaign_participation = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citoyen,
            campagne=self.campagne,
        )

        self.client.force_authenticate(self.organisateur)
        event_list = self.client.get(
            "/api/participations/evenements/",
            {"evenement": self.evenement.id, "statut": "en_attente"},
        )
        campaign_list = self.client.get(
            "/api/participations/campagnes/",
            {"campagne": self.campagne.id, "statut": "en_attente"},
        )
        self.assertIn(event_participation.id, [row["id"] for row in event_list.data["results"]])
        self.assertIn(campaign_participation.id, [row["id"] for row in campaign_list.data["results"]])

        self.client.force_authenticate(self.citoyen)
        self.client.delete(f"/api/participations/evenements/{event_participation.id}/")
        self.client.post(f"/api/participations/campagnes/{campaign_participation.id}/annuler/", {}, format="json")

        self.client.force_authenticate(self.organisateur)
        event_list = self.client.get(
            "/api/participations/evenements/",
            {"evenement": self.evenement.id, "statut": "en_attente"},
        )
        campaign_list = self.client.get(
            "/api/participations/campagnes/",
            {"campagne": self.campagne.id, "statut": "en_attente"},
        )
        self.assertNotIn(event_participation.id, [row["id"] for row in event_list.data["results"]])
        self.assertNotIn(campaign_participation.id, [row["id"] for row in campaign_list.data["results"]])

    def test_demo_participation_targets_keep_their_organizers(self):
        call_command("seed_demo", stdout=StringIO())

        campaign = Campagne.objects.get(titre="Un toit sûr après les pluies")
        event = Evenement.objects.get(titre="Distribution de couvertures")
        self.assertEqual(campaign.organisateur.email, "hatem.jaziri@example.tn")
        self.assertEqual(event.campagne_id, campaign.id)
        self.assertEqual(event.organisateur_id, campaign.organisateur_id)

        cartable_event = Evenement.objects.get(titre="Un cartable, mille sourires")
        main_dans_la_main = Utilisateur.objects.get(email="contact@maindanslamain.tn")
        marwa = Utilisateur.objects.get(email="marwa.ltifi@example.tn")
        self.assertEqual(cartable_event.organisateur_id, main_dans_la_main.id)
        participation = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citoyen,
            evenement=cartable_event,
            type="benevole",
            motif="Je souhaite aider pendant la distribution.",
        )

        self.client.force_authenticate(main_dans_la_main)
        response = self.client.get("/api/participations/evenements/", {"statut": "en_attente"})
        rows = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        self.assertIn(participation.id, [row["id"] for row in rows])

        self.client.force_authenticate(marwa)
        response = self.client.get("/api/participations/evenements/", {"statut": "en_attente"})
        rows = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        self.assertNotIn(participation.id, [row["id"] for row in rows])
    def test_other_citizen_cannot_view_or_cancel_participation(self):
        participation = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citoyen,
            campagne=self.campagne,
            type="benevole",
        )

        self.client.force_authenticate(self.autre_citoyen)
        detail = self.client.get(f"/api/participations/campagnes/{participation.id}/")
        cancel = self.client.post(f"/api/participations/campagnes/{participation.id}/annuler/", {}, format="json")

        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(cancel.status_code, status.HTTP_404_NOT_FOUND)

    def test_event_capacity_is_enforced_on_acceptance(self):
        first = DemandeParticipationEvenement.objects.create(utilisateur=self.citoyen, evenement=self.evenement)
        second = DemandeParticipationEvenement.objects.create(utilisateur=self.autre_citoyen, evenement=self.evenement)

        self.client.force_authenticate(self.organisateur)
        for participation in (first, second):
            response = self.client.post(
                f"/api/participations/evenements/{participation.id}/traiter/",
                {"action": "accepter"},
                format="json",
            )
            if response.status_code == status.HTTP_409_CONFLICT:
                break
            self.assertEqual(response.status_code, status.HTTP_200_OK)

        accepted_count = DemandeParticipationEvenement.objects.filter(evenement=self.evenement, statut="acceptee").count()
        self.assertLessEqual(accepted_count, self.evenement.capacite)

    def test_owner_can_edit_pending_event_and_campaign_participations(self):
        event_participation = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citoyen,
            evenement=self.evenement,
            nom="Ancien",
            prenom="Nom",
            telephone="22333444",
            cin="12345678",
            adresse="Ancienne adresse, Tunis",
            motif="Ancien motif suffisamment long.",
        )
        campaign_participation = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citoyen,
            campagne=self.campagne,
            nom="Ancien",
            prenom="Nom",
            telephone="22333444",
            cin="12345678",
            adresse="Ancienne adresse, Tunis",
            motif="Ancien motif suffisamment long.",
        )
        payload = {
            "nom": "Saada",
            "prenom": "Nour",
            "telephone": "+216 22 333 444",
            "cin": "87654321",
            "adresse": "12 rue nouvelle, Tunis",
            "motif": "Je peux participer régulièrement.",
        }

        self.client.force_authenticate(self.citoyen)
        event_response = self.client.patch(
            f"/api/participations/evenements/{event_participation.id}/",
            payload,
            format="json",
        )
        campaign_response = self.client.patch(
            f"/api/participations/campagnes/{campaign_participation.id}/",
            payload,
            format="json",
        )

        self.assertEqual(event_response.status_code, status.HTTP_200_OK)
        self.assertEqual(campaign_response.status_code, status.HTTP_200_OK)
        event_participation.refresh_from_db()
        campaign_participation.refresh_from_db()
        self.assertEqual(event_participation.nom, "Saada")
        self.assertEqual(campaign_participation.cin, "87654321")
        self.assertEqual(event_participation.statut, "en_attente")
        self.assertEqual(campaign_participation.statut, "en_attente")

        self.client.force_authenticate(self.organisateur)
        event_requests = self.client.get(
            "/api/participations/evenements/",
            {"evenement": self.evenement.id, "statut": "en_attente"},
        )
        campaign_requests = self.client.get(
            "/api/participations/campagnes/",
            {"campagne": self.campagne.id, "statut": "en_attente"},
        )
        event_rows = event_requests.data.get("results", event_requests.data)
        campaign_rows = campaign_requests.data.get("results", campaign_requests.data)
        self.assertEqual(event_rows[0]["nom"], "Saada")
        self.assertEqual(event_rows[0]["motif"], payload["motif"])
        self.assertEqual(campaign_rows[0]["cin"], "87654321")

    def test_processed_participation_cannot_be_edited(self):
        participation = DemandeParticipationEvenement.objects.create(
            utilisateur=self.citoyen,
            evenement=self.evenement,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
        )
        self.client.force_authenticate(self.citoyen)

        response = self.client.patch(
            f"/api/participations/evenements/{participation.id}/",
            {"motif": "Je souhaite changer ce motif."},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        participation.refresh_from_db()
        self.assertEqual(participation.motif, "")

    def test_event_participation_requires_valid_participant_details(self):
        self.client.force_authenticate(self.citoyen)
        base = {
            "evenement": self.evenement.id,
            "nom": "Saada",
            "prenom": "Nour",
            "telephone": "+216 22 333 444",
            "cin": "12345678",
            "adresse": "12 rue Habib Bourguiba, Tunis",
            "motif": "Je souhaite aider à l'organisation.",
        }
        for champ, valeur in (("cin", "1234"), ("telephone", "12"), ("nom", "S"), ("adresse", "x"), ("motif", "court")):
            response = self.client.post("/api/participations/evenements/", {**base, champ: valeur}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, champ)
            self.assertIn(champ, response.data)
        response = self.client.post("/api/participations/evenements/", base, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["cin"], "12345678")
        self.assertIsNone(response.data["code_qr"])  # QR généré seulement à l'acceptation
