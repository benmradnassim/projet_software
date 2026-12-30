
from signalements_ia.services.analyse_signalement_service import (
    analyser_signalement
)


textes = [
    "Tu es un idiot, tu ne vaux rien.",
    "Il m'a dit qu'il allait me frapper si je revenais.",
    "Depuis plusieurs semaines, il m'envoie des messages pour m'humilier.",
    "Il faut chasser tous les membres de ce groupe.",
    "Le lampadaire de ma rue ne fonctionne plus."
]

for texte in textes:
    resultat = analyser_signalement(texte)

    print("\n" + "=" * 60)
    print("Signalement :", texte)
    print("Catégorie finale :", resultat["categorie"])
    print("Catégorie modèle :", resultat["categorie_modele"])
    print("Catégories dictionnaire :", resultat["categories_dictionnaire"])
    print("Score modèle :", resultat["score"])
    print("Source :", resultat["source_decision"])
    print("À vérifier :", resultat["a_verifier"])
