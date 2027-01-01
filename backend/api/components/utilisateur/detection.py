"""
Détection des connexions suspectes par IA (score de risque à chaque connexion).

Chaque tentative de connexion sur un compte est décrite par quelques caractéristiques :
heure de la journée, réseau (préfixe IP), appareil (navigateur + système), échecs juste avant.
Le score de risque (0 à 1) combine deux avis :

- des règles explicables : nouveau réseau, nouvel appareil, échecs récents, heure inhabituelle ;
- un modèle IsolationForest (scikit-learn) entraîné à la volée sur les connexions réussies
  du compte : il apprend les habitudes de CET utilisateur et repère ce qui s'en écarte.

Le modèle n'est utilisé qu'à partir de CONNEXION_HISTORIQUE_MIN connexions réussies ;
en dessous, seules les règles comptent. La toute première connexion d'un compte n'est jamais
suspecte (il n'y a pas encore d'habitudes). Si scikit-learn est absent, les règles suffisent.

Tout est calculé en local : aucune donnée n'est envoyée à un service externe.
Une connexion est « suspecte » si son score atteint CONNEXION_SEUIL_RISQUE : la connexion
exige alors une vérification (code par e-mail, ou code de l'application si la 2FA est active).
"""
import ipaddress
import logging
import math
import re
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import JournalConnexion

logger = logging.getLogger(__name__)

# Poids des règles (leur somme est plafonnée à 1).
POIDS_NOUVEAU_RESEAU = 0.35
POIDS_NOUVEL_APPAREIL = 0.3
POIDS_ECHECS_RECENTS = 0.25
POIDS_HEURE_INHABITUELLE = 0.15
ECHECS_RECENTS_MIN = 3
HEURE_TOLERANCE = 2  # une heure est « habituelle » si une connexion passée en est à 2 h ou moins
HISTORIQUE_MAX = 200  # connexions réussies utilisées pour entraîner le modèle

MOTIF_RESEAU = "Nouveau réseau"
MOTIF_APPAREIL = "Nouvel appareil"
MOTIF_ECHECS = "Plusieurs mots de passe incorrects juste avant"
MOTIF_HEURE = "Heure inhabituelle"
MOTIF_IA = "Comportement inhabituel (modèle IA)"

# Échecs enregistrés avant l'analyse : pas de score de risque.
ECHECS_SANS_SCORE = {JournalConnexion.Resultat.ECHEC_MOT_DE_PASSE, JournalConnexion.Resultat.ECHEC_VISAGE}


@dataclass
class Contexte:
    """Ce que l'on sait de la requête de connexion."""

    ip: str | None = None
    reseau: str = ""
    appareil: str = ""
    user_agent: str = ""


@dataclass
class Analyse:
    score: float = 0.0
    suspecte: bool = False
    motifs: list = field(default_factory=list)
    score_ia: float | None = None


# --------------------------------------------------------------------------- contexte de la requête
def _ip(request):
    ip = (request.META.get("REMOTE_ADDR") or "").strip()
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


def reseau_de(ip):
    """Préfixe réseau : deux adresses d'une même box ou d'un même opérateur restent « le même réseau »."""
    if not ip:
        return ""
    adresse = ipaddress.ip_address(ip)
    longueur = 24 if adresse.version == 4 else 48
    return str(ipaddress.ip_network(f"{ip}/{longueur}", strict=False))


_NAVIGATEURS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
_SYSTEMES = (
    ("Android", "Android"),
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Windows", "Windows"),
    ("Mac OS X", "macOS"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
)


def appareil_de(user_agent):
    """Résume le User-Agent en « Navigateur · Système » (la version change trop souvent pour compter)."""
    if not user_agent:
        return "Inconnu"
    navigateur = next((nom for cle, nom in _NAVIGATEURS if cle in user_agent), None)
    systeme = next((nom for cle, nom in _SYSTEMES if cle in user_agent), None)
    if not navigateur and not systeme:
        return re.split(r"[/\s]", user_agent, maxsplit=1)[0][:40] or "Inconnu"
    return " · ".join(filter(None, (navigateur, systeme)))


def contexte_de(request):
    if request is None:
        return Contexte()
    ip = _ip(request)
    user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:255]
    return Contexte(ip=ip, reseau=reseau_de(ip), appareil=appareil_de(user_agent), user_agent=user_agent)


# --------------------------------------------------------------------------- caractéristiques
def _heure(date):
    local = timezone.localtime(date)
    return local.hour + local.minute / 60


def _vecteur(heure, part_reseau, part_appareil, echecs):
    """Caractéristiques numériques d'une connexion (l'heure est circulaire : 23 h est proche de 0 h)."""
    angle = 2 * math.pi * heure / 24
    return [math.sin(angle), math.cos(angle), part_reseau, part_appareil, min(echecs, 5) / 5]


