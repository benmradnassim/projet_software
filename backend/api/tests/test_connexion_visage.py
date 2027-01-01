"""
Tests de la connexion par le visage (activation, défi anti-photo, garde-fous de connexion).

La plupart des tests remplacent l'analyse d'image : une « image » y est un texte comme "face:A" ou
"gauche:A" (position de la tête : personne), ce qui permet de choisir le sens de rotation et l'identité.
`VraisModelesTests` passe par les vrais modèles OpenCV (ignoré s'ils ne sont pas téléchargés).
"""
import base64
from datetime import datetime, timedelta
from unittest import mock, skipUnless

import numpy as np
import pyotp
from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from api.components.utilisateur import detection, visage
from api.models import EmpreinteVisage, JournalConnexion, Utilisateur

MDP = "MotDePasse-Solide-2026"
MON_VISAGE = "/api/utilisateurs/moi/visage/"
DEFI = "/api/utilisateurs/visage/defi/"
CONNEXION = "/api/utilisateurs/visage/connexion/"
MOI = "/api/utilisateurs/moi/"
CHROME_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
MAISON = "196.203.10.25"

_gen = np.random.default_rng(0)
PERSONNES = {nom: v / np.linalg.norm(v) for nom, v in ((n, _gen.normal(size=128).astype(np.float32)) for n in "ABC")}
LACETS = {"face": 0.02, "gauche": 0.4, "droite": -0.4, "biais": 0.3}


def faux_visage(image):
    """'position:personne' -> Visage ; 'vide' -> aucun visage détecté."""
    if image == "vide":
        raise visage.ErreurVisage("Aucun visage détecté.", "aucun_visage")
    position, personne = image.split(":")
    return visage.Visage(empreinte=PERSONNES[personne], lacet=LACETS[position], largeur=150)


def creer(email="nour@example.tn", **extra):
    extra.setdefault("statut", Utilisateur.Statut.ACTIF)
    return Utilisateur.objects.create_user(email=email, password=MDP, last_name="Saada", prenom="Nour", **extra)


def enregistrer_visage(user, personne="A"):
    return EmpreinteVisage.objects.create(utilisateur=user, empreinte=visage.chiffrer(PERSONNES[personne]))


