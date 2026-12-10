"""Sondages des publications de type « Question »."""
from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime


def creer_details(options, duree_jours):
    return {"options": options, "date_fin": (timezone.now() + timedelta(days=duree_jours)).isoformat()}


def libelles(details):
    """Textes des réponses (les données de démo stockent des couples [texte, pourcentage])."""
    options = (details or {}).get("options") or []
    return [o[0] if isinstance(o, (list, tuple)) else o for o in options]


def est_termine(details):
    fin = parse_datetime((details or {}).get("date_fin") or "")
    return bool(fin and fin <= timezone.now())


def resultats(publication, user=None):
    """Détails du sondage pour l'interface : { options: [[texte, %]], votes, mon_vote, termine, date_fin, fin }."""
    details = publication.details
    textes = libelles(details)
    # votes de départ des données de démo (pourcentages + total)
    depart = details.get("votes") or 0
    compte = [round(o[1] * depart / 100) if isinstance(o, (list, tuple)) else 0 for o in details["options"]]
    mon_vote = None
    for vote in publication.votes.all():
        if vote.option < len(compte):
            compte[vote.option] += 1
        if user and user.is_authenticated and vote.utilisateur_id == user.id:
            mon_vote = vote.option
    total = sum(compte)
    return {
        "options": [[t, round(100 * n / total) if total else 0] for t, n in zip(textes, compte)],
        "votes": total,
        "mon_vote": mon_vote,
        "termine": est_termine(details),
        "date_fin": details.get("date_fin"),
        "fin": details.get("fin", ""),
    }
