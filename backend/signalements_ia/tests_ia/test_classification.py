from signalements_ia.services.classification_service import (
    classifier_signalement,
)

textes = [
    "Tu es un idiot, tu ne vaux rien.",
    "Il m'a dit qu'il allait me frapper si je revenais.",
    "Depuis plusieurs semaines, il m'envoie des messages pour m'humilier.",
    "Il faut chasser tous les membres de ce groupe.",
    "Le lampadaire de ma rue ne fonctionne plus.",
]

for texte in textes:

    resultat = classifier_signalement(texte)

    print("\n" + "=" * 60)
    print("Signalement :", texte)
    print("Catégorie finale :", resultat["categorie"])
    print("Catégorie modèle :", resultat["categorie_modele"])
    print("Catégorie suggérée :", resultat["categorie_suggeree"])
    print("Score :", resultat["score"])
    print("Source :", resultat["source"])
    print("Accord :", resultat["accord_modele_dictionnaire"])
    print("À vérifier :", resultat["a_verifier"])
    print("Raisons :", resultat["raisons_verification"])