def habitude(user, n=3, user_agent=CHROME_WINDOWS):
    """Connexions réussies passées avec le mot de passe : l'appareil devient « connu »."""
    debut = timezone.now() - timedelta(days=n)
    for i in range(n):
        JournalConnexion.objects.create(
            utilisateur=user, date=debut + timedelta(days=i), ip=MAISON, reseau=detection.reseau_de(MAISON),
            appareil=detection.appareil_de(user_agent), resultat=JournalConnexion.Resultat.REUSSIE,
        )


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        for nom, remplacement in (("decoder_image", lambda image: image), ("analyser_image", faux_visage)):
            patcher = mock.patch.object(visage, nom, side_effect=remplacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.user = creer()

    def defi(self, email=None):
        reponse = self.client.post(DEFI, {"email": email or self.user.email}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        return reponse.data

    def connexion(self, personne="A", sens=None, defi=None, user_agent=CHROME_WINDOWS, face="face"):
        defi = defi or self.defi()
        images = [f"{face}:{personne}", f"{sens or defi['direction']}:{personne}"]
        return self.client.post(
            CONNEXION, {"jeton": defi["jeton"], "images": images}, format="json", REMOTE_ADDR=MAISON, HTTP_USER_AGENT=user_agent
        )


class ActivationTests(Base):
    def activer(self, images=("face:A", "face:A", "face:A"), mot_de_passe=MDP, consentement=True):
        self.client.force_authenticate(self.user)
        return self.client.post(
            MON_VISAGE, {"mot_de_passe": mot_de_passe, "consentement": consentement, "images": list(images)}, format="json"
        )

    def test_activation_enregistre_une_empreinte_chiffree(self):
        reponse = self.activer()
        self.assertEqual(reponse.status_code, status.HTTP_201_CREATED)
        self.assertTrue(reponse.data["actif"])
        empreinte = EmpreinteVisage.objects.get(utilisateur=self.user)
        self.assertNotIn(PERSONNES["A"].tobytes(), bytes(empreinte.empreinte))  # jamais en clair
        self.assertAlmostEqual(visage.similarite(visage.dechiffrer(empreinte.empreinte), PERSONNES["A"]), 1.0, places=5)
        self.assertTrue(self.client.get(MOI).data["visage_actif"])

    def test_activation_exige_une_session(self):
        reponse = self.client.post(MON_VISAGE, {}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_mot_de_passe_requis(self):
        reponse = self.activer(mot_de_passe="faux")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("mot_de_passe", reponse.data)
        self.assertFalse(EmpreinteVisage.objects.exists())

    def test_consentement_requis(self):
        reponse = self.activer(consentement=False)
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("consentement", reponse.data)

    def test_trois_images_requises(self):
        self.assertEqual(self.activer(images=("face:A",)).status_code, status.HTTP_400_BAD_REQUEST)

    def test_images_de_face_uniquement(self):
        reponse = self.activer(images=("face:A", "biais:A", "face:A"))
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("face", str(reponse.data["images"]))

    def test_images_de_personnes_differentes_refusees(self):
        reponse = self.activer(images=("face:A", "face:B", "face:A"))
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(EmpreinteVisage.objects.exists())

    def test_image_sans_visage(self):
        reponse = self.activer(images=("face:A", "vide", "face:A"))
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Aucun visage", str(reponse.data["images"]))

    def test_un_visage_pour_un_seul_compte(self):
        enregistrer_visage(creer("autre@example.tn"), "A")
        reponse = self.activer()
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("autre compte", str(reponse.data["images"]))

    def test_consulter_puis_supprimer(self):
        enregistrer_visage(self.user)
        self.client.force_authenticate(self.user)
        self.assertTrue(self.client.get(MON_VISAGE).data["actif"])
        reponse = self.client.delete(MON_VISAGE)
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertFalse(reponse.data["actif"])
        self.assertFalse(EmpreinteVisage.objects.exists())


class ConnexionTests(Base):
    def setUp(self):
        super().setUp()
        self.empreinte = enregistrer_visage(self.user)
        habitude(self.user)

    def test_connexion_reussie_sans_mot_de_passe(self):
        reponse = self.connexion()
        self.assertEqual(reponse.status_code, status.HTTP_200_OK, reponse.data)
        self.assertIn("access", reponse.data)
        entree = JournalConnexion.objects.first()
        self.assertEqual((entree.resultat, entree.methode), (JournalConnexion.Resultat.REUSSIE, JournalConnexion.Methode.VISAGE))
        self.empreinte.refresh_from_db()
        self.assertEqual(self.empreinte.nombre_connexions, 1)
        self.assertIsNotNone(self.empreinte.derniere_utilisation)

    def test_le_defi_ne_sert_qu_une_fois(self):
        defi = self.defi()
        self.assertEqual(self.connexion(defi=defi).status_code, status.HTTP_200_OK)
        reponse = self.connexion(defi=defi)
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "defi_expire")

    @override_settings(VISAGE_DEFI_DUREE=0)
    def test_defi_expire(self):
        defi = self.defi()
        with mock.patch("django.core.signing.time.time", return_value=datetime.now().timestamp() + 5):
            reponse = self.connexion(defi=defi)
        self.assertEqual(reponse.data["code"], "defi_expire")

    def test_jeton_falsifie(self):
        reponse = self.connexion(defi={"jeton": "faux", "direction": "gauche"})
        self.assertEqual(reponse.data["code"], "defi_expire")

    def test_mauvais_sens_de_rotation(self):
        defi = self.defi()
        inverse = visage.DROITE if defi["direction"] == visage.GAUCHE else visage.GAUCHE
        reponse = self.connexion(defi=defi, sens=inverse)
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "defi_non_releve")
        self.user.refresh_from_db()
        self.assertEqual(self.user.echecs_connexion, 0)  # un mouvement raté n'est pas une attaque

    def test_photo_immobile_refusee(self):
        reponse = self.connexion(sens="face")  # deux images de face : la tête n'a pas tourné
        self.assertEqual(reponse.data["code"], "defi_non_releve")

    def test_image_tete_tournee_d_une_autre_personne(self):
        defi = self.defi()
        reponse = self.client.post(
            CONNEXION, {"jeton": defi["jeton"], "images": ["face:A", f"{defi['direction']}:B"]}, format="json",
            REMOTE_ADDR=MAISON, HTTP_USER_AGENT=CHROME_WINDOWS,
        )
        self.assertEqual(reponse.data["code"], "defi_non_releve")

    def test_autre_visage_refuse_et_compte(self):
        reponse = self.connexion(personne="B")
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "visage_non_reconnu")
        self.user.refresh_from_db()
        self.assertEqual(self.user.echecs_connexion, 1)
        entree = JournalConnexion.objects.first()
        self.assertEqual((entree.resultat, entree.methode), (JournalConnexion.Resultat.ECHEC_VISAGE, JournalConnexion.Methode.VISAGE))
        self.assertIsNone(entree.score_risque)

    def test_cinq_echecs_verrouillent_le_compte(self):
        for _i in range(settings.CONNEXION_MAX_ECHECS - 1):
            self.connexion(personne="B")
        reponse = self.connexion(personne="B")
        self.assertEqual(reponse.status_code, 429)
        # Verrouillé : même le bon visage est refusé.
        self.assertEqual(self.connexion().status_code, 429)

    def test_appareil_inconnu(self):
        reponse = self.connexion(user_agent=FIREFOX_LINUX)
        self.assertEqual(reponse.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(reponse.data["code"], "visage_appareil_inconnu")

    def test_connexion_suspecte_refusee(self):
        with mock.patch.object(detection, "analyser", return_value=detection.Analyse(score=0.9, suspecte=True)):
            reponse = self.connexion()
        self.assertEqual(reponse.data["code"], "visage_appareil_inconnu")

    def test_deux_facteurs_toujours_demandee(self):
        self.user.totp_secret, self.user.totp_actif = pyotp.random_base32(), True
        self.user.save()
        reponse = self.connexion()
        self.assertTrue(reponse.data["2fa_requise"])
        self.assertEqual(reponse.data["methode"], "totp")
        self.assertNotIn("access", reponse.data)
        code = pyotp.TOTP(self.user.totp_secret).now()
        fin = self.client.post("/api/auth/connexion/2fa/", {"jeton_2fa": reponse.data["jeton_2fa"], "code": code}, format="json")
        self.assertIn("access", fin.data)

    def test_compte_suspendu(self):
        self.user.statut = Utilisateur.Statut.SUSPENDU
        self.user.save()
        reponse = self.connexion()
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "compte_inactif")

    def test_sans_visage_enregistre(self):
        self.empreinte.delete()
        self.assertEqual(self.connexion().data["code"], "visage_non_reconnu")

    def test_adresse_inconnue_meme_reponse(self):
        defi = self.defi("personne@example.tn")
        self.assertEqual(set(defi), {"jeton", "direction", "duree"})
        self.assertEqual(self.connexion(defi=defi).data["code"], "visage_non_reconnu")

    def test_image_sans_visage_erreur_400(self):
        defi = self.defi()
        reponse = self.client.post(CONNEXION, {"jeton": defi["jeton"], "images": ["vide", "vide"]}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(reponse.data["code"], "aucun_visage")

    def test_journal_indique_la_methode(self):
        self.connexion()
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get("/api/utilisateurs/moi/connexions/").data[0]["methode"], "visage")