def _vecteurs_historique(historique):
    """Une ligne par connexion passée ; les parts réseau/appareil sont calculées sur les AUTRES connexions."""
    n = len(historique)
    reseaux, appareils = {}, {}
    for h in historique:
        reseaux[h.reseau] = reseaux.get(h.reseau, 0) + 1
        appareils[h.appareil] = appareils.get(h.appareil, 0) + 1
    autres = max(n - 1, 1)
    return [
        _vecteur(_heure(h.date), (reseaux[h.reseau] - 1) / autres, (appareils[h.appareil] - 1) / autres, h.echecs_avant)
        for h in historique
    ]


def _score_ia(historique, vecteur):
    """Score d'anomalie de 0 (habituel) à 1 (très inhabituel), ou None si le modèle est indisponible."""
    try:
        from sklearn.ensemble import IsolationForest
    except ImportError:
        logger.warning("scikit-learn absent : détection des connexions suspectes par règles uniquement.")
        return None
    modele = IsolationForest(n_estimators=100, contamination="auto", random_state=0)
    modele.fit(_vecteurs_historique(historique))
    # decision_function : > 0 pour une connexion habituelle, < 0 pour une anomalie (environ ±0,3).
    decision = float(modele.decision_function([vecteur])[0])
    return min(1.0, max(0.0, 0.5 - 2 * decision))


# --------------------------------------------------------------------------- analyse
def analyser(user, contexte, maintenant=None):
    """Calcule le score de risque d'une connexion (mot de passe déjà vérifié) pour `user`."""
    maintenant = maintenant or timezone.now()
    historique = list(
        JournalConnexion.objects.filter(utilisateur=user, resultat=JournalConnexion.Resultat.REUSSIE)
        .order_by("-date")[:HISTORIQUE_MAX]
    )
    if not historique:
        return Analyse()

    n = len(historique)
    reseaux = [h.reseau for h in historique]
    appareils = [h.appareil for h in historique]
    heure = _heure(maintenant)

    motifs, regles = [], 0.0
    if contexte.reseau not in reseaux:
        regles += POIDS_NOUVEAU_RESEAU
        motifs.append(MOTIF_RESEAU)
    if contexte.appareil not in appareils:
        regles += POIDS_NOUVEL_APPAREIL
        motifs.append(MOTIF_APPAREIL)
    if user.echecs_connexion >= ECHECS_RECENTS_MIN:
        regles += POIDS_ECHECS_RECENTS
        motifs.append(MOTIF_ECHECS)
    if n >= 5:
        ecart = min(min(abs(heure - _heure(h.date)), 24 - abs(heure - _heure(h.date))) for h in historique)
        if ecart > HEURE_TOLERANCE:
            regles += POIDS_HEURE_INHABITUELLE
            motifs.append(MOTIF_HEURE)
    regles = min(regles, 1.0)

    score_ia = None
    if n >= settings.CONNEXION_HISTORIQUE_MIN:
        vecteur = _vecteur(heure, reseaux.count(contexte.reseau) / n, appareils.count(contexte.appareil) / n, user.echecs_connexion)
        score_ia = _score_ia(historique, vecteur)

    score = regles if score_ia is None else (regles + score_ia) / 2
    seuil = settings.CONNEXION_SEUIL_RISQUE
    if score_ia is not None and score_ia >= seuil and not motifs:
        motifs.append(MOTIF_IA)
    return Analyse(score=round(score, 3), suspecte=score >= seuil, motifs=motifs, score_ia=score_ia)


def journaliser(user, contexte, resultat, analyse=None, methode=JournalConnexion.Methode.MOT_DE_PASSE):
    """Enregistre une tentative et supprime les entrées du compte plus anciennes que la durée de conservation."""
    analyse = analyse or Analyse()
    entree = JournalConnexion.objects.create(
        utilisateur=user,
        ip=contexte.ip,
        reseau=contexte.reseau,
        appareil=contexte.appareil,
        user_agent=contexte.user_agent,
        echecs_avant=user.echecs_connexion,
        resultat=resultat,
        score_risque=None if resultat in ECHECS_SANS_SCORE else analyse.score,
        suspecte=analyse.suspecte,
        motifs=analyse.motifs,
        methode=methode,
    )
    limite = timezone.now() - timedelta(days=settings.CONNEXION_JOURNAL_JOURS)
    JournalConnexion.objects.filter(utilisateur=user, date__lt=limite).delete()
    return entree


def appareil_connu(user, contexte):
    """L'appareil (navigateur + système) a déjà servi à une connexion réussie du compte."""
    return JournalConnexion.objects.filter(
        utilisateur=user, resultat=JournalConnexion.Resultat.REUSSIE, appareil=contexte.appareil
    ).exists()
