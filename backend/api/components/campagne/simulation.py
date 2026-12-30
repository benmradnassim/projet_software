from datetime import date, timedelta
from math import isfinite

from .prediction import predire


def simuler(c, params):

    # Récupération des paramètres virtuels

    taux = float(
        str(params.get("taux", "")).replace(",", ".")
    )

    m = float(str(params.get("montant", "")))

    j = int(str(params.get("jours", "")))

    d = date.fromisoformat(
        str(params.get("debut", ""))
    )

    # Validation des paramètres

    if not isfinite(taux) or taux <= 0:
        raise ValueError("Taux invalide")

    if not 2 <= j <= 60:
        raise ValueError("Durée invalide")

    if not 50 <= m / taux <= 100000:
        raise ValueError("Objectif hors domaine")

    # Fonction de prédiction avec le modèle existant

    def score(montant, jours, debut):

        fin = debut + timedelta(days=jours - 1)

        probabilite = predire(
            c.titre,
            debut,
            fin,
            montant,
            taux
        )

        return round(probabilite * 100, 1)

    # Campagne originale

    a = float(c.objectif_montant)

    b = (c.date_fin - c.date_debut).days + 1

    t = c.date_debut

    initial = score(a, b, t)

    # Comparaison des deux campagnes

    resultat = {

        "initial": initial,

        "simulation": score(m, j, d),

        "effets": {

            "Objectif": round(
                score(m, b, t) - initial,
                1
            ),

            "Durée": round(
                score(a, j, t) - initial,
                1
            ),

            "Lancement": round(
                score(a, b, d) - initial,
                1
            ),

        },

        "choix": [],

    }

    # Génération automatique des stratégies

    if params.get("generer") is True:

        strategies = [
            ("Prudent", 0.8),
            ("Équilibré", 1),
            ("Ambitieux", 1.2)
        ]

        for nom, facteur in strategies:

            montant = round(m * facteur, 3)

            if not 50 <= montant / taux <= 100000:
                continue

            options = []

            # Exploration de plusieurs durées

            for jours in [
                j,
                max(2, j - 7),
                min(60, j + 7)
            ]:

                # Exploration de plusieurs dates

                for delta in [0, 3, 7, 14]:

                    debut = d + timedelta(days=delta)

                    options.append({

                        "nom": nom,

                        "montant": montant,

                        "jours": jours,

                        "debut": debut.isoformat(),

                        "score": score(
                            montant,
                            jours,
                            debut
                        )

                    })

            # Meilleure combinaison pour cette stratégie

            meilleure = max(
                options,
                key=lambda x: x["score"]
            )

            resultat["choix"].append(meilleure)

    return resultat