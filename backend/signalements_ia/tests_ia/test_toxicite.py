
from transformers import pipeline

MODEL_NAME = "Horizon-Labs/multilingual-toxicity-small"


def main():
    print("=" * 60)
    print("TEST DU MODELE DE DETECTION DE TOXICITE")
    print("=" * 60)

    print("\nChargement du modèle...")
    print("Le premier téléchargement peut prendre quelques minutes.")

    try:
        moderateur = pipeline(
            "text-classification",
            model=MODEL_NAME,
            device=-1
        )

        print("\nModèle chargé avec succès !")

    except Exception as erreur:
        print("\nErreur lors du chargement du modèle :")
        print(erreur)
        return

    textes = [
        "Tu es vraiment un idiot, personne ne t'aime.",
        "Je vais te frapper si tu continues.",
        "Je respecte toutes les personnes de mon quartier.",
        "Les personnes de cette origine sont inferieures.",
        "Bonjour, comment allez-vous aujourd'hui ?",
        "Je dénonce les insultes et le harcèlement sur cette publication."
    ]

    for i, texte in enumerate(textes, start=1):

        print("\n" + "=" * 60)
        print(f"TEST {i}")
        print("=" * 60)

        print("\nTexte :", texte)

        try:
            resultats = moderateur(
                texte,
                top_k=None,
                truncation=True
            )

            # Certains pipelines renvoient une liste imbriquée
            if resultats and isinstance(resultats[0], list):
                resultats = resultats[0]

            print("\nScores de détection :")

            for resultat in sorted(
                resultats,
                key=lambda x: x["score"],
                reverse=True
            ):
                print(
                    f"{resultat['label']:<20} : "
                    f"{resultat['score']:.4f}"
                )

            # Recherche du score global de toxicité
            scores = {
                r["label"]: r["score"]
                for r in resultats
            }

            score_toxicite = scores.get("toxicity", 0)

            print("\nScore global :", round(score_toxicite, 4))

            if score_toxicite >= 0.5:
                print("Résultat : CONTENU POTENTIELLEMENT TOXIQUE")
            else:
                print("Résultat : RISQUE DE TOXICITÉ NON ÉLEVÉ")

        except Exception as erreur:
            print("Erreur pendant l'analyse :", erreur)

    print("\n" + "=" * 60)
    print("FIN DES TESTS")
    print("=" * 60)


if __name__ == "__main__":
    main()
