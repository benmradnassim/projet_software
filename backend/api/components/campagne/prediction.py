import json
import math
import struct

from datetime import date
from functools import lru_cache
from pathlib import Path


# =====================================================
# Chargement du modèle Machine Learning
# =====================================================

@lru_cache(maxsize=1)
def charger():

    fichier = Path(__file__).with_name(
        "succes.json"
    )

    data = json.loads(
        fichier.read_text(encoding="utf-8")
    )

    if (
        not data["arbres"]
        or data["classes"] != [0, 1]
    ):
        raise ValueError(
            "Modèle incompatible"
        )

    return data


# =====================================================
# Prédiction du succès d'une campagne
# =====================================================

def predire(
    titre,
    debut,
    fin,
    objectif_tnd,
    tnd_par_usd
):

    # Conversion des dates

    debut = date.fromisoformat(str(debut))

    fin = date.fromisoformat(str(fin))


    # Calcul de la durée

    duree = (fin - debut).days + 1


    # Nettoyage du titre

    titre = titre.strip()


    # Conversion du montant en dollars

    taux = float(tnd_par_usd)

    if not math.isfinite(taux) or taux <= 0:

        raise ValueError(
            "Taux de change invalide"
        )

    usd = float(objectif_tnd) / taux


    # Validation des données

    if not 50 <= usd <= 100000 or not 2 <= duree <= 60:

        raise ValueError(
            "Hors domaine : 50 à 100000 USD "
            "et 2 à 60 jours"
        )

    if not 3 <= len(titre) <= 150:

        raise ValueError(
            "Titre de 3 à 150 caractères requis"
        )


    # Préparation des mêmes variables que sur Colab

    valeurs = {

        "log_objectif_usd":
            math.log1p(usd),

        "duree_jours":
            duree,

        "longueur_titre":
            len(titre),

        "nombre_mots":
            len(titre.split()),

        "mois":
            debut.month,

        "jour_semaine":
            debut.weekday(),

    }


    # Chargement des arbres entraînés

    data = charger()


    # Conversion en float32 comme Scikit-learn

    x = [

        struct.unpack(
            "f",
            struct.pack("f", valeurs[k])
        )[0]

        for k in data["colonnes"]

    ]


    scores = []


    # Parcours des arbres de décision

    for arbre in data["arbres"]:

        i = 0

        while arbre["gauche"][i] != -1:

            gauche = (
                x[arbre["variable"][i]]
                <= arbre["seuil"][i]
            )

            i = arbre[
                "gauche" if gauche else "droite"
            ][i]


        # Probabilité de réussite dans la feuille

        feuille = arbre["valeurs"][i]

        scores.append(
            feuille[1] / sum(feuille)
        )


    # Moyenne des probabilités des arbres

    return sum(scores) / len(scores)


# =====================================================
# Test local du modèle
# =====================================================

if __name__ == "__main__":

    score = predire(

        "Un cartable pour chaque enfant",

        "2026-12-01",

        "2027-01-15",

        1555,

        3.0

    )

    print(
        "Score expérimental Kickstarter : "
        "{:.1%}".format(score)
    )