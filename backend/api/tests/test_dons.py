"""Tests du module Dons (travail de May) : création, annulation, vérification par l'organisateur."""
from decimal import Decimal

from rest_framework import status
from rest_framework.test import APITestCase

from api.models import Campagne, Don, Utilisateur

MDP = "TestPassword123!"
DONS = "/api/dons/"


class DonTests(APITestCase):
    def setUp(self):
        self.donateur = Utilisateur.objects.create_user(
            email="donateur-test@example.test", password=MDP, first_name="Test", last_name="Donateur", role="citoyen"
        )
        self.autre = Utilisateur.objects.create_user(
            email="autre-test@example.test", password=MDP, first_name="Autre", last_name="Citoyen", role="citoyen"
        )
        self.organisateur = Utilisateur.objects.create_user(
            email="organisateur-test@example.test", password=MDP, first_name="Test", last_name="Organisateur",
            role="organisateur",
        )
        self.autre_organisateur = Utilisateur.objects.create_user(
            email="orga2-test@example.test", password=MDP, first_name="Autre", last_name="Orga", role="organisateur"
        )
        self.campagne = Campagne.objects.create(
            organisateur=self.organisateur,
            titre="Campagne de test",
            description="Campagne utilisée pour tester les dons",
            categorie="Test",
            date_debut="2026-11-26",
            date_fin="2026-12-31",
            objectif_montant=Decimal("1000.000"),
        )

    def creer_don(self, montant="50.500", mode="carte", user=None):
        self.client.force_authenticate(user or self.donateur)
        return self.client.post(DONS, {"campagne": self.campagne.pk, "montant": montant, "mode_paiement": mode}, format="json")

    def verifier(self, don_id, decision, user=None):
        self.client.force_authenticate(user or self.organisateur)
        return self.client.post(f"{DONS}{don_id}/verifier/", {"statut": decision}, format="json")

    def annuler(self, don_id, user=None):
        self.client.force_authenticate(user or self.donateur)
        return self.client.post(f"{DONS}{don_id}/annuler/", {}, format="json")

    # --- tests de May -------------------------------------------------------
    def test_creation_puis_annulation_d_un_don_en_attente(self):
        reponse = self.creer_don()
        self.assertEqual(reponse.status_code, status.HTTP_201_CREATED)
        self.assertEqual(reponse.data["statut"], Don.Statut.EN_ATTENTE)
        self.assertEqual(reponse.data["campagne_titre"], "Campagne de test")
        self.assertEqual(reponse.data["donateur_nom"], "Test Donateur")

        reponse = self.annuler(reponse.data["id"])
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertEqual(Don.objects.get().statut, Don.Statut.ANNULE)

    def test_confirmation_augmente_le_montant_une_seule_fois(self):
        don_id = self.creer_don(montant="125.750", mode="d17").data["id"]
        self.assertEqual(self.verifier(don_id, "confirme").status_code, status.HTTP_200_OK)
        # Une seconde confirmation est refusée et ne compte pas deux fois.
        self.assertEqual(self.verifier(don_id, "confirme").status_code, status.HTTP_400_BAD_REQUEST)
        self.campagne.refresh_from_db()
        self.assertEqual(Don.objects.get().statut, Don.Statut.CONFIRME)
        self.assertEqual(self.campagne.montant_collecte, Decimal("125.750"))

    def test_refus_ne_change_pas_le_montant(self):
        don_id = self.creer_don(montant="75.000", mode="especes").data["id"]
        self.assertEqual(self.verifier(don_id, "refuse").status_code, status.HTTP_200_OK)
        self.campagne.refresh_from_db()
        self.assertEqual(Don.objects.get().statut, Don.Statut.REFUSE)
        self.assertEqual(self.campagne.montant_collecte, Decimal("0.000"))

    # --- règles complémentaires ---------------------------------------------
    def test_montant_nul_ou_negatif_refuse(self):
        for montant in ("0", "-5.000"):
            reponse = self.creer_don(montant=montant)
            self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("montant", reponse.data)

    def test_un_don_traite_ne_peut_plus_etre_annule(self):
        don_id = self.creer_don().data["id"]
        self.verifier(don_id, "confirme")
        self.assertEqual(self.annuler(don_id).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Don.objects.get().statut, Don.Statut.CONFIRME)

    def test_seul_le_donateur_peut_annuler(self):
        don_id = self.creer_don().data["id"]
        # Un autre citoyen ne voit pas ce don : 404.
        self.assertEqual(self.annuler(don_id, user=self.autre).status_code, status.HTTP_404_NOT_FOUND)
        # L'organisateur voit le don mais ne peut pas l'annuler à la place du donateur.
        self.assertEqual(self.annuler(don_id, user=self.organisateur).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Don.objects.get().statut, Don.Statut.EN_ATTENTE)

    def test_seul_l_organisateur_de_la_campagne_peut_verifier(self):
        don_id = self.creer_don().data["id"]
        self.assertEqual(self.verifier(don_id, "confirme", user=self.donateur).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.verifier(don_id, "confirme", user=self.autre_organisateur).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(Don.objects.get().statut, Don.Statut.EN_ATTENTE)

    def test_decision_invalide(self):
        don_id = self.creer_don().data["id"]
        reponse = self.verifier(don_id, "annule")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("statut", reponse.data)

    def test_un_don_ne_se_modifie_ni_ne_se_supprime(self):
        don_id = self.creer_don().data["id"]
        url = f"{DONS}{don_id}/"
        self.assertEqual(self.client.patch(url, {"montant": "999.000"}, format="json").status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.put(url, {"montant": "999.000"}, format="json").status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(Don.objects.get().montant, Decimal("50.500"))

    def test_perimetre_mes_et_recus_pour_un_organisateur(self):
        self.creer_don()  # reçu sur la campagne de l'organisateur
        autre_campagne = Campagne.objects.create(
            organisateur=self.autre_organisateur, titre="Autre", description="Autre campagne", categorie="Test",
            date_debut="2026-11-26", date_fin="2026-12-31", objectif_montant=Decimal("500.000"),
        )
        self.client.force_authenticate(self.organisateur)
        self.client.post(DONS, {"campagne": autre_campagne.pk, "montant": "10.000", "mode_paiement": "carte"}, format="json")

        ids = lambda reponse: {d["campagne"] for d in reponse.data.get("results", reponse.data)}  # noqa: E731
        self.assertEqual(ids(self.client.get(DONS, {"perimetre": "mes"})), {autre_campagne.pk})
        self.assertEqual(ids(self.client.get(DONS, {"perimetre": "recus"})), {self.campagne.pk})
        self.assertEqual(ids(self.client.get(DONS)), {self.campagne.pk, autre_campagne.pk})

    def test_citoyen_ne_voit_que_ses_dons(self):
        self.creer_don()
        self.client.force_authenticate(self.autre)
        reponse = self.client.get(DONS)
        self.assertEqual(reponse.data.get("count", len(reponse.data)), 0)