class ChiffrementTests(APITestCase):
    def test_cle_changee_empreinte_illisible(self):
        donnees = visage.chiffrer(PERSONNES["A"])
        with override_settings(VISAGE_CLE="une-autre-cle"):
            self.assertIsNone(visage.dechiffrer(donnees))

    def test_lacet(self):
        # yeux en (100, 100) et (140, 100) ; nez au milieu (de face) ou décalé
        repere = np.array([0, 0, 0, 0, 100, 100, 140, 100, 120, 120, 0, 0, 0, 0, 0], dtype=np.float32)
        self.assertAlmostEqual(visage.lacet(repere), 0.0)
        repere[8] = 132
        self.assertGreater(visage.lacet(repere), visage.LACET_TOURNE_MIN)

    def test_image_invalide(self):
        for donnees in ("", "data:text/html;base64,PGh0bWw+", "data:image/png;base64,pas-du-base64!", "data:image/png;base64,aGVsbG8="):
            with self.assertRaises(visage.ErreurVisage):
                visage.decoder_image(donnees)


MODELES_PRESENTS = all((settings.VISAGE_MODELES_DIR / infos[0]).exists() for infos in visage.MODELES.values())


@skipUnless(MODELES_PRESENTS, "modèles OpenCV absents (téléchargés au premier usage)")
class VraisModelesTests(APITestCase):
    """Chaîne réelle : image JPEG -> YuNet -> SFace, sur les images d'exemple de scikit-image."""

    @staticmethod
    def jpeg(image):
        import cv2

        return "data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", image)[1].tobytes()).decode()

    def test_meme_personne_et_personne_differente(self):
        import cv2
        from skimage import data

        astronaute = cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)
        a = visage.analyser_image(visage.decoder_image(self.jpeg(astronaute)))
        b = visage.analyser_image(visage.decoder_image(self.jpeg(cv2.convertScaleAbs(astronaute, alpha=1.1, beta=10))))
        self.assertLess(abs(a.lacet), visage.LACET_FACE_MAX)
        self.assertGreater(visage.similarite(a.empreinte, b.empreinte), settings.VISAGE_SEUIL)
        # Visage du photographe recadré et agrandi : dans l'image entière, il est trop petit (refusé).
        photographe = cv2.resize(cv2.cvtColor(data.camera(), cv2.COLOR_GRAY2BGR)[60:260, 130:330], (400, 400))
        c = visage.analyser_image(visage.decoder_image(self.jpeg(photographe)))
        self.assertLess(visage.similarite(a.empreinte, c.empreinte), settings.VISAGE_SEUIL)

    def test_image_sans_visage(self):
        import cv2
        from skimage import data

        with self.assertRaises(visage.ErreurVisage):
            visage.analyser_image(visage.decoder_image(self.jpeg(cv2.cvtColor(data.coffee(), cv2.COLOR_RGB2BGR))))
