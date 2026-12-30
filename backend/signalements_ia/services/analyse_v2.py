from .dictionnaire_service import detecter_mots_cles
from .moderation_service import analyser_toxicite
from .classification_service import charger_modele

SEUIL_BAS = 0.15
SEUIL_HAUT = 0.5

PRIORITE = [
    "menaces", "discours_haineux", "discrimination", "harcelement",
    "insultes_vulgaires", "insultes", "expressions_vulgaires",
]

LABELS = {
    "une insulte visant une personne": "insultes",
    "une insulte grossière visant une personne": "insultes_vulgaires",
    "une menace de violence contre quelqu'un": "menaces",
    "une discrimination liée à l'origine ou à l'identité": "discrimination",
    "un appel à exclure ou éliminer un groupe": "discours_haineux",
    "des grossièretés qui ne visent personne": "expressions_vulgaires",
    "du harcèlement ou de l'intimidation": "harcelement",
}


def resultat(categorie, source, a_verifier):
    return {"categorie": categorie, "source": source, "a_verifier": a_verifier}


def analyser_signalement_v2(texte):
    if not isinstance(texte, str) or not texte.strip():
        return resultat("autre", "aucune", True)

    # 1. Dictionnaire prioritaire
    trouvees = detecter_mots_cles(texte)["categories"]
    if trouvees:
        categorie = min(trouvees, key=PRIORITE.index)
        return resultat(categorie, "dictionnaire", len(trouvees) > 1)

    scores = analyser_toxicite(texte)["scores"]

    # 2. Signaux précis du modèle de toxicité
    if scores.get("threat", 0.0) >= 0.5:
        return resultat("menaces", "toxicite", True)
    if scores.get("identity_attack", 0.0) >= 0.3:
        return resultat("discrimination", "toxicite", True)

    # 3. Signal général
    signal = max(scores.get("toxicity", 0.0), scores.get("insult", 0.0))
    if signal < SEUIL_HAUT:
        # zone grise : pas de catégorie forcée, l'administrateur vérifie
        return resultat("autre", "toxicite", signal >= SEUIL_BAS)

    # 4. Message clairement toxique : zero-shot
    sortie = charger_modele()(
        texte,
        candidate_labels=list(LABELS),
        hypothesis_template="Ce message contient {}.",
        multi_label=False,
    )
    categorie = LABELS[sortie["labels"][0]]

    if categorie == "insultes_vulgaires" and scores.get("obscene", 0.0) < 0.5:
        categorie = "insultes"

    ecart = sortie["scores"][0] - sortie["scores"][1]
    return resultat(categorie, "zero-shot", ecart < 0.15)