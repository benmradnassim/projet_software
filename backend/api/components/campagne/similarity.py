from functools import lru_cache
from hashlib import sha256

from django.core.cache import cache
from rest_framework import serializers


MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
VECTOR_CACHE_TIMEOUT = 24 * 60 * 60


class ComparaisonCampagneSerializer(serializers.Serializer):
    campagne_id = serializers.IntegerField(required=False, min_value=1)
    titre = serializers.CharField(max_length=200)
    description = serializers.CharField(max_length=10000)
    categorie = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
    )


@lru_cache(maxsize=1)
def get_encoder():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(
        MODEL_NAME,
        device="cpu",
        trust_remote_code=False,
    )


def texte_campagne(titre, description, categorie):
    return f"{titre}\n{categorie}\n{description}"


def cle_vecteur(texte):
    empreinte = sha256(f"{MODEL_NAME}\n{texte}".encode("utf-8")).hexdigest()
    return f"campagnes:similarite:v1:{empreinte}"


def comparer_campagnes(source, campagnes):
    texte = texte_campagne(
        source["titre"],
        source["description"],
        source.get("categorie", ""),
    )

    textes = [
        texte_campagne(campagne.titre, campagne.description, campagne.categorie)
        for campagne in campagnes
    ]

    cles = [cle_vecteur(texte_candidat) for texte_candidat in textes]
    textes_par_cle = dict(zip(cles, textes))
    vecteurs = cache.get_many(textes_par_cle)
    cles_manquantes = [cle for cle in textes_par_cle if cle not in vecteurs]

    nouveaux_vecteurs = get_encoder().encode(
        [texte, *(textes_par_cle[cle] for cle in cles_manquantes)],
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    if cles_manquantes:
        ajouts = dict(zip(cles_manquantes, nouveaux_vecteurs[1:]))
        cache.set_many(ajouts, timeout=VECTOR_CACHE_TIMEOUT)
        vecteurs.update(ajouts)

    scores = [vecteurs[cle] @ nouveaux_vecteurs[0] for cle in cles]

    classees = sorted(
        zip(campagnes, scores),
        key=lambda paire: float(paire[1]),
        reverse=True,
    )

    return [
        {
            "id": campagne.id,
            "titre": campagne.titre,
            "categorie": campagne.categorie,
            "similarite": round(max(0, min(1, float(score))) * 100),
        }
        for campagne, score in classees
    ]