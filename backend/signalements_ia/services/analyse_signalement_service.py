
from .dictionnaire_service import detecter_mots_cles
from .classification_service import classifier_signalement


def analyser_signalement(texte):
    """
    Combine la détection par dictionnaire et la classification Zero-Shot.
    Le dictionnaire apporte des indices ; le modèle propose la catégorie.
    """

    if not isinstance(texte, str) or not texte.strip():
        return {
            "categorie": "autre",
            "score": 0.0,
            "categories_scores": {},
            "mots_cles": {
                "detecte": False,
                "niveau_risque": "faible",
                "categories": [],
                "expressions_detectees": [],
                "nombre_occurrences": 0
            },
            "categorie_modele": "autre",
            "categories_dictionnaire": [],
            "source_decision": "aucune",
            "a_verifier": True
        }

    # 1. Détection des expressions connues
    resultat_dictionnaire = detecter_mots_cles(texte)

    # 2. Classification sémantique par le modèle
    resultat_modele = classifier_signalement(texte)

    categorie_modele = resultat_modele["categorie"]
    score = resultat_modele["score"]

    categories_dictionnaire = resultat_dictionnaire["categories"]

    # 3. Catégorie proposée initialement par le modèle
    categorie_finale = categorie_modele
    source_decision = "modele"
    a_verifier = score < 0.35

    # 4. Combinaison des deux résultats

    # Le modèle ne reconnaît aucune catégorie,
    # mais le dictionnaire détecte une seule catégorie.
    if categorie_modele == "autre" and len(categories_dictionnaire) == 1:
        categorie_finale = categories_dictionnaire[0]
        source_decision = "dictionnaire"
        a_verifier = True

    # Les deux méthodes détectent la même catégorie.
    elif categorie_modele in categories_dictionnaire:
        source_decision = "modele+dictionnaire"

    # Les deux méthodes donnent des résultats différents.
    elif categories_dictionnaire:
        source_decision = "modele_avec_conflit"
        a_verifier = True

    # 5. Résultat global
    return {
        "categorie": categorie_finale,
        "score": score,
        "categories_scores": resultat_modele["categories_scores"],
        "categorie_modele": categorie_modele,
        "categories_dictionnaire": categories_dictionnaire,
        "mots_cles": resultat_dictionnaire,
        "source_decision": source_decision,
        "a_verifier": a_verifier
    }
