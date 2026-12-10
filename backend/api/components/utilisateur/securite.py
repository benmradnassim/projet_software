"""
Logique de sécurité des comptes : jetons envoyés par e-mail, verrouillage anti-bruteforce, TOTP.

- Mot de passe oublié : jeton Django `default_token_generator`. Il dépend du hash du mot de passe,
  donc il devient invalide dès que le mot de passe change (usage unique), et expire après
  PASSWORD_RESET_TIMEOUT secondes.
- Vérification de l'e-mail : jeton signé (`django.core.signing`) qui contient l'id du compte et expire
  après VERIFICATION_EMAIL_DUREE secondes ; il ne sert qu'une fois car il exige le statut « En attente ».
- 2FA : codes TOTP à 6 chiffres (RFC 6238), compatibles Google Authenticator, Microsoft Authenticator…
"""
import hmac
import logging
import time
from datetime import timedelta
from html import escape

import pyotp
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.core.mail import send_mail
from django.db.models import F
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from .models import Utilisateur

logger = logging.getLogger(__name__)

SEL_VERIFICATION = "moubedra.verification-email"
SEL_DEUX_FACTEURS = "moubedra.connexion-2fa"


# --------------------------------------------------------------------------- e-mails
def _envoyer(user, sujet, intro, lien, libelle_bouton, fin):
    """Envoie un e-mail texte + HTML. Un échec d'envoi est journalisé sans faire échouer la requête."""
    nom = user.prenom or user.first_name or ""
    texte = f"Bonjour {nom},\n\n{intro}\n\n{lien}\n\n{fin}\n\nL'équipe moubedra"
    html = (
        f"<p>Bonjour {escape(nom)},</p><p>{escape(intro)}</p>"
        f'<p><a href="{escape(lien)}" style="display:inline-block;padding:12px 20px;background:#1d3557;'
        f'color:#fff;border-radius:8px;text-decoration:none">{escape(libelle_bouton)}</a></p>'
        f"<p style=\"color:#666;font-size:13px\">{escape(fin)}</p><p>L'équipe moubedra</p>"
    )
    try:
        send_mail(sujet, texte, None, [user.email], html_message=html)
    except Exception:  # SMTP indisponible, identifiants faux…
        logger.exception("Échec de l'envoi de l'e-mail « %s » à %s", sujet, user.email)


def envoyer_verification_email(user):
    jeton = signing.dumps({"uid": user.pk, "email": user.email}, salt=SEL_VERIFICATION)
    lien = f"{settings.FRONTEND_URL}/verifier-email?jeton={jeton}"
    heures = settings.VERIFICATION_EMAIL_DUREE // 3600
    _envoyer(
        user,
        "Confirmez votre adresse e-mail — moubedra",
        "Merci pour votre inscription ! Cliquez sur le lien ci-dessous pour activer votre compte.",
        lien,
        "Activer mon compte",
        f"Ce lien est valable {heures} heures. Si vous n'êtes pas à l'origine de cette inscription, ignorez cet e-mail.",
    )


def verifier_jeton_email(jeton):
    """Renvoie le compte du jeton, ou None si le jeton est faux, expiré ou ne correspond plus au compte."""
    try:
        donnees = signing.loads(jeton, salt=SEL_VERIFICATION, max_age=settings.VERIFICATION_EMAIL_DUREE)
    except signing.BadSignature:  # inclut SignatureExpired
        return None
    return Utilisateur.objects.filter(pk=donnees.get("uid"), email=donnees.get("email")).first()


