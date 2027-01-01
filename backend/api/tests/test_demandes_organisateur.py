"""Tests des demandes organisateur : règles métier, décision admin, justificatif privé et analyse IA."""
import io
import os
import shutil
import tempfile
from unittest import mock

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from api.components.demande_organisateur import analyse
from api.models import DemandeOrganisateur, Utilisateur

LISTE = "/api/demandes-organisateur/"
MOTIF = "Nettoyage des plages et ateliers de recyclage dans 6 écoles de Bizerte depuis 2019, avec 25 bénévoles réguliers."
TEXTE_RECEPISSE = "REPUBLIQUE TUNISIENNE RECEPISSE DE DECLARATION D'ASSOCIATION Association Club Environnement Bizerte Decret-loi 2011-88 Bizerte, le 12/03/2021"
STOCKAGE = tempfile.mkdtemp(prefix="moubedra-prive-tests-")


def creer(email, role=Utilisateur.Role.CITOYEN, **extra):
    return Utilisateur.objects.create_user(email=email, password="MotDePasse-Solide-2026", last_name="Test", role=role, **extra)


def image_png():
    tampon = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(tampon, "PNG")
    return SimpleUploadedFile("recepisse.png", tampon.getvalue(), content_type="image/png")


def pdf_minimal():
    return SimpleUploadedFile("jort.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf")


@override_settings(DEMANDE_ANALYSE_SYNCHRONE=True, STOCKAGE_PRIVE_ROOT=STOCKAGE)
class Base(APITestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(STOCKAGE, ignore_errors=True)

    def setUp(self):
        # Pas de vrai modèle dans les tests : OCR simulé, embeddings désactivés (repli sur l'orthographe).
        patch_ocr = mock.patch.object(analyse, "_ocr_image", return_value=TEXTE_RECEPISSE)
        patch_emb = mock.patch.object(analyse, "_embeddings", return_value=None)
        patch_ocr.start()
        patch_emb.start()
        self.addCleanup(patch_ocr.stop)
        self.addCleanup(patch_emb.stop)
        self.citoyen = creer("hela@example.tn")
        self.admin = creer("admin@example.tn", role=Utilisateur.Role.ADMIN)

    def deposer(self, user=None, **donnees):
        self.client.force_authenticate(user or self.citoyen)
        corps = {"nom_structure": "Club Environnement Bizerte", "motif": MOTIF, **donnees}
        return self.client.post(LISTE, corps, format="multipart")

    def traiter(self, demande_id, decision, message=""):
        self.client.force_authenticate(self.admin)
        return self.client.post(f"{LISTE}{demande_id}/traiter/", {"decision": decision, "message": message}, format="json")


class DepotTests(Base):
    def test_depot_avec_justificatif(self):
        reponse = self.deposer(justificatif=image_png())
        self.assertEqual(reponse.status_code, status.HTTP_201_CREATED, reponse.data)
        self.assertEqual(reponse.data["statut"], "en_attente")
        self.assertEqual(reponse.data["justificatif_nom"], "recepisse.png")
        self.assertNotIn("analyse", reponse.data)  # l'analyse IA est réservée aux admins
        self.assertNotIn("score_ia", reponse.data)

    def test_une_seule_demande_active(self):
        self.deposer()
        reponse = self.deposer()
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("déjà une demande", str(reponse.data))

    def test_organisateur_ne_peut_pas_demander(self):
        orga = creer("orga@example.tn", role=Utilisateur.Role.ORGANISATEUR)
        self.assertEqual(self.deposer(user=orga).status_code, status.HTTP_400_BAD_REQUEST)

    def test_presentation_trop_courte(self):
        reponse = self.deposer(motif="Je veux aider.")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("motif", reponse.data)

    def test_justificatif_mauvais_format_refuse(self):
        faux = SimpleUploadedFile("jort.pdf", b"pas un pdf", content_type="application/pdf")
        self.assertIn("justificatif", self.deposer(justificatif=faux).data)
        exe = SimpleUploadedFile("virus.exe", b"MZ...", content_type="application/octet-stream")
        self.assertIn("justificatif", self.deposer(justificatif=exe).data)

    @override_settings(DEMANDE_JUSTIFICATIF_MAX_MO=0)
    def test_justificatif_trop_lourd_refuse(self):
        self.assertIn("justificatif", self.deposer(justificatif=pdf_minimal()).data)

    def test_le_demandeur_ne_voit_que_ses_demandes(self):
        self.deposer()
        autre = creer("autre@example.tn")
        self.deposer(user=autre, nom_structure="Banque Alimentaire Sfax")
        self.client.force_authenticate(self.citoyen)
        self.assertEqual(self.client.get(LISTE).data["count"], 1)


class JustificatifPriveTests(Base):
    def test_justificatif_lisible_par_demandeur_et_admin_seulement(self):
        demande_id = self.deposer(justificatif=image_png()).data["id"]
        url = f"{LISTE}{demande_id}/justificatif/"
        self.client.force_authenticate(self.citoyen)
        reponse = self.client.get(url)
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertEqual(reponse["Content-Type"], "image/png")
        self.assertIn("no-store", reponse["Cache-Control"])
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)
        self.client.force_authenticate(creer("curieux@example.tn"))
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_pas_rangé_dans_media(self):
        demande = DemandeOrganisateur.objects.get(pk=self.deposer(justificatif=image_png()).data["id"])
        self.assertTrue(demande.justificatif.path.startswith(STOCKAGE))


