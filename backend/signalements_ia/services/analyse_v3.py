from functools import lru_cache
from pathlib import Path

import joblib
from sentence_transformers import SentenceTransformer

from .dictionnaire_service import detecter_mots_cles

DATA = Path(__file__).resolve().parents[1] / "data"
ENCODEUR = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

SEUIL_CONFIANCE = 0.5
CATEGORIES_GRAVES = {"menaces", "discours_haineux", "discrimination"}


@lru_cache(maxsize=1)
def charger():
    return SentenceTransformer(ENCODEUR), joblib.load(DATA / "classifieur.joblib")


def analyser_signalement_v3(texte):
    if not isinstance(texte, str) or not texte.strip():
        return {"categorie": "autre", "score": 0.0,
                "source": "aucune", "a_verifier": True}

    encodeur, clf = charger()
    probas = clf.predict_proba(
        encodeur.encode([texte], normalize_embeddings=True)
    )[0]
    i = probas.argmax()
    categorie, score = str(clf.classes_[i]), float(probas[i])
    source = "classifieur"

    mots = detecter_mots_cles(texte)["categories"]
    if "menaces" in mots:
        categorie, source = "menaces", "dictionnaire"
    if categorie == "insultes_vulgaires":
        categorie = "insultes"
    a_verifier = (
        score < SEUIL_CONFIANCE
        or categorie in CATEGORIES_GRAVES
        or (categorie == "autre" and bool(mots))
    )

    return {"categorie": categorie, "score": round(score, 4),
            "source": source, "a_verifier": a_verifier}