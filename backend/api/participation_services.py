import logging
import smtplib

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import F

from api.models import Utilisateur

logger = logging.getLogger(__name__)

POINTS_PAR_ACCEPTATION = 20


def attribuer_points(participation):
    if participation.points_attribues:
        return False
    Utilisateur.objects.filter(pk=participation.utilisateur_id).update(
        points=F("points") + POINTS_PAR_ACCEPTATION
    )
    participation.points_attribues = True
    return True


def envoyer_confirmation_acceptation(participation, titre, periode, lieu):
    if (
        settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")
        and (not settings.EMAIL_HOST or not settings.EMAIL_HOST_USER or not settings.EMAIL_HOST_PASSWORD)
    ):
        logger.warning("SMTP non configuré pour la participation %s.", participation.pk)
        return {
            "email_envoye": False,
            "email_message": "Participation acceptée, mais e-mail non envoyé : configurez les paramètres SMTP.",
        }

    utilisateur = participation.utilisateur
    espace_personnel = f"{settings.FRONTEND_URL.rstrip('/')}/espace/participations"
    sujet = f"Confirmation de votre participation - {titre}"
    message = (
        f"Bonjour {utilisateur.prenom or utilisateur.first_name or utilisateur.email},\n\n"
        "Votre participation a été acceptée.\n\n"
        f"Activité : {titre}\n"
        f"Période : {periode}\n"
        f"Lieu : {lieu or 'À confirmer'}\n"
        f"Participant : {utilisateur.nom_complet}\n"
        f"Points attribués : {POINTS_PAR_ACCEPTATION}\n\n"
        f"Retrouvez votre espace personnel ici : {espace_personnel}\n"
    )
    try:
        envoye = send_mail(
            sujet,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [utilisateur.email],
            fail_silently=False,
        )
    except (OSError, smtplib.SMTPException, ValueError):
        logger.exception("Échec d'envoi de l'e-mail de confirmation pour la participation %s.", participation.pk)
        envoye = 0

    if envoye != 1:
        return {
            "email_envoye": False,
            "email_message": "Participation acceptée, mais l'e-mail de confirmation n'a pas pu être envoyé.",
        }
    if settings.EMAIL_BACKEND.endswith(".console.EmailBackend"):
        return {
            "email_envoye": True,
            "email_mode": "test",
            "email_message": "E-mail de test affiché dans le terminal du backend.",
        }
    if settings.EMAIL_BACKEND.endswith(".locmem.EmailBackend"):
        return {
            "email_envoye": True,
            "email_mode": "test",
            "email_message": "E-mail de test capturé en mémoire.",
        }
    return {"email_envoye": True, "email_message": "E-mail de confirmation envoyé."}
