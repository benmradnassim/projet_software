import logging

from .analyse_v3 import analyser_signalement_v3

logger = logging.getLogger(__name__)


def texte_a_analyser(signalement):
    # On analyse le contenu signalé ; sinon la description
    if signalement.commentaire:
        return signalement.commentaire.contenu
    if signalement.publication:
        return signalement.publication.contenu
    return signalement.description


def appliquer_analyse(signalement):
    try:
        resultat = analyser_signalement_v3(texte_a_analyser(signalement))
        signalement.categorie = resultat["categorie"]
        signalement.score_ia = resultat["score"]
        signalement.a_verifier = resultat["a_verifier"]
    except Exception:
        # Une panne de l'IA ne doit pas bloquer le signalement
        logger.exception("Analyse IA impossible")
        signalement.a_verifier = True

    signalement.save(update_fields=["categorie", "score_ia", "a_verifier"])