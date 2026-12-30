from functools import lru_cache

from transformers import pipeline

from signalements_ia.services.dictionnaire_service import (
    detecter_mots_cles,
)


# =====================================================
# 1. CONFIGURATION
# =====================================================

MODEL_NAME = "Horizon-Labs/multilingual-zeroshot-small"

SEUIL_VERIFICATION = 0.35
SEUIL_ECART = 0.08


# =====================================================
# 2. CATEGORIES
# =====================================================

CATEGORIES = [
    "a personal insult or verbal attack directed at someone",
    "a vulgar insult or obscene name directed at a person",
    "repeated bullying, intimidation or harassment of a person",
    "a direct threat to physically hurt or harm someone",
    "discrimination against someone based on their origin or identity",
    "hate speech calling for the exclusion or elimination of a group",
    "profanity or vulgar expressions used without attacking a person",
    "an ordinary report about a non-abusive problem"
]

CORRESPONDANCE = {
    CATEGORIES[0]: "insultes",
    CATEGORIES[1]: "insultes_vulgaires",
    CATEGORIES[2]: "harcelement",
    CATEGORIES[3]: "menaces",
    CATEGORIES[4]: "discrimination",
    CATEGORIES[5]: "discours_haineux",
    CATEGORIES[6]: "expressions_vulgaires",
    CATEGORIES[7]: "autre",
}


# =====================================================
# 3. CHARGEMENT DU MODELE
# =====================================================

@lru_cache(maxsize=1)
def charger_modele():

    return pipeline(
        "zero-shot-classification",
        model=MODEL_NAME,
        device=-1,
    )


# =====================================================
# 4. CLASSIFICATION + DICTIONNAIRE
# =====================================================

def classifier_signalement(texte):

    if not isinstance(texte, str) or not texte.strip():

        return {
            "categorie": "autre",
            "categorie_modele": "autre",
            "categorie_suggeree": None,
            "score": 0.0,
            "categories_scores": {},
            "mots_cles": {
                "detecte": False,
                "niveau_risque": "faible",
                "categories": [],
                "expressions_detectees": [],
                "nombre_occurrences": 0,
            },
            "source": "aucune",
            "a_verifier": True,
            "raisons_verification": ["texte_vide"],
        }

    # -------------------------------------------------
    # 1. Détection par dictionnaire
    # -------------------------------------------------

    resultat_dictionnaire = detecter_mots_cles(texte)

    categories_dictionnaire = resultat_dictionnaire["categories"]

    # -------------------------------------------------
    # 2. Classification par IA
    # -------------------------------------------------

    modele = charger_modele()

    resultat = modele(
        texte,
        candidate_labels=CATEGORIES,
        hypothesis_template="This report is about {}.",
        multi_label=False,
    )

    scores = {
        CORRESPONDANCE[label]: round(float(score), 4)
        for label, score in zip(
            resultat["labels"],
            resultat["scores"],
        )
    }

    categorie_modele = CORRESPONDANCE[resultat["labels"][0]]

    meilleur_score = float(resultat["scores"][0])

    # -------------------------------------------------
    # 3. Comparaison des deux résultats
    # -------------------------------------------------

    categorie_suggeree = None

    if len(categories_dictionnaire) == 1:
        categorie_suggeree = categories_dictionnaire[0]

    accord = (
        categorie_suggeree is not None
        and categorie_suggeree == categorie_modele
    )

    # La catégorie finale reste celle du modèle.
    # Le dictionnaire sert d'indice complémentaire.
    categorie_finale = categorie_modele

    # -------------------------------------------------
    # 4. Calcul de l'écart entre les deux meilleurs scores
    # -------------------------------------------------

    scores_tries = sorted(
        [float(score) for score in resultat["scores"]],
        reverse=True,
    )

    if len(scores_tries) >= 2:
        ecart = scores_tries[0] - scores_tries[1]
    else:
        ecart = 0.0

    # -------------------------------------------------
    # 5. Déterminer si une vérification est nécessaire
    # -------------------------------------------------

    raisons = []

    if meilleur_score < SEUIL_VERIFICATION:
        raisons.append("score_faible")

    if ecart < SEUIL_ECART:
        raisons.append("categories_trop_proches")

    if len(categories_dictionnaire) > 1:
        raisons.append("plusieurs_categories_dictionnaire")

    if (
        categorie_suggeree is not None
        and categorie_suggeree != categorie_modele
    ):
        raisons.append("desaccord_modele_dictionnaire")

    # -------------------------------------------------
    # 6. Déterminer la source
    # -------------------------------------------------

    if resultat_dictionnaire["detecte"]:
        source = "modele+dictionnaire"
    else:
        source = "modele"

    # -------------------------------------------------
    # 7. Résultat final
    # -------------------------------------------------

    return {
        "categorie": categorie_finale,
        "categorie_modele": categorie_modele,
        "categorie_suggeree": categorie_suggeree,
        "score": round(meilleur_score, 4),
        "categories_scores": scores,
        "mots_cles": resultat_dictionnaire,
        "source": source,
        "accord_modele_dictionnaire": accord,
        "ecart_scores": round(ecart, 4),
        "a_verifier": len(raisons) > 0,
        "raisons_verification": raisons,
    }