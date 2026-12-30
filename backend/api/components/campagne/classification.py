import json
import math
import re
import unicodedata

from collections import Counter
from functools import lru_cache
from pathlib import Path


# ========================================
# NETTOYAGE DU TEXTE
# ========================================

def mots(texte):

    texte = unicodedata.normalize(
        "NFKD",
        texte.lower()
    )

    texte = "".join(
        c for c in texte
        if not unicodedata.combining(c)
    )

    mots_ignores = {
        "pour",
        "avec",
        "dans",
        "apres",
        "notre",
        "cette",
        "leur",
        "nous",
        "vous",
        "sans",
    }

    return [
        m for m in re.findall(
            r"[a-z]{4,}",
            texte
        )
        if m not in mots_ignores
    ]


# ========================================
# CHARGEMENT DU MODÈLE
# ========================================

@lru_cache(maxsize=1)
def charger_categories():

    fichier = Path(__file__).with_name(
        "categories.json"
    )

    return json.loads(
        fichier.read_text(
            encoding="utf-8"
        )
    )


# ========================================
# CLASSIFICATION AUTOMATIQUE
# ========================================

def classer(texte):

    modele = charger_categories()

    # Comptage des mots

    compte = Counter(
        mots(texte)
    )

    # Calcul TF-IDF

    vecteur = {

        mot: nombre * modele["idf"][mot]

        for mot, nombre in compte.items()

        if mot in modele["idf"]

    }

    # Aucun mot reconnu

    if not vecteur:

        return {

            "categorie": None,

            "termes": [],

            "scores": [],

        }

    # Normalisation du vecteur

    norme = math.sqrt(

        sum(
            valeur * valeur
            for valeur in vecteur.values()
        )

    )

    # Contribution des mots

    contributions = [

        {

            mot: valeur / norme * poids[mot]

            for mot, valeur in vecteur.items()

        }

        for poids in modele["poids"]

    ]

    # Régression logistique

    logits = [

        biais + sum(contribution.values())

        for biais, contribution in zip(

            modele["biais"],

            contributions

        )

    ]

    # Recherche de la meilleure catégorie

    meilleur = logits.index(
        max(logits)
    )

    # Calcul des probabilités Softmax

    exponentielles = [

        math.exp(
            valeur - logits[meilleur]
        )

        for valeur in logits

    ]

    total = sum(exponentielles)

    # Classement des catégories

    scores = sorted(

        [

            {

                "nom": nom,

                "score": valeur / total,

            }

            for nom, valeur in zip(

                modele["classes"],

                exponentielles

            )

        ],

        key=lambda element: -element["score"]

    )

    # Extraction des mots les plus influents

    termes = [

        mot

        for mot, valeur in Counter(

            contributions[meilleur]

        ).most_common(4)

        if valeur > 0

    ]

    # Éviter une suggestion avec trop peu de mots

    categorie = (

        modele["classes"][meilleur]

        if len(vecteur) >= 2 and termes

        else None

    )

    return {

        "categorie": categorie,

        "termes": termes,

        "scores": scores,

    }


# ========================================
# TEST LOCAL
# ========================================

if __name__ == "__main__":

    texte = (
        "Cartables et cahiers pour les "
        "élèves de notre école"
    )

    resultat = classer(texte)

    print(
        "Catégorie suggérée :",
        resultat["categorie"]
    )

    print(
        "Termes importants :",
        resultat["termes"]
    )

    print("\nRésultats de classification")

    for element in resultat["scores"]:

        print(

            element["nom"],

            ":",

            round(
                element["score"] * 100,
                2
            ),

            "%"

        )