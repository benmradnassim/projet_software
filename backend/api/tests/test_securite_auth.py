"""Tests des métiers de sécurité : mot de passe oublié, vérification de l'e-mail, anti-bruteforce, 2FA TOTP."""
import re
import time
from datetime import timedelta
from unittest import mock

import pyotp
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from api.models import Utilisateur

MDP = "MotDePasse-Solide-2026"
NOUVEAU_MDP = "Nouveau-Secret-2027"
CONNEXION = "/api/auth/connexion/"
CONNEXION_2FA = "/api/auth/connexion/2fa/"
INSCRIPTION = "/api/auth/inscription/"
OUBLIE = "/api/auth/mot-de-passe-oublie/"
REINITIALISER = "/api/auth/reinitialiser-mot-de-passe/"
VERIFIER = "/api/auth/verifier-email/"
RENVOYER = "/api/auth/renvoyer-verification/"
MOI = "/api/utilisateurs/moi/"
CONFIGURER_2FA = "/api/utilisateurs/moi/2fa/configurer/"
ACTIVER_2FA = "/api/utilisateurs/moi/2fa/activer/"
DESACTIVER_2FA = "/api/utilisateurs/moi/2fa/desactiver/"


def creer(email="nour@example.tn", statut_compte=Utilisateur.Statut.ACTIF, **extra):
    return Utilisateur.objects.create_user(
        email=email, password=MDP, last_name="Saada", prenom="Nour", statut=statut_compte, **extra
    )


def lien(message, chemin):
    """Extrait le lien du front (ex. /verifier-email?jeton=...) du texte de l'e-mail."""
    return re.search(rf"{chemin}\?(\S+)", message.body).group(1)


def parametres(requete):
    return dict(p.split("=", 1) for p in requete.split("&"))


class BaseSecurite(APITestCase):
    def setUp(self):
        cache.clear()  # compteurs de limitation (throttling) remis à zéro entre les tests

    def connexion(self, email="nour@example.tn", password=MDP):
        return self.client.post(CONNEXION, {"email": email, "password": password}, format="json")


