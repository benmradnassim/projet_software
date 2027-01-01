"""Tests de la détection des connexions suspectes (score de risque IA, code par e-mail, journal)."""
import re
from datetime import datetime, timedelta

import pyotp
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from api.components.utilisateur import detection
from api.models import JournalConnexion, Utilisateur

MDP = "MotDePasse-Solide-2026"
CONNEXION = "/api/auth/connexion/"
CONNEXION_2FA = "/api/auth/connexion/2fa/"
MES_CONNEXIONS = "/api/utilisateurs/moi/connexions/"
SUSPECTES = "/api/utilisateurs/connexions-suspectes/"

CHROME_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
MAISON = "196.203.10.25"
AILLEURS = "41.226.7.80"


def creer(email="nour@example.tn", **extra):
    return Utilisateur.objects.create_user(email=email, password=MDP, last_name="Saada", prenom="Nour", statut=Utilisateur.Statut.ACTIF, **extra)


def habitude(user, n, heure=10, ip=MAISON, user_agent=CHROME_WINDOWS):
    """Crée n connexions réussies passées, toutes vers `heure` h, depuis le même réseau et le même appareil."""
    debut = timezone.make_aware(datetime(2026, 11, 1, heure, 0))
    for i in range(n):
        JournalConnexion.objects.create(
            utilisateur=user,
            date=debut + timedelta(days=i, minutes=(i * 7) % 40),
            ip=ip,
            reseau=detection.reseau_de(ip),
            appareil=detection.appareil_de(user_agent),
            resultat=JournalConnexion.Resultat.REUSSIE,
        )


def code_du_mail():
    return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = creer()

    def connexion(self, ip=MAISON, user_agent=CHROME_WINDOWS, password=MDP):
        return self.client.post(
            CONNEXION, {"email": self.user.email, "password": password}, format="json", REMOTE_ADDR=ip, HTTP_USER_AGENT=user_agent
        )

    def etape2(self, jeton, code, ip=AILLEURS, user_agent=FIREFOX_LINUX):
        return self.client.post(CONNEXION_2FA, {"jeton_2fa": jeton, "code": code}, format="json", REMOTE_ADDR=ip, HTTP_USER_AGENT=user_agent)


class ContexteTests(APITestCase):
    def test_appareil_resume_le_user_agent(self):
        self.assertEqual(detection.appareil_de(CHROME_WINDOWS), "Chrome · Windows")
        self.assertEqual(detection.appareil_de(FIREFOX_LINUX), "Firefox · Linux")
        self.assertEqual(detection.appareil_de(""), "Inconnu")

    def test_reseau_regroupe_les_adresses_proches(self):
        self.assertEqual(detection.reseau_de("196.203.10.25"), detection.reseau_de("196.203.10.200"))
        self.assertNotEqual(detection.reseau_de("196.203.10.25"), detection.reseau_de("196.203.11.25"))
        self.assertEqual(detection.reseau_de("2001:db8:1:2::1"), "2001:db8:1::/48")
        self.assertEqual(detection.reseau_de(None), "")


class ConnexionHabituelleTests(Base):
    def test_premiere_connexion_jamais_suspecte(self):
        reponse = self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX)
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertIn("access", reponse.data)
        entree = JournalConnexion.objects.get(utilisateur=self.user)
        self.assertEqual(entree.resultat, JournalConnexion.Resultat.REUSSIE)
        self.assertFalse(entree.suspecte)
        self.assertEqual(entree.appareil, "Firefox · Linux")

    def test_meme_reseau_meme_appareil_pas_de_verification(self):
        habitude(self.user, 3)
        reponse = self.connexion(ip="196.203.10.99")  # autre adresse de la même box
        self.assertIn("access", reponse.data)
        self.assertEqual(len(mail.outbox), 0)

    def test_mot_de_passe_incorrect_journalise(self):
        self.connexion(password="faux")
        entree = JournalConnexion.objects.get(utilisateur=self.user)
        self.assertEqual(entree.resultat, JournalConnexion.Resultat.ECHEC_MOT_DE_PASSE)
        self.assertIsNone(entree.score_risque)

    def test_email_inconnu_rien_journalise(self):
        self.client.post(CONNEXION, {"email": "personne@example.tn", "password": MDP}, format="json")
        self.assertFalse(JournalConnexion.objects.exists())


