
from functools import lru_cache

from transformers import pipeline

from signalements_ia.services.dictionnaire_service import (
    detecter_mots_cles,
)


MODEL_NAME = "Horizon-Labs/multilingual-toxicity-small"


# Le modèle est chargé une seule fois, puis réutilisé.
@lru_cache(maxsize=1)
def charger_modele():
    return pipeline(
        "text-classification",
        model=MODEL_NAME,
        top_k=None,
        device=-1,  # CPU
    )


def analyser_toxicite(texte):
    """
    Analyse un texte avec le modèle IA et le dictionnaire.
    Ne modifie aucun contenu de Publication ou Commentaire.
    """

    if not isinstance(texte, str) or not texte.strip():
        return {
            "score_ia": 0.0,
            "niveau_risque": "faible",
            "categories": [],
            "scores": {},
            "mots_cles": {
                "detecte": False,
                "niveau_risque": "faible",
                "categories": [],
                "expressions_detectees": [],
                "nombre_occurrences": 0,
            },
        }

    # 1. Analyse par le dictionnaire
    resultat_dictionnaire = detecter_mots_cles(texte)

    # 2. Analyse par le modèle IA
    modele = charger_modele()

    resultats = modele(texte, truncation=True)

    # Compatibilité avec les différentes formes de retour
    if resultats and isinstance(resultats[0], list):
        resultats = resultats[0]

    scores = {
        resultat["label"].lower(): float(resultat["score"])
        for resultat in resultats
    }

    score_toxicite = scores.get("toxicity", 0.0)

    # 3. Déterminer les catégories détectées
    categories = set(resultat_dictionnaire["categories"])

    if scores.get("insult", 0.0) >= 0.5:
        categories.add("insultes")

    if scores.get("identity_attack", 0.0) >= 0.5:
        categories.add("discrimination")

    if scores.get("threat", 0.0) >= 0.5:
        categories.add("menaces")

    if scores.get("obscene", 0.0) >= 0.5:
        categories.add("contenu_obscene")

    if scores.get("sexual_explicit", 0.0) >= 0.5:
        categories.add("contenu_sexuel")

    # 4. Déterminer le niveau de risque
    if (
        score_toxicite >= 0.7
        or scores.get("threat", 0.0) >= 0.5
        or resultat_dictionnaire["niveau_risque"] == "eleve"
    ):
        niveau_risque = "eleve"

    elif (
        score_toxicite >= 0.5
        or resultat_dictionnaire["detecte"]
    ):
        niveau_risque = "moyen"

    else:
        niveau_risque = "faible"

    return {
        "score_ia": round(score_toxicite, 4),
        "niveau_risque": niveau_risque,
        "categories": sorted(categories),
        "scores": {
            categorie: round(score, 4)
            for categorie, score in scores.items()
        },
        "mots_cles": resultat_dictionnaire,
    }