class VerificationEmailTests(BaseSecurite):
    donnees = {"email": "nour@example.tn", "password": MDP, "nom": "Saada", "prenom": "Nour"}

    def inscrire(self):
        self.client.post(INSCRIPTION, self.donnees, format="json")
        return parametres(lien(mail.outbox[-1], "/verifier-email"))["jeton"]

    def test_inscription_envoie_un_lien_et_compte_en_attente(self):
        self.inscrire()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["nour@example.tn"])
        user = Utilisateur.objects.get(email="nour@example.tn")
        self.assertEqual(user.statut, Utilisateur.Statut.EN_ATTENTE)
        self.assertFalse(user.is_active)

    def test_connexion_refusee_tant_que_non_verifie(self):
        self.inscrire()
        reponse = self.connexion()
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "email_non_verifie")
        self.assertNotIn("access", reponse.data)

    def test_clic_sur_le_lien_active_le_compte(self):
        jeton = self.inscrire()
        reponse = self.client.post(VERIFIER, {"jeton": jeton}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        user = Utilisateur.objects.get(email="nour@example.tn")
        self.assertEqual(user.statut, Utilisateur.Statut.ACTIF)
        self.assertTrue(user.is_active)
        self.assertIn("access", self.connexion().data)

    def test_second_clic_ne_change_rien(self):
        jeton = self.inscrire()
        self.client.post(VERIFIER, {"jeton": jeton}, format="json")
        reponse = self.client.post(VERIFIER, {"jeton": jeton}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertIn("déjà vérifiée", reponse.data["message"])

    def test_lien_falsifie_refuse(self):
        self.inscrire()
        reponse = self.client.post(VERIFIER, {"jeton": "faux-jeton"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Utilisateur.objects.get().statut, Utilisateur.Statut.EN_ATTENTE)

    def test_lien_expire_refuse(self):
        jeton = self.inscrire()
        with override_settings(VERIFICATION_EMAIL_DUREE=-1):
            reponse = self.client.post(VERIFIER, {"jeton": jeton}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)

    def test_compte_suspendu_ne_peut_pas_etre_active_par_le_lien(self):
        jeton = self.inscrire()
        Utilisateur.objects.filter(email="nour@example.tn").update(statut=Utilisateur.Statut.SUSPENDU)
        reponse = self.client.post(VERIFIER, {"jeton": jeton}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)

    def test_renvoyer_le_lien(self):
        self.inscrire()
        reponse = self.client.post(RENVOYER, {"email": "Nour@Example.tn"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 2)

    def test_renvoyer_ne_revele_pas_si_le_compte_existe(self):
        reponse = self.client.post(RENVOYER, {"email": "inconnu@example.tn"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 0)

    def test_admin_ne_peut_pas_imposer_en_attente(self):
        admin = creer("admin@example.tn", role=Utilisateur.Role.ADMIN)
        cible = creer("cible@example.tn")
        self.client.force_authenticate(admin)
        reponse = self.client.post(f"/api/utilisateurs/{cible.pk}/statut/", {"statut": "en_attente"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)


class MotDePasseOublieTests(BaseSecurite):
    def setUp(self):
        super().setUp()
        self.user = creer()

    def demander(self, email="nour@example.tn"):
        return self.client.post(OUBLIE, {"email": email}, format="json")

    def reinitialiser(self, params, mdp=NOUVEAU_MDP, confirmation=None):
        donnees = {"uid": params["uid"], "jeton": params["jeton"], "nouveau_mot_de_passe": mdp,
                   "confirmation": confirmation or mdp}
        return self.client.post(REINITIALISER, donnees, format="json")

    def params_du_mail(self):
        self.demander()
        return parametres(lien(mail.outbox[-1], "/reinitialiser-mot-de-passe"))

    def test_meme_reponse_que_le_compte_existe_ou_non(self):
        existe, inconnu = self.demander(), self.demander("inconnu@example.tn")
        self.assertEqual(existe.status_code, status.HTTP_200_OK)
        self.assertEqual(existe.data, inconnu.data)
        self.assertEqual(len(mail.outbox), 1)

    def test_reinitialisation_reussie(self):
        reponse = self.reinitialiser(self.params_du_mail())
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NOUVEAU_MDP))
        self.assertIn("access", self.connexion(password=NOUVEAU_MDP).data)

    def test_lien_a_usage_unique(self):
        params = self.params_du_mail()
        self.reinitialiser(params)
        reponse = self.reinitialiser(params, mdp="Encore-Autre-2028")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("jeton", reponse.data)

    def test_lien_expire(self):
        params = self.params_du_mail()
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):
            reponse = self.reinitialiser(params)
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)

    def test_jeton_falsifie(self):
        params = self.params_du_mail()
        reponse = self.reinitialiser({**params, "jeton": "abc-123"})
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)

    def test_confirmation_et_regles_du_mot_de_passe(self):
        params = self.params_du_mail()
        self.assertIn("confirmation", self.reinitialiser(params, confirmation="Autre-Chose-2027").data)
        self.assertIn("nouveau_mot_de_passe", self.reinitialiser(params, mdp="12345678").data)

    def test_pas_d_email_pour_un_compte_suspendu(self):
        self.user.statut = Utilisateur.Statut.SUSPENDU
        self.user.save()
        self.demander()
        self.assertEqual(len(mail.outbox), 0)

    def test_reinitialisation_deverrouille_le_compte(self):
        Utilisateur.objects.filter(pk=self.user.pk).update(verrouille_jusqua=timezone.now() + timedelta(minutes=10))
        self.reinitialiser(self.params_du_mail())
        self.assertIn("access", self.connexion(password=NOUVEAU_MDP).data)


class VerrouillageTests(BaseSecurite):
    def setUp(self):
        super().setUp()
        self.user = creer()

    def echouer(self, fois):
        return [self.connexion(password="mauvais") for _ in range(fois)][-1]

    def test_quatre_echecs_ne_verrouillent_pas(self):
        reponse = self.echouer(4)
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "identifiants_incorrects")
        self.assertIn("access", self.connexion().data)

    def test_cinquieme_echec_verrouille_15_minutes(self):
        reponse = self.echouer(5)
        self.assertEqual(reponse.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(reponse.data["code"], "compte_verrouille")
        self.assertEqual(int(reponse.data["minutes"]), 15)
        # Même le bon mot de passe est refusé pendant le verrouillage.
        reponse = self.connexion()
        self.assertEqual(reponse.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertNotIn("access", reponse.data)

    def test_deverrouille_apres_15_minutes(self):
        self.echouer(5)
        plus_tard = timezone.now() + timedelta(minutes=15, seconds=1)
        with mock.patch("django.utils.timezone.now", return_value=plus_tard):
            self.assertIn("access", self.connexion().data)

    def test_connexion_reussie_remet_le_compteur_a_zero(self):
        self.echouer(4)
        self.connexion()
        self.user.refresh_from_db()
        self.assertEqual(self.user.echecs_connexion, 0)
        self.assertEqual(self.echouer(4).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_email_inconnu_meme_message_que_mauvais_mot_de_passe(self):
        inconnu = self.connexion(email="inconnu@example.tn")
        mauvais = self.connexion(password="mauvais")
        self.assertEqual(inconnu.status_code, mauvais.status_code)
        self.assertEqual(inconnu.data, mauvais.data)


class DeuxFacteursTests(BaseSecurite):
    def setUp(self):
        super().setUp()
        self.user = creer()
        self.client.force_authenticate(self.user)
        self.secret = self.client.post(CONFIGURER_2FA).data["secret"]

    def code(self, decalage=0):
        totp = pyotp.TOTP(self.secret)
        return totp.generate_otp(int(time.time()) // totp.interval + decalage)

    def activer(self):
        self.assertEqual(self.client.post(ACTIVER_2FA, {"code": self.code()}, format="json").status_code, 200)
        self.client.force_authenticate(None)
        # Le code d'activation ne peut pas resservir : on avance d'un pas de temps pour les tests.
        self.decalage = 1

    def etape1(self):
        reponse = self.connexion()
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        return reponse.data

    def test_configuration_renvoie_secret_et_uri_sans_activer(self):
        self.client.force_authenticate(self.user)
        reponse = self.client.post(CONFIGURER_2FA)
        self.assertTrue(reponse.data["otpauth_uri"].startswith("otpauth://totp/moubedra:nour%40example.tn"))
        self.assertFalse(Utilisateur.objects.get().totp_actif)

    def test_activation_exige_un_code_valide(self):
        reponse = self.client.post(ACTIVER_2FA, {"code": "000000"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Utilisateur.objects.get().totp_actif)

    def test_secret_jamais_renvoye_par_le_profil(self):
        self.activer()
        self.client.force_authenticate(self.user)
        profil = self.client.get(MOI).data
        self.assertTrue(profil["totp_actif"])
        self.assertNotIn(self.secret, str(profil))
        self.assertNotIn("totp_secret", profil)

    def test_connexion_en_deux_etapes(self):
        self.activer()
        etape1 = self.etape1()
        self.assertTrue(etape1["2fa_requise"])
        self.assertNotIn("access", etape1)
        reponse = self.client.post(CONNEXION_2FA, {"jeton_2fa": etape1["jeton_2fa"], "code": self.code(1)}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        self.assertIn("access", reponse.data)
        self.assertIn("refresh", reponse.data)

    def test_code_incorrect_refuse(self):
        self.activer()
        reponse = self.client.post(CONNEXION_2FA, {"jeton_2fa": self.etape1()["jeton_2fa"], "code": "000000"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reponse.data["code"], "code_2fa_incorrect")

    def test_code_ne_peut_pas_etre_rejoue(self):
        self.activer()
        jeton = self.etape1()["jeton_2fa"]
        code = self.code(1)
        self.client.post(CONNEXION_2FA, {"jeton_2fa": jeton, "code": code}, format="json")
        reponse = self.client.post(CONNEXION_2FA, {"jeton_2fa": jeton, "code": code}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_jeton_intermediaire_expire(self):
        self.activer()
        jeton = self.etape1()["jeton_2fa"]
        with override_settings(DEUX_FACTEURS_JETON_DUREE=-1):
            reponse = self.client.post(CONNEXION_2FA, {"jeton_2fa": jeton, "code": self.code(1)}, format="json")
        self.assertEqual(reponse.data["code"], "jeton_2fa_invalide")

    def test_cinq_mauvais_codes_verrouillent_meme_si_le_mot_de_passe_est_connu(self):
        self.activer()
        for _ in range(5):
            jeton = self.etape1()["jeton_2fa"]  # le mot de passe correct ne remet pas le compteur à zéro
            reponse = self.client.post(CONNEXION_2FA, {"jeton_2fa": jeton, "code": "000000"}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(self.connexion().status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_desactivation_exige_mot_de_passe_et_code(self):
        self.activer()
        self.client.force_authenticate(self.user)
        mauvais_mdp = self.client.post(DESACTIVER_2FA, {"mot_de_passe": "faux", "code": self.code(1)}, format="json")
        self.assertIn("mot_de_passe", mauvais_mdp.data)
        reponse = self.client.post(DESACTIVER_2FA, {"mot_de_passe": MDP, "code": self.code(1)}, format="json")
        self.assertEqual(reponse.status_code, status.HTTP_200_OK)
        user = Utilisateur.objects.get()
        self.assertFalse(user.totp_actif)
        self.assertEqual(user.totp_secret, "")
        self.client.force_authenticate(None)
        self.assertIn("access", self.connexion().data)