class ConnexionSuspecteSans2faTests(Base):
    def setUp(self):
        super().setUp()
        habitude(self.user, 3)

    def test_nouveau_reseau_et_appareil_demande_un_code_par_email(self):
        reponse = self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX)
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertNotIn("access", reponse.data)
        self.assertTrue(reponse.data["2fa_requise"])
        self.assertEqual(reponse.data["methode"], "email")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("connexion inhabituelle", mail.outbox[0].body)
        self.assertIn(AILLEURS, mail.outbox[0].body)
        entree = JournalConnexion.objects.filter(utilisateur=self.user).first()
        self.assertEqual(entree.resultat, JournalConnexion.Resultat.VERIFICATION)
        self.assertTrue(entree.suspecte)
        self.assertEqual(entree.motifs, [detection.MOTIF_RESEAU, detection.MOTIF_APPAREIL])

    def test_le_jeton_ne_contient_pas_le_code(self):
        reponse = self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX)
        from django.core import signing

        contenu = signing.loads(reponse.data["jeton_2fa"], salt="moubedra.connexion-2fa")
        self.assertNotIn(code_du_mail(), str(contenu))

    def test_bon_code_connecte_et_apprend_la_connexion(self):
        jeton = self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX).data["jeton_2fa"]
        reponse = self.etape2(jeton, code_du_mail())
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertIn("access", reponse.data)
        entree = JournalConnexion.objects.filter(utilisateur=self.user).first()
        self.assertEqual(entree.resultat, JournalConnexion.Resultat.REUSSIE)
        self.assertTrue(entree.suspecte)
        # Le nouveau réseau et le nouvel appareil font maintenant partie des habitudes.
        self.assertIn("access", self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX).data)

    def test_jeton_et_code_ne_servent_qu_une_fois(self):
        jeton = self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX).data["jeton_2fa"]
        code = code_du_mail()
        self.assertEqual(self.etape2(jeton, code).status_code, status.HTTP_200_OK)
        reponse = self.etape2(jeton, code)
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "jeton_2fa_invalide")

    def test_mauvais_code_refuse_et_journalise(self):
        jeton = self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX).data["jeton_2fa"]
        faux = "000000" if code_du_mail() != "000000" else "111111"
        reponse = self.etape2(jeton, faux)
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "code_2fa_incorrect")
        self.assertTrue(JournalConnexion.objects.filter(utilisateur=self.user, resultat=JournalConnexion.Resultat.ECHEC_CODE).exists())

    def test_cinq_mauvais_codes_verrouillent_le_compte(self):
        jeton = self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX).data["jeton_2fa"]
        faux = "000000" if code_du_mail() != "000000" else "111111"
        for _ in range(4):
            self.etape2(jeton, faux)
        reponse = self.etape2(jeton, faux)
        self.assertEqual(reponse.status_code, 429)
        self.assertEqual(reponse.data["code"], "compte_verrouille")

    def test_echecs_recents_augmentent_le_risque(self):
        Utilisateur.objects.filter(pk=self.user.pk).update(echecs_connexion=3)
        self.user.refresh_from_db()
        # Réseau connu, appareil nouveau (0,3) + échecs récents (0,25) : au-dessus du seuil.
        analyse = detection.analyser(self.user, detection.Contexte(ip=MAISON, reseau=detection.reseau_de(MAISON), appareil="Firefox · Linux"))
        self.assertTrue(analyse.suspecte)
        self.assertIn(detection.MOTIF_ECHECS, analyse.motifs)