def envoyer_reinitialisation(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    jeton = default_token_generator.make_token(user)
    lien = f"{settings.FRONTEND_URL}/reinitialiser-mot-de-passe?uid={uid}&jeton={jeton}"
    minutes = settings.PASSWORD_RESET_TIMEOUT // 60
    _envoyer(
        user,
        "Réinitialisation de votre mot de passe — moubedra",
        "Vous avez demandé à réinitialiser votre mot de passe. Cliquez sur le lien ci-dessous pour en choisir un nouveau.",
        lien,
        "Choisir un nouveau mot de passe",
        f"Ce lien ne fonctionne qu'une fois et expire dans {minutes} minutes. "
        "Si vous n'avez rien demandé, ignorez cet e-mail : votre mot de passe reste inchangé.",
    )


def compte_depuis_reinitialisation(uid, jeton):
    """Renvoie le compte si le couple (uid, jeton) est valide, non expiré et pas encore utilisé."""
    try:
        user = Utilisateur.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
    except (TypeError, ValueError, OverflowError, Utilisateur.DoesNotExist):
        return None
    return user if default_token_generator.check_token(user, jeton) else None


# --------------------------------------------------------------------------- anti-bruteforce
def minutes_restantes(user):
    secondes = (user.verrouille_jusqua - timezone.now()).total_seconds()
    return max(1, int(-(-secondes // 60)))  # arrondi au supérieur


def enregistrer_echec(user):
    """Compte un échec ; au N-ième, verrouille le compte. Renvoie True si le compte vient d'être verrouillé."""
    Utilisateur.objects.filter(pk=user.pk).update(echecs_connexion=F("echecs_connexion") + 1)
    user.refresh_from_db(fields=["echecs_connexion"])
    if user.echecs_connexion < settings.CONNEXION_MAX_ECHECS:
        return False
    user.verrouille_jusqua = timezone.now() + timedelta(minutes=settings.CONNEXION_VERROUILLAGE_MINUTES)
    user.echecs_connexion = 0
    Utilisateur.objects.filter(pk=user.pk).update(verrouille_jusqua=user.verrouille_jusqua, echecs_connexion=0)
    return True


def reinitialiser_echecs(user):
    if user.echecs_connexion or user.verrouille_jusqua:
        Utilisateur.objects.filter(pk=user.pk).update(echecs_connexion=0, verrouille_jusqua=None)
        user.echecs_connexion, user.verrouille_jusqua = 0, None


# --------------------------------------------------------------------------- 2FA (TOTP)
def nouveau_secret_totp():
    return pyotp.random_base32()


def uri_totp(user):
    """URI otpauth:// que le front affiche en QR code pour l'application d'authentification."""
    return pyotp.TOTP(user.totp_secret).provisioning_uri(name=user.email, issuer_name=settings.DEUX_FACTEURS_EMETTEUR)


def verifier_code_totp(user, code):
    """
    Vérifie un code à 6 chiffres, avec une tolérance de ±30 s pour le décalage d'horloge du téléphone.
    Un code déjà accepté (même pas de temps ou antérieur) est refusé : il ne peut pas être rejoué.
    """
    code = (code or "").replace(" ", "")
    if not user.totp_secret or len(code) != 6 or not code.isdigit():
        return False
    totp = pyotp.TOTP(user.totp_secret)
    pas_actuel = int(time.time()) // totp.interval
    for pas in (pas_actuel - 1, pas_actuel, pas_actuel + 1):
        if hmac.compare_digest(totp.generate_otp(pas), code):
            if user.totp_dernier_pas is not None and pas <= user.totp_dernier_pas:
                return False
            user.totp_dernier_pas = pas
            Utilisateur.objects.filter(pk=user.pk).update(totp_dernier_pas=pas)
            return True
    return False


def jeton_deux_facteurs(user):
    """Jeton intermédiaire remis après un mot de passe correct, à échanger contre les JWT avec le code."""
    return signing.dumps({"uid": user.pk}, salt=SEL_DEUX_FACTEURS)


def compte_depuis_jeton_deux_facteurs(jeton):
    try:
        donnees = signing.loads(jeton, salt=SEL_DEUX_FACTEURS, max_age=settings.DEUX_FACTEURS_JETON_DUREE)
    except signing.BadSignature:
        return None
    return Utilisateur.objects.filter(pk=donnees.get("uid"), totp_actif=True).first()
