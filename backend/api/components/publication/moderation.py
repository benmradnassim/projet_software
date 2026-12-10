"""
Modération automatique des publications et des commentaires (US 7.6), par un modèle d'IA.

Le texte est analysé AVANT l'enregistrement (ajout ou modification) :

- score >= SEUIL_BLOCAGE : le contenu est refusé (erreur 400, rien n'est enregistré) ;
- score >= SEUIL_REVUE   : le contenu est enregistré « en attente » et part dans la file
                            de modération ; il reste invisible tant qu'un admin ne l'a pas gardé ;
- sinon                  : le contenu est publié directement.

Le score de toxicité vient d'un classifieur Hugging Face (transformers) exécuté en local :
aucune donnée n'est envoyée à un service externe. Le modèle est choisi par le réglage
MODERATION_MODELE (variable d'environnement du même nom) et chargé une seule fois, au premier
appel. Il est téléchargé automatiquement dans le cache Hugging Face la première fois.

Si le modèle ne peut pas être chargé (torch/transformers absents, pas de réseau au premier
lancement…), rien n'est publié automatiquement : tout contenu part « en attente » pour un
admin, avec le motif « Modèle IA indisponible ».

Les indices d'arnaque (paiement hors plateforme) sont une règle métier propre à Moubedra,
pas de la toxicité : un classifieur de toxicité ne les voit pas, ils restent donc vérifiés à part.
"""
import logging
import re
import threading
import unicodedata
from dataclasses import dataclass, field

from django.conf import settings

logger = logging.getLogger(__name__)

SEUIL_BLOCAGE = 0.7
SEUIL_REVUE = 0.3

MOTIF_TOXICITE = "Contenu toxique (IA)"
MOTIF_INDISPONIBLE = "Modèle IA indisponible : vérification manuelle"
MOTIF_ARNAQUE = "Arnaque possible"

# Étiquettes que les classifieurs courants utilisent pour la classe « toxique »
ETIQUETTES_TOXIQUES = {"toxic", "toxique", "toxicity", "label_1", "1", "offensive", "hate"}

# Règle métier : indices de paiement hors plateforme -> poids
INDICES_ARNAQUE = {
    "rib": 0.4,
    "western union": 0.5,
    "envoyez directement": 0.4,
    "pas besoin de passer par l'appli": 0.4,
}


class ModeleIndisponible(Exception):
    pass


@dataclass
class Analyse:
    score: float
    motif: str = ""
    mots: list = field(default_factory=list)

    @property
    def bloque(self):
        return self.score >= SEUIL_BLOCAGE

    @property
    def a_revoir(self):
        return SEUIL_REVUE <= self.score < SEUIL_BLOCAGE


# ---------- modèle ----------

_verrou = threading.Lock()
_classifieur = None
_erreur_chargement = None


def _charger_classifieur():
    """Charge le pipeline une seule fois (thread-safe). Lève ModeleIndisponible en cas d'échec."""
    global _classifieur, _erreur_chargement
    if _classifieur is not None:
        return _classifieur
    if _erreur_chargement is not None:
        raise ModeleIndisponible(_erreur_chargement)
    with _verrou:
        if _classifieur is None and _erreur_chargement is None:
            nom = getattr(settings, "MODERATION_MODELE", "")
            try:
                from transformers import pipeline

                _classifieur = pipeline("text-classification", model=nom, top_k=None, truncation=True, device=-1)
                logger.info("Modèle de modération chargé : %s", nom)
            except Exception as exc:  # torch absent, modèle introuvable, pas de réseau…
                _erreur_chargement = f"{nom} : {exc}"
                logger.error("Modèle de modération indisponible (%s)", _erreur_chargement)
    if _classifieur is None:
        raise ModeleIndisponible(_erreur_chargement)
    return _classifieur


