"""Tests des aides à la rédaction de campagne (travail de Mariem) :
comparaison avec les campagnes existantes et suggestion d'articles.

Les tests qui utilisent les modèles sont ignorés si sentence-transformers /
scikit-learn ne sont pas installés (installation lourde, PyTorch).
"""
import importlib.util
import unittest
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APITestCase

from api.components.campagne.suggestion_besoins import entrainer_modele_besoins
from api.models import Campagne, Utilisateur

MDP = "TestPassword123!"
COMPARER = "/api/campagnes/comparer/"
SUGGERER = "/api/campagnes/suggerer-besoins/"

SKLEARN = importlib.util.find_spec("sklearn") is not None
SENTENCE_TRANSFORMERS = importlib.util.find_spec("sentence_transformers") is not None


class CampagnesIATests(APITestCase):
    def setUp(self):
        entrainer_modele_besoins.cache_clear()
        self.addCleanup(entrainer_modele_besoins.cache_clear)
        self.organisateur = Utilisateur.objects.create_user(
            email="orga-ia@example.test", password=MDP, first_name="Orga", last_name="IA", role="organisateur"
        )
        self.citoyen = Utilisateur.objects.create_user(
            email="citoyen-ia@example.test", password=MDP, first_name="Cit", last_name="IA", role="citoyen"
        )

    def campagne(self, titre, description, categorie, besoins=(), statut=Campagne.Statut.EN_COURS):
        return Campagne.objects.create(
            organisateur=self.organisateur,
            titre=titre,
            description=description,
            categorie=categorie,
            date_debut="2026-11-26",
            date_fin="2026-12-31",
            objectif_montant=Decimal("1000.000"),
            statut=statut,
            besoins=[list(b) for b in besoins],
        )

    def creer_catalogue(self):
        self.ecole = self.campagne(
            "Fournitures scolaires pour la rentrée",
            "Offrir des cartables et des cahiers aux enfants de l'école du village.",
            "Éducation",
            [("Cartables", "40"), ("Cahiers", "200")],
        )
        self.livres = self.campagne(
            "Une bibliothèque pour l'école",
            "Collecte de livres et de cahiers pour les élèves de l'école primaire.",
            "Éducation",
            [("Livres", "300"), ("Cahiers", "100")],
        )
        self.plage = self.campagne(
            "Nettoyage de la plage",
            "Des bénévoles ramassent les déchets sur la plage avec des sacs et des gants.",
            "Environnement",
            [("Sacs poubelle", "200"), ("Gants", "80")],
        )
        # Le modèle de Mariem exige qu'un article soit présent dans au moins
        # deux campagnes ET absent d'au moins deux autres : il faut 4 exemples.
        self.foret = self.campagne(
            "Reboisement de la forêt",
            "Planter des arbres et ramasser les déchets en forêt avec des gants.",
            "Environnement",
            [("Gants", "50"), ("Plants", "300")],
        )
        self.brouillon = self.campagne(
            "Cartables oubliés", "Brouillon non publié sur l'école.", "Éducation",
            [("Cartables", "5")], statut=Campagne.Statut.BROUILLON,
        )

    # --- comparer ----------------------------------------------------------
    @unittest.skipUnless(SENTENCE_TRANSFORMERS, "sentence-transformers non installé")
    def test_comparer_classe_la_campagne_la_plus_proche_en_premier(self):
        self.creer_catalogue()
        self.client.force_authenticate(self.organisateur)
        reponse = self.client.post(COMPARER, {
            "titre": "Cartables pour les écoliers",
            "description": "Nous collectons des cartables et des cahiers pour les enfants de l'école.",
            "categorie": "Éducation",
        }, format="json")

        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        ids = [r["id"] for r in reponse.data]
        self.assertEqual(ids[0], self.ecole.id)
        self.assertIn(ids[-1], (self.plage.id, self.foret.id))
        self.assertNotIn(self.brouillon.id, ids, "seules les campagnes en cours sont comparées")
        for r in reponse.data:
            self.assertTrue(0 <= r["similarite"] <= 100)
        self.assertGreater(reponse.data[0]["similarite"], reponse.data[-1]["similarite"])

    @unittest.skipUnless(SENTENCE_TRANSFORMERS, "sentence-transformers non installé")
    def test_comparer_exclut_la_campagne_elle_meme(self):
        self.creer_catalogue()
        self.client.force_authenticate(self.organisateur)
        reponse = self.client.post(COMPARER, {
            "campagne_id": self.ecole.id, "titre": self.ecole.titre, "description": self.ecole.description,
        }, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertNotIn(self.ecole.id, [r["id"] for r in reponse.data])

    def test_comparer_sans_autre_campagne_renvoie_liste_vide(self):
        self.client.force_authenticate(self.organisateur)
        reponse = self.client.post(COMPARER, {"titre": "Test", "description": "Rien"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertEqual(reponse.data, [])

    def test_comparer_valide_les_champs(self):
        self.client.force_authenticate(self.organisateur)
        reponse = self.client.post(COMPARER, {"titre": ""}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)

    def test_comparer_reserve_aux_organisateurs(self):
        self.client.force_authenticate(self.citoyen)
        reponse = self.client.post(COMPARER, {"titre": "x", "description": "y"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(None)
        reponse = self.client.post(COMPARER, {"titre": "x", "description": "y"}, format="json")
        self.assertIn(reponse.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    # --- suggérer des besoins ---------------------------------------------
    @unittest.skipUnless(SKLEARN, "scikit-learn non installé")
    def test_suggerer_propose_les_articles_des_campagnes_proches(self):
        self.creer_catalogue()
        self.client.force_authenticate(self.organisateur)
        reponse = self.client.post(SUGGERER, {
            "titre": "Rentrée scolaire",
            "description": "Des cahiers et des cartables pour les enfants de l'école.",
        }, format="json")

        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        articles = [r["article"] for r in reponse.data]
        self.assertNotIn("gants", articles)
        self.assertLessEqual(len(articles), 3)
        for r in reponse.data:
            self.assertTrue(50 <= r["score"] <= 100)

    @unittest.skipUnless(SKLEARN, "scikit-learn non installé")
    def test_suggerer_sans_exemples_renvoie_422(self):
        self.campagne("Seule", "Une seule campagne avec besoins", "Test", [("Gants", "1")])
        self.client.force_authenticate(self.organisateur)
        reponse = self.client.post(SUGGERER, {"titre": "a", "description": "b"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertIn("exemples", reponse.data["detail"])

    @unittest.skipIf(SKLEARN, "scikit-learn est installé")
    def test_suggerer_sans_scikit_learn_renvoie_503(self):
        self.creer_catalogue()
        self.client.force_authenticate(self.organisateur)
        reponse = self.client.post(SUGGERER, {"titre": "a", "description": "b"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_suggerer_reserve_aux_organisateurs(self):
        self.client.force_authenticate(self.citoyen)
        reponse = self.client.post(SUGGERER, {"titre": "a", "description": "b"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_403_FORBIDDEN)


class SeedDemoCampagnesTests(APITestCase):
    def test_seed_remplit_ville_et_besoins_et_rattrape_les_anciennes_campagnes(self):
        call_command("seed_demo", stdout=StringIO())
        sans_ville = Campagne.objects.filter(ville="")
        self.assertFalse(sans_ville.exists(), "toutes les campagnes de démo doivent apparaître sur la carte")
        self.assertTrue(all(c.besoins for c in Campagne.objects.all()))

        # Ancien seed : ville vide. Un nouveau passage complète sans écraser.
        Campagne.objects.filter(titre="Un cartable pour chaque rêve").update(ville="", besoins=[])
        Campagne.objects.filter(titre="Nos plages, notre héritage").update(ville="Monastir")
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Campagne.objects.get(titre="Un cartable pour chaque rêve").ville, "Sfax")
        self.assertTrue(Campagne.objects.get(titre="Un cartable pour chaque rêve").besoins)
        self.assertEqual(Campagne.objects.get(titre="Nos plages, notre héritage").ville, "Monastir")
