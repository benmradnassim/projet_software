from .analyse_v3 import charger

SEUIL_SIMILARITE = 0.7
TEXTE_PAR_DEFAUT = "Signalement de contenu"
CIBLES = ("publication_id", "commentaire_id", "campagne_id", "evenement_id")


def meme_contenu(a, b):
    return any(
        getattr(a, c) and getattr(a, c) == getattr(b, c) for c in CIBLES
    )


def trouver_similaires(signalement, candidats, limite=5):
    candidats = list(candidats)
    scores = {}

    # La description par défaut ne dit rien : on ne la compare pas
    if signalement.description.strip() != TEXTE_PAR_DEFAUT:
        comparables = [c for c in candidats
                       if c.description.strip() != TEXTE_PAR_DEFAUT]
        if comparables:
            encodeur, _ = charger()
            vecteurs = encodeur.encode(
                [signalement.description] + [c.description for c in comparables],
                normalize_embeddings=True,
            )
            for c, score in zip(comparables, vecteurs[1:] @ vecteurs[0]):
                scores[c.id] = float(score)

    resultats = []
    for c in candidats:
        meme = meme_contenu(signalement, c)
        score = scores.get(c.id, 0.0)
        if meme or score >= SEUIL_SIMILARITE:
            resultats.append({
                "id": c.id,
                "description": c.description,
                "statut": c.statut,
                "score": round(score, 2),
                "meme_contenu": meme,
            })

    resultats.sort(key=lambda r: (r["meme_contenu"], r["score"]), reverse=True)
    return resultats[:limite]