from datetime import date, timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from api.models import Campagne, Don, DonMateriel, Utilisateur


class DonsTests(APITestCase):
    def setUp(self):
        self.organisateur = Utilisateur.objects.create_user(
            email="orga-dons@test.tn",
            password="TestPassword2026!",
            role=Utilisateur.Role.ORGANISATEUR,
        )
        self.autre_organisateur = Utilisateur.objects.create_user(
            email="autre-orga-dons@test.tn",
            password="TestPassword2026!",
            role=Utilisateur.Role.ORGANISATEUR,
        )
        self.donateur = Utilisateur.objects.create_user(
            email="donateur@test.tn",
            password="TestPassword2026!",
            first_name="Nour",
            last_name="Saada",
            role=Utilisateur.Role.CITOYEN,
        )
        self.campagne = Campagne.objects.create(
            organisateur=self.organisateur,
            titre="Cartables solidaires",
            description="Collecte de fournitures scolaires.",
            categorie="Éducation",
            date_debut=date.today(),
            date_fin=date.today() + timedelta(days=30),
            objectif_montant=1000,
            statut=Campagne.Statut.EN_COURS,
            besoins=[["Cartables", "10"], ["Trousses", "8"]],
        )
        self.don = Don.objects.create(
            donateur=self.donateur,
            campagne=self.campagne,
            montant="75.000",
            mode_paiement=Don.ModePaiement.D17,
            reference_paiement="MBD-2026-001",
        )
        self.client.force_authenticate(self.organisateur)

    def test_list_filters_amount_dates_status_campaign_and_search(self):
        response = self.client.get(
            "/api/dons/",
            {
                "montant_min": "50",
                "montant_max": "100",
                "date_debut": timezone.localdate().isoformat(),
                "date_fin": timezone.localdate().isoformat(),
                "statut": Don.Statut.EN_ATTENTE,
                "mode_paiement": Don.ModePaiement.D17,
                "campagne": self.campagne.id,
                "search": "MBD-2026-001",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertEqual(row["donateur_nom"], "Nour Saada")
        self.assertEqual(row["campagne_titre"], "Cartables solidaires")
        self.assertEqual(row["categorie"], "Éducation")

    def test_search_matches_donor_and_campaign_category(self):
        for term in ("Nour", "donateur@test.tn", "Éducation"):
            with self.subTest(term=term):
                response = self.client.get("/api/dons/", {"search": term})
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.data["count"], 1)

    def test_verification_requires_explicit_conformity_and_records_audit(self):
        url = f"/api/dons/{self.don.id}/verifier/"
        invalid = self.client.post(url, {"conforme": False}, format="json")
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)
        self.don.refresh_from_db()
        self.assertEqual(self.don.statut, Don.Statut.EN_ATTENTE)

        verified = self.client.post(
            url,
            {"conforme": True, "commentaire": "Référence et montant contrôlés."},
            format="json",
        )
        self.assertEqual(verified.status_code, status.HTTP_200_OK)
        self.don.refresh_from_db()
        self.assertEqual(self.don.statut, Don.Statut.CONFIRME)
        self.assertEqual(self.don.verifie_par, self.organisateur)
        self.assertIsNotNone(self.don.verifie_le)
        self.assertEqual(self.don.commentaire_verification, "Référence et montant contrôlés.")
        self.campagne.refresh_from_db()
        self.assertEqual(self.campagne.montant_collecte, 75)

        duplicate = self.client.post(url, {"conforme": True}, format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)
        self.campagne.refresh_from_db()
        self.assertEqual(self.campagne.montant_collecte, 75)

    def test_other_organizer_cannot_view_or_verify_donation(self):
        self.client.force_authenticate(self.autre_organisateur)
        response = self.client.post(
            f"/api/dons/{self.don.id}/verifier/",
            {"conforme": True},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_automatic_money_allocation_uses_soonest_eligible_deadline(self):
        urgent = Campagne.objects.create(
            organisateur=self.organisateur,
            titre="Échéance prioritaire",
            description="Campagne prioritaire.",
            categorie="Solidarité",
            date_debut=date.today(),
            date_fin=date.today() + timedelta(days=2),
            objectif_montant=500,
            statut=Campagne.Statut.EN_COURS,
        )
        self.client.force_authenticate(self.donateur)
        response = self.client.post(
            "/api/dons/",
            {
                "montant": "40.000",
                "mode_paiement": Don.ModePaiement.D17,
                "affectation_automatique": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["campagne"], urgent.id)
        self.assertIn("Échéance prioritaire", response.data["affectation_message"])

    def test_material_allocation_matches_campaign_need_and_can_be_verified(self):
        urgent = Campagne.objects.create(
            organisateur=self.organisateur,
            titre="Cartables urgents",
            description="Besoin matériel urgent.",
            categorie="Éducation",
            date_debut=date.today(),
            date_fin=date.today() + timedelta(days=1),
            objectif_montant=500,
            statut=Campagne.Statut.EN_COURS,
            besoins=[["Cartables", "5"]],
        )
        self.client.force_authenticate(self.donateur)
        response = self.client.post(
            "/api/dons-materiels/",
            {
                "articles": [{"article": "Cartables", "quantite": 2}],
                "etat": "Neuf",
                "remise": DonMateriel.Remise.POINT,
                "creneau": "Samedi matin",
                "affectation_automatique": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["campagne"], urgent.id)
        self.assertEqual(response.data["quantite"], 2)

        self.client.force_authenticate(self.organisateur)
        filtered = self.client.get(
            "/api/dons-materiels/",
            {"quantite_min": 2, "search": "Cartable"},
        )
        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        self.assertEqual(filtered.data["count"], 1)
        received = self.client.post(
            f"/api/dons-materiels/{response.data['id']}/verifier/",
            {"conforme": True, "commentaire": "Articles propres et complets."},
            format="json",
        )
        self.assertEqual(received.status_code, status.HTTP_200_OK)
        donation = DonMateriel.objects.get(pk=response.data["id"])
        self.assertEqual(donation.statut, DonMateriel.Statut.CONFIRME)
        self.assertEqual(donation.verifie_par, self.organisateur)

    def test_unmatched_auto_don_stays_pending_and_retries_when_campaign_is_published(self):
        self.campagne.statut = Campagne.Statut.CLOTUREE
        self.campagne.save(update_fields=["statut"])
        self.client.force_authenticate(self.donateur)
        response = self.client.post(
            "/api/dons/",
            {
                "montant": "25.000",
                "mode_paiement": Don.ModePaiement.D17,
                "affectation_automatique": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.data["campagne"])
        self.assertIn("conservé en attente", response.data["affectation_message"])

        material = self.client.post(
            "/api/dons-materiels/",
            {
                "articles": [{"article": "Trousses", "quantite": 2}],
                "etat": "Neuf",
                "remise": DonMateriel.Remise.POINT,
                "affectation_automatique": True,
            },
            format="json",
        )
        self.assertEqual(material.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(material.data["campagne"])

        new_campaign = Campagne.objects.create(
            organisateur=self.organisateur,
            titre="Nouvelle campagne prioritaire",
            description="Rouvre les affectations.",
            categorie="Éducation",
            date_debut=date.today(),
            date_fin=date.today() + timedelta(days=9),
            objectif_montant=100,
            statut=Campagne.Statut.BROUILLON,
            besoins=[["Trousses", "4"]],
        )
        self.client.force_authenticate(self.organisateur)
        published = self.client.post(f"/api/campagnes/{new_campaign.id}/publier/", format="json")
        self.assertEqual(published.status_code, status.HTTP_200_OK)
        donation = Don.objects.get(pk=response.data["id"])
        self.assertEqual(donation.campagne, new_campaign)
        material_donation = DonMateriel.objects.get(pk=material.data["id"])
        self.assertEqual(material_donation.campagne, new_campaign)