def probabilites_toxicite(textes):
    """Probabilité (0..1) que chaque texte soit toxique, d'après le modèle. Traite les textes par lot."""
    if not textes:
        return []
    sorties = _charger_classifieur()(list(textes), batch_size=16)
    return [
        sum(d["score"] for d in scores if str(d["label"]).lower() in ETIQUETTES_TOXIQUES)
        for scores in sorties
    ]


def precharger():
    """Charge le modèle à l'avance (au démarrage du serveur) ; ne lève jamais."""
    try:
        _charger_classifieur()
    except ModeleIndisponible:
        pass


# ---------- analyse ----------

def _normaliser(texte):
    texte = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode("ascii")
    return texte.lower().replace("’", "'")


def _score_arnaque(texte):
    texte = _normaliser(texte)
    trouves = [i for i in INDICES_ARNAQUE if re.search(rf"(?<![a-z0-9]){re.escape(i)}s?(?![a-z0-9])", texte)]
    return min(sum(INDICES_ARNAQUE[i] for i in trouves), 1.0), trouves


def analyser_contenu(*textes):
    """Analyse un ou plusieurs textes (titre, contenu…) et renvoie une `Analyse`."""
    texte = " ".join(t.strip() for t in textes if t and t.strip())
    if not texte:
        return Analyse(score=0.0)

    score_arnaque, indices = _score_arnaque(texte)
    try:
        score_ia = probabilites_toxicite([texte[:5000]])[0]
    except ModeleIndisponible:
        # pas de publication automatique sans modèle : un admin décide
        return Analyse(score=max(SEUIL_REVUE, min(score_arnaque, SEUIL_BLOCAGE - 0.01)), motif=MOTIF_INDISPONIBLE, mots=indices)

    motifs = []
    if score_ia >= SEUIL_REVUE:
        motifs.append(MOTIF_TOXICITE)
    if score_arnaque >= SEUIL_REVUE:
        motifs.append(MOTIF_ARNAQUE)
    return Analyse(score=round(max(score_ia, score_arnaque), 2), motif=" / ".join(motifs), mots=indices)


def mots_toxiques(texte, max_mots=80, max_etapes=6):
    """
    Mots responsables du score toxique, pour les surligner dans la file de modération.

    Méthode par occlusion : on retire, un à un, le mot dont l'absence fait le plus baisser
    la probabilité donnée par le modèle, jusqu'à ce que le texte ne soit plus jugé toxique.
    Les mots retirés sont ceux que le modèle a « utilisés ». Réservé à la file admin
    (un passage du modèle par mot restant à chaque étape).
    """
    mots = re.findall(r"[\w’'-]+", texte or "")[:max_mots]
    try:
        score = probabilites_toxicite([" ".join(mots)])[0] if mots else 0.0
        retires, seuls = [], None
        while score >= SEUIL_REVUE and len(retires) < max_etapes:
            restants = [i for i in range(len(mots)) if i not in retires]
            if not restants:
                break
            variantes = [" ".join(mots[j] for j in restants if j != i) for i in restants]
            scores = probabilites_toxicite(variantes)
            meilleur = min(range(len(restants)), key=scores.__getitem__)
            if score - scores[meilleur] >= 0.05:
                retires.append(restants[meilleur])
                score = scores[meilleur]
                continue
            # Plusieurs passages toxiques : en retirer un seul ne change rien. On retire alors
            # le mot le plus toxique pris seul (seuil strict : un mot isolé est mal noté).
            if seuls is None:
                seuls = probabilites_toxicite(mots)
            candidat = max(restants, key=seuls.__getitem__)
            if seuls[candidat] < 0.95:
                break
            retires.append(candidat)
            score = probabilites_toxicite([" ".join(mots[j] for j in restants if j != candidat)])[0]
    except ModeleIndisponible:
        return []
    return list(dict.fromkeys(mots[i] for i in sorted(retires)))


MESSAGE_BLOCAGE = "Votre message a été bloqué par la modération automatique : reformulez-le de façon respectueuse."