class ConnexionSuspecteAvec2faTests(Base):
    def setUp(self):
        super().setUp()
        self.secret = pyotp.random_base32()
        Utilisateur.objects.filter(pk=self.user.pk).update(totp_secret=self.secret, totp_actif=True)
        habitude(self.user, 3)

    def test_code_de_l_application_puis_alerte_par_email(self):
        reponse = self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX)
        self.assertEqual(reponse.data["methode"], "totp")
        self.assertEqual(len(mail.outbox), 0)  # pas de code par e-mail : l'application suffit
        reponse = self.etape2(reponse.data["jeton_2fa"], pyotp.TOTP(self.secret).now())
        self.assertIn("access", reponse.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Nouvelle connexion inhabituelle", mail.outbox[0].subject)

    def test_connexion_habituelle_avec_2fa_sans_alerte(self):
        reponse = self.connexion()
        self.assertEqual(reponse.data["methode"], "totp")
        self.etape2(reponse.data["jeton_2fa"], pyotp.TOTP(self.secret).now(), ip=MAISON, user_agent=CHROME_WINDOWS)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(JournalConnexion.objects.filter(utilisateur=self.user).first().resultat, JournalConnexion.Resultat.REUSSIE)


class ModeleIATests(Base):
    """Avec assez d'historique, IsolationForest apprend les habitudes horaires du compte."""

    def contexte(self):
        return detection.Contexte(ip=MAISON, reseau=detection.reseau_de(MAISON), appareil=detection.appareil_de(CHROME_WINDOWS))

    def a(self, heure):
        return timezone.make_aware(datetime(2026, 12, 20, heure, 15))

    def test_heure_habituelle_risque_faible(self):
        habitude(self.user, 20, heure=10)
        analyse = detection.analyser(self.user, self.contexte(), maintenant=self.a(10))
        self.assertIsNotNone(analyse.score_ia)
        self.assertLess(analyse.score_ia, 0.5)
        self.assertFalse(analyse.suspecte)

    def test_heure_inhabituelle_detectee_par_le_modele(self):
        habitude(self.user, 20, heure=10)
        analyse = detection.analyser(self.user, self.contexte(), maintenant=self.a(3))
        self.assertGreater(analyse.score_ia, 0.5)
        self.assertIn(detection.MOTIF_HEURE, analyse.motifs)

    def test_pas_de_modele_sous_le_minimum_d_historique(self):
        habitude(self.user, 3)
        analyse = detection.analyser(self.user, self.contexte(), maintenant=self.a(10))
        self.assertIsNone(analyse.score_ia)


class JournalEndpointsTests(Base):
    def test_mes_connexions(self):
        autre = creer("autre@example.tn")
        habitude(self.user, 2)
        habitude(autre, 1)
        self.client.force_authenticate(self.user)
        reponse = self.client.get(MES_CONNEXIONS)
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertEqual(len(reponse.data), 2)
        self.assertEqual(reponse.data[0]["appareil"], "Chrome · Windows")
        self.assertEqual(reponse.data[0]["resultat_label"], "Réussie")

    def test_connexions_suspectes_reservees_aux_admins(self):
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(SUSPECTES).status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_voit_les_connexions_suspectes(self):
        habitude(self.user, 3)
        self.connexion(ip=AILLEURS, user_agent=FIREFOX_LINUX)
        admin = creer("admin@example.tn", role=Utilisateur.Role.ADMIN)
        self.client.force_authenticate(admin)
        reponse = self.client.get(SUSPECTES)
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertEqual(reponse.data["count"], 1)
        self.assertEqual(reponse.data["results"][0]["utilisateur"]["email"], self.user.email)
        self.assertEqual(self.client.get(SUSPECTES, {"utilisateur": admin.pk}).data["count"], 0)
        self.assertEqual(self.client.get(SUSPECTES, {"utilisateur": "x"}).status_code, status.HTTP_400_BAD_REQUEST)

    def test_vieilles_entrees_supprimees(self):
        vieille = JournalConnexion.objects.create(
            utilisateur=self.user, date=timezone.now() - timedelta(days=200), resultat=JournalConnexion.Resultat.REUSSIE
        )
        self.connexion()
        self.assertFalse(JournalConnexion.objects.filter(pk=vieille.pk).exists())