class ModificationTests(Base):
    def test_completer_apres_infos_repasse_en_attente(self):
        demande_id = self.deposer().data["id"]
        self.traiter(demande_id, "infos", "Merci de joindre votre récépissé.")
        self.client.force_authenticate(self.citoyen)
        reponse = self.client.patch(f"{LISTE}{demande_id}/", {"justificatif": image_png()}, format="multipart")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK, reponse.data)
        self.assertEqual(reponse.data["statut"], "en_attente")
        self.assertTrue(DemandeOrganisateur.objects.get(pk=demande_id).analyse["justificatif"]["fourni"])

    def test_demande_traitee_non_modifiable(self):
        demande_id = self.deposer().data["id"]
        self.traiter(demande_id, "refusee", "Structure introuvable.")
        self.client.force_authenticate(self.citoyen)
        self.assertEqual(self.client.patch(f"{LISTE}{demande_id}/", {"motif": MOTIF + " Encore."}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.delete(f"{LISTE}{demande_id}/").status_code, status.HTTP_400_BAD_REQUEST)

    def test_annuler_sa_demande(self):
        demande_id = self.deposer(justificatif=image_png()).data["id"]
        chemin = DemandeOrganisateur.objects.get(pk=demande_id).justificatif.path
        self.client.force_authenticate(self.citoyen)
        self.assertEqual(self.client.delete(f"{LISTE}{demande_id}/").status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(DemandeOrganisateur.objects.filter(pk=demande_id).exists())
        self.assertFalse(os.path.exists(chemin))

    def test_admin_ne_modifie_pas_le_dossier(self):
        demande_id = self.deposer().data["id"]
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.patch(f"{LISTE}{demande_id}/", {"motif": MOTIF}).status_code, status.HTTP_403_FORBIDDEN)


class TraitementTests(Base):
    def test_accepter_donne_le_role_organisateur(self):
        demande_id = self.deposer().data["id"]
        reponse = self.traiter(demande_id, "acceptee")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK, reponse.data)
        self.citoyen.refresh_from_db()
        self.assertEqual(self.citoyen.role, Utilisateur.Role.ORGANISATEUR)
        self.assertEqual(self.citoyen.nom_organisation, "Club Environnement Bizerte")
        self.assertIsNotNone(self.citoyen.date_validation)
        self.assertEqual(reponse.data["demande"]["traite_par_nom"], self.admin.nom_complet)
        self.assertIn("acceptée", mail.outbox[-1].subject)

    def test_refuser_exige_un_message(self):
        demande_id = self.deposer().data["id"]
        self.assertIn("message", self.traiter(demande_id, "refusee").data)
        reponse = self.traiter(demande_id, "refusee", "Aucune trace de la structure.")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertIn("Aucune trace de la structure.", mail.outbox[-1].body)
        self.citoyen.refresh_from_db()
        self.assertEqual(self.citoyen.role, Utilisateur.Role.CITOYEN)

    def test_pas_deux_decisions(self):
        demande_id = self.deposer().data["id"]
        self.traiter(demande_id, "acceptee")
        self.assertEqual(self.traiter(demande_id, "refusee", "Trop tard").status_code, status.HTTP_400_BAD_REQUEST)

    def test_reserve_aux_admins(self):
        demande_id = self.deposer().data["id"]
        self.client.force_authenticate(self.citoyen)
        reponse = self.client.post(f"{LISTE}{demande_id}/traiter/", {"decision": "acceptee"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f"{LISTE}compteur/").status_code, status.HTTP_403_FORBIDDEN)

    def test_compteur_et_filtre(self):
        self.deposer()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(f"{LISTE}compteur/").data, {"en_attente": 1})
        self.assertEqual(self.client.get(LISTE, {"statut": "acceptee"}).data["count"], 0)


