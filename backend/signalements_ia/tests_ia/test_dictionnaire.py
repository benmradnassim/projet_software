
from signalements_ia.services.dictionnaire_service import (
    detecter_mots_cles
)


textes = [
    "Tu es vraiment un connard.",
    "Je vais te frapper.",
    "Cette publication contient des insultes.",
    "Bonjour, comment allez-vous ?",
    "Je dénonce les personnes qui utilisent des insultes."
]

for texte in textes:

    print("\n--------------------------------")

    print("Texte :", texte)

    resultat = detecter_mots_cles(texte)

    print("Détection :", resultat["detecte"])

    print("Niveau de risque :", resultat["niveau_risque"])

    print("Catégories :", resultat["categories"])

    print("Expressions :", resultat["expressions_detectees"])
