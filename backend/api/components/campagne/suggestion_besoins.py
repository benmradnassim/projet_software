from collections import Counter
from functools import lru_cache

from rest_framework import serializers

from api.models import Campagne


class SuggestionBesoinsSerializer(serializers.Serializer):
    titre = serializers.CharField(max_length=200)
    description = serializers.CharField(max_length=10000)


class DonneesInsuffisantes(Exception):
    pass


def articles_de(campagne):
    articles = set()

    for besoin in campagne.besoins or []:
        if isinstance(besoin, (list, tuple)) and besoin:
            nom = str(besoin[0]).strip().casefold()
            if nom:
                articles.add(nom)

    return articles


@lru_cache(maxsize=1)
def entrainer_modele_besoins():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.multiclass import OneVsRestClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import MultiLabelBinarizer

    campagnes = Campagne.objects.filter(
        statut__in=[Campagne.Statut.EN_COURS, Campagne.Statut.CLOTUREE],
    ).only("titre", "description", "besoins")

    exemples = []

    for campagne in campagnes:
        articles = articles_de(campagne)
        if articles:
            texte = f"{campagne.titre}\n{campagne.description}"
            exemples.append((texte, articles))

    frequences = Counter(
        article for _, articles in exemples for article in articles
    )

    classes = sorted(
        article for article, total in frequences.items()
        if total >= 2 and len(exemples) - total >= 2
    )

    if not classes:
        raise DonneesInsuffisantes(
            "Pas assez d’exemples. Il faut deux campagnes avec un même article "
            "et deux autres campagnes avec des besoins différents."
        )

    etiquettes = MultiLabelBinarizer(classes=classes)
    articles_retenus = set(classes)
    reponses = etiquettes.fit_transform([
        articles & articles_retenus for _, articles in exemples
    ])

    modele = make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), strip_accents="unicode"),
        OneVsRestClassifier(LogisticRegression()),
    )

    modele.fit([texte for texte, _ in exemples], reponses)
    return modele, etiquettes.classes_


def suggerer_articles(modele, classes, titre, description):
    probabilites = modele.predict_proba([f"{titre}\n{description}"])[0]

    # Avec un seul article, scikit-learn renvoie les scores absent et présent.
    if len(classes) == 1:
        probabilites = probabilites[-1:]

    propositions = sorted(
        zip(classes, probabilites),
        key=lambda paire: paire[1],
        reverse=True,
    )

    return [
        {"article": article, "score": round(float(score) * 100)}
        for article, score in propositions[:3]
        if score >= 0.5
    ]