class AnalyseIATests(Base):
    def analyse_de(self, reponse):
        return DemandeOrganisateur.objects.get(pk=reponse.data["id"]).analyse

    def verif(self, resultat, cle):
        return next(v for v in resultat["verifications"] if v["cle"] == cle)

    def test_dossier_complet_recommande_la_validation(self):
        Utilisateur.objects.filter(pk=self.citoyen.pk).update(date_inscription=self.citoyen.date_inscription.replace(year=2025))
        resultat = self.analyse_de(self.deposer(justificatif=image_png()))
        self.assertEqual(resultat["recommandation"], "valider", resultat)
        self.assertGreaterEqual(resultat["score"], 75)
        self.assertEqual(resultat["justificatif"]["methode"], "ocr")
        self.assertEqual(resultat["justificatif"]["elements"]["type_document"], "Récépissé de déclaration")
        self.assertTrue(self.verif(resultat, "nom_document")["ok"])
        self.assertEqual(resultat["justificatif"]["elements"]["dates"], ["12/03/2021"])

    def test_nom_absent_du_justificatif(self):
        resultat = self.analyse_de(self.deposer(nom_structure="Association Sabil Ettadhamon", justificatif=image_png()))
        self.assertFalse(self.verif(resultat, "nom_document")["ok"])

    def test_pdf_avec_texte_lu_sans_ocr(self):
        with mock.patch("pypdf.PdfReader") as lecteur:
            page = mock.Mock()
            page.extract_text.return_value = TEXTE_RECEPISSE.replace("RECEPISSE DE DECLARATION", "JOURNAL OFFICIEL")
            lecteur.return_value.pages = [page]
            resultat = self.analyse_de(self.deposer(justificatif=pdf_minimal()))
        self.assertEqual(resultat["justificatif"]["methode"], "pdf")
        self.assertEqual(resultat["justificatif"]["elements"]["type_document"], "Extrait du JORT")
        analyse._ocr_image.assert_not_called()

    def test_ocr_indisponible_verification_neutre(self):
        analyse._ocr_image.return_value = None
        resultat = self.analyse_de(self.deposer(justificatif=image_png()))
        self.assertIsNone(self.verif(resultat, "document")["ok"])
        self.assertIsNone(self.verif(resultat, "nom_document")["ok"])

    def test_imitation_d_une_organisation_validee(self):
        creer("croissant@example.tn", role=Utilisateur.Role.ORGANISATEUR, nom_organisation="Croissant-Rouge Tunisien")
        resultat = self.analyse_de(self.deposer(nom_structure="Croissant Rouge Tunisienne"))
        self.assertFalse(self.verif(resultat, "imitation")["ok"])
        self.assertEqual(resultat["similaires"][0]["nom"], "Croissant-Rouge Tunisien")
        self.assertNotEqual(resultat["recommandation"], "valider")

    def test_doublon_exact_prudence(self):
        creer("club@example.tn", role=Utilisateur.Role.ORGANISATEUR, nom_organisation="Association Environnement Bizerte")
        resultat = self.analyse_de(self.deposer())
        self.assertTrue(resultat["similaires"][0]["identique"])
        self.assertEqual(resultat["recommandation"], "prudence")

    def test_structures_de_villes_differentes_pas_d_alerte(self):
        creer("nabeul@example.tn", role=Utilisateur.Role.ORGANISATEUR, nom_organisation="Club Environnement Nabeul")
        resultat = self.analyse_de(self.deposer())
        self.assertEqual(resultat["similaires"], [])

    def test_presentation_vague(self):
        resultat = self.analyse_de(self.deposer(nom_structure="", motif="Je veux aider les gens de mon quartier, c'est important pour moi."))
        self.assertFalse(self.verif(resultat, "presentation")["ok"])
        self.assertEqual(resultat["recommandation"], "prudence")

    def test_admin_voit_l_analyse_et_peut_la_relancer(self):
        demande_id = self.deposer().data["id"]
        self.client.force_authenticate(self.admin)
        detail = self.client.get(f"{LISTE}{demande_id}/").data
        self.assertIsNotNone(detail["analyse"])
        self.assertEqual(detail["utilisateur"]["email"], self.citoyen.email)
        reponse = self.client.post(f"{LISTE}{demande_id}/analyser/")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(reponse.data["score_ia"])


