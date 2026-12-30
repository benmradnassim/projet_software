from functools import lru_cache
import json
import re
import unicodedata
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]
DICTIONNAIRE_PATH = BASE_DIR / "data" / "mots_cles_haineux.json"


def normaliser_texte(texte):
    if not isinstance(texte, str):
        return ""

    texte = texte.lower().strip()

    texte = unicodedata.normalize("NFD", texte)

    texte = "".join(
        c for c in texte
        if unicodedata.category(c) != "Mn"
    )

    texte = re.sub(r"\s+", " ", texte)
    texte = texte.replace("’", "'")

    return texte


@lru_cache(maxsize=1)
def charger_dictionnaire():
    with open(DICTIONNAIRE_PATH, "r", encoding="utf-8") as fichier:
        return json.load(fichier)


def detecter_mots_cles(texte):

    texte_normalise = normaliser_texte(texte)

    if not texte_normalise:
        return {
            "detecte": False,
            "niveau_risque": "faible",
            "categories": [],
            "expressions_detectees": [],
            "nombre_occurrences": 0
        }

    dictionnaire = charger_dictionnaire()

    categories_detectees = []
    expressions_detectees = []

    for categorie, expressions in dictionnaire.items():

        for expression in expressions:

            expression_normalisee = normaliser_texte(expression)

            motif = (
                r"(?<!\w)"
                + re.escape(expression_normalisee)
                + r"(?!\w)"
            )

            if re.search(motif, texte_normalise):

                categories_detectees.append(categorie)

                expressions_detectees.append({
                    "categorie": categorie,
                    "expression": expression
                })

    nombre = len(expressions_detectees)

    if nombre >= 3:
        niveau = "eleve"
    elif nombre >= 1:
        niveau = "moyen"
    else:
        niveau = "faible"

    return {
        "detecte": nombre > 0,
        "niveau_risque": niveau,
        "categories": sorted(set(categories_detectees)),
        "expressions_detectees": expressions_detectees,
        "nombre_occurrences": nombre
    }
