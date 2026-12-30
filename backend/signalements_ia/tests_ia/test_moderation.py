
from signalements_ia.services.moderation_service import analyser_toxicite


def main():
    textes = [
        "Tu es vraiment un idiot, personne ne t'aime.",
        "Je vais te frapper si tu continues.",
        "Bonjour, comment allez-vous aujourd'hui ?",
        "Les personnes de cette origine sont inferieures.",
        "Je dénonce les insultes et le harcèlement sur cette publication.",
    ]

    for i, texte in enumerate(textes, start=1):
        print("\n" + "=" * 60)
        print(f"TEST {i}")
        print("=" * 60)

        print("Texte :", texte)

        resultat = analyser_toxicite(texte)

        print("Score IA :", resultat["score_ia"])
        print("Niveau de risque :", resultat["niveau_risque"])
        print("Catégories :", resultat["categories"])
        print("Scores détaillés :", resultat["scores"])

        print(
            "Expressions détectées :",
            resultat["mots_cles"]["expressions_detectees"]
        )


if __name__ == "__main__":
    main()