class OutilsTests(APITestCase):
    def test_ressemblance_orthographe(self):
        self.assertGreater(analyse.ressemblance_orthographe("Association Sabil Ettadhamon", "Sabil Ettadamoun"), 0.85)
        self.assertLess(analyse.ressemblance_orthographe("Banque Alimentaire Sfax", "Restos du Coeur Sfax"), 0.5)

    def test_qualite_presentation(self):
        bonne = analyse.qualite_presentation(MOTIF)
        self.assertGreaterEqual(bonne["score"], 0.8)
        vague = analyse.qualite_presentation("Je veux aider les gens de mon quartier, dont les familles.")
        self.assertIn("Aucune action concrète décrite", vague["manques"])


class InscriptionAssociationTests(Base):
    donnees = {"email": "asso@example.tn", "password": "MotDePasse-Solide-2026", "nom": "Ben Ali", "prenom": "Sami", "ville": "Bizerte"}

    def test_inscription_association_cree_la_demande(self):
        self.client.force_authenticate(None)
        reponse = self.client.post("/api/auth/inscription/", {**self.donnees, "nom_structure": "Club Environnement Bizerte", "motif_organisateur": MOTIF}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_201_CREATED, reponse.data)
        demande = DemandeOrganisateur.objects.get(utilisateur__email="asso@example.tn")
        self.assertEqual(demande.nom_structure, "Club Environnement Bizerte")
        self.assertIsNotNone(demande.analyse)

    def test_inscription_citoyen_sans_demande(self):
        self.client.force_authenticate(None)
        self.client.post("/api/auth/inscription/", self.donnees, format="json")
        self.assertFalse(DemandeOrganisateur.objects.exists())

    def test_association_sans_presentation_refusee(self):
        self.client.force_authenticate(None)
        reponse = self.client.post("/api/auth/inscription/", {**self.donnees, "nom_structure": "Club", "motif_organisateur": "Court."}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("motif_organisateur", reponse.data)
        self.assertFalse(Utilisateur.objects.filter(email="asso@example.tn").exists())
