"""Recommandeur hybride avec vectorisation TF-IDF et classement pairwise NumPy."""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, time, timezone
from typing import Any, Mapping, Sequence

import numpy as np


_CHAMPS_INTERDITS = {"verite_terrain", "preferences_latentes"}
_POIDS_SIGNAL = {
    "demande_positive": 0.25,
    "participation_acceptee": 0.65,
    "presence_verifiee": 1.0,
}
_SCORE_NEUTRE = 0.5


def _verifier_absence_verite_terrain(value: Any, contexte: str) -> None:
    """Refuse les données cachées au lieu de risquer de les apprendre par erreur."""
    if isinstance(value, Mapping):
        for cle, contenu in value.items():
            if str(cle).lower() in _CHAMPS_INTERDITS:
                raise ValueError(
                    f"Le champ {cle!r} de {contexte} ne doit pas être fourni au modèle."
                )
            _verifier_absence_verite_terrain(contenu, contexte)
    elif isinstance(value, (list, tuple)):
        for contenu in value:
            _verifier_absence_verite_terrain(contenu, contexte)


def _identifiant(value: Any, nom_champ: str) -> str:
    """Convertit un identifiant en clé de recherche, sans l'utiliser comme feature."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"{nom_champ} est obligatoire.")
    resultat = str(value).strip()
    if not resultat:
        raise ValueError(f"{nom_champ} ne peut pas être vide.")
    return resultat


def _texte(value: Any, nom_champ: str) -> str:
    """Retourne un texte vide pour une valeur absente et refuse les autres types."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{nom_champ} doit être une chaîne de caractères.")
    return value.strip()


def _date_utc(value: Any, nom_champ: str) -> datetime:
    """Lit une date ISO et la convertit en datetime UTC."""
    if isinstance(value, datetime):
        resultat = value
    elif isinstance(value, date):
        resultat = datetime.combine(value, time.min)
    elif isinstance(value, str) and value.strip():
        texte_date = value.strip()
        if texte_date.endswith("Z"):
            texte_date = texte_date[:-1] + "+00:00"
        try:
            resultat = datetime.fromisoformat(texte_date)
        except ValueError as exc:
            raise ValueError(f"{nom_champ} n'est pas une date ISO valide.") from exc
    else:
        raise ValueError(f"{nom_champ} est obligatoire et doit être une date.")

    if resultat.tzinfo is None:
        resultat = resultat.replace(tzinfo=timezone.utc)
    return resultat.astimezone(timezone.utc)


def _normaliser(vecteur: np.ndarray) -> np.ndarray:
    """Normalise un vecteur pour que ses comparaisons par cosinus soient sûres."""
    norme = float(np.linalg.norm(vecteur))
    if norme == 0.0:
        return vecteur
    return vecteur / norme


def _sigmoide(valeurs: np.ndarray) -> np.ndarray:
    """Calcule la sigmoïde sans débordement pour les grandes valeurs."""
    resultat = np.empty_like(valeurs, dtype=np.float64)
    positives = valeurs >= 0
    resultat[positives] = 1.0 / (1.0 + np.exp(-valeurs[positives]))

    exp_valeurs = np.exp(valeurs[~positives])
    resultat[~positives] = exp_valeurs / (1.0 + exp_valeurs)
    return resultat


class TfidfTextEncoder:
    """Transforme les titres et descriptions en vecteurs TF-IDF locaux."""

    def __init__(self) -> None:
        self.vocabulary_: dict[str, int] = {}
        self.idf_: np.ndarray = np.empty(0, dtype=np.float64)
        self.is_fitted_ = False

    @staticmethod
    def _tokeniser(texte: str) -> list[str]:
        """Simplifie le texte français puis extrait des mots reproductibles."""
        texte_sans_accents = unicodedata.normalize("NFKD", texte)
        texte_sans_accents = "".join(
            caractere
            for caractere in texte_sans_accents
            if not unicodedata.combining(caractere)
        )
        return re.findall(r"[a-z0-9]{2,}", texte_sans_accents.lower())

    def fit(self, textes: Sequence[str]) -> "TfidfTextEncoder":
        """Apprend le vocabulaire et les IDF uniquement sur les textes reçus."""
        if isinstance(textes, (str, bytes)) or not textes:
            raise ValueError("Il faut fournir une liste non vide de textes.")
        if any(not isinstance(texte, str) for texte in textes):
            raise ValueError("Chaque texte doit être une chaîne de caractères.")

        documents = [self._tokeniser(texte) for texte in textes]
        vocabulaire = sorted({mot for document in documents for mot in document})
        self.vocabulary_ = {
            mot: index for index, mot in enumerate(vocabulaire)
        }

        frequences = Counter(
            mot
            for document in documents
            for mot in set(document)
        )
        nombre_documents = len(documents)
        self.idf_ = np.asarray(
            [
                math.log(
                    (1.0 + nombre_documents)
                    / (1.0 + frequences[mot])
                )
                + 1.0
                for mot in vocabulaire
            ],
            dtype=np.float64,
        )
        self.is_fitted_ = True
        return self

    def transform(self, textes: Sequence[str]) -> np.ndarray:
        """Vectorise de nouveaux textes avec le vocabulaire déjà appris."""
        if not self.is_fitted_:
            raise ValueError("L'encodeur TF-IDF doit d'abord être entraîné avec fit().")
        if isinstance(textes, (str, bytes)):
            raise ValueError("transform() attend une séquence de textes.")
        if any(not isinstance(texte, str) for texte in textes):
            raise ValueError("Chaque texte doit être une chaîne de caractères.")

        matrice = np.zeros(
            (len(textes), len(self.vocabulary_)),
            dtype=np.float64,
        )
        for ligne, texte in enumerate(textes):
            frequences = Counter(self._tokeniser(texte))
            for mot, frequence in frequences.items():
                colonne = self.vocabulary_.get(mot)
                if colonne is not None:
                    # La fréquence logarithmique limite l'effet d'un mot répété.
                    tf = 1.0 + math.log(frequence)
                    matrice[ligne, colonne] = tf * self.idf_[colonne]
            matrice[ligne] = _normaliser(matrice[ligne])
        return matrice

    def fit_transform(self, textes: Sequence[str]) -> np.ndarray:
        """Apprend le vocabulaire puis transforme les mêmes textes."""
        return self.fit(textes).transform(textes)

    def to_state(self) -> dict[str, Any]:
        """Retourne l'état minimal nécessaire pour transformer de nouveaux textes."""
        if not self.is_fitted_:
            raise ValueError("L'encodeur TF-IDF doit d'abord être entraîné avec fit().")
        return {
            "vocabulary": dict(self.vocabulary_),
            "idf": self.idf_.tolist(),
        }

    @classmethod
    def from_state(cls, state: Mapping[str, Any]) -> "TfidfTextEncoder":
        """Restaure le vocabulaire et les IDF sans réajuster l'encodeur."""
        if not isinstance(state, Mapping):
            raise ValueError("L'état TF-IDF doit être un dictionnaire.")
        vocabulary = state.get("vocabulary")
        idf_values = state.get("idf")
        if not isinstance(vocabulary, Mapping) or not isinstance(idf_values, list):
            raise ValueError("L'état TF-IDF doit contenir vocabulary et idf.")

        vocabulary_copy: dict[str, int] = {}
        for token, index in vocabulary.items():
            if (
                not isinstance(token, str)
                or not token
                or isinstance(index, bool)
                or not isinstance(index, int)
                or index < 0
            ):
                raise ValueError("Le vocabulaire TF-IDF est invalide.")
            vocabulary_copy[token] = index
        if sorted(vocabulary_copy.values()) != list(range(len(vocabulary_copy))):
            raise ValueError("Les index du vocabulaire TF-IDF doivent être contigus.")
        if any(isinstance(value, bool) for value in idf_values):
            raise ValueError("Les valeurs IDF doivent être numériques.")
        try:
            idf = np.asarray(idf_values, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise ValueError("Les valeurs IDF doivent être numériques.") from exc
        if (
            idf.shape != (len(vocabulary_copy),)
            or not np.all(np.isfinite(idf))
            or np.any(idf <= 0.0)
        ):
            raise ValueError("Les valeurs IDF ne correspondent pas au vocabulaire.")

        encoder = cls()
        encoder.vocabulary_ = vocabulary_copy
        encoder.idf_ = idf.copy()
        encoder.is_fitted_ = True
        return encoder


class HybridFeatureBuilder:
    """Construit les profils positifs et les caractéristiques explicables."""

    FEATURE_NAMES = (
        "similarite_textuelle",
        "correspondance_theme",
        "correspondance_ville",
        "correspondance_periode",
        "affinite_type_objet",
        "signal_collaboratif",
    )

    def __init__(
        self,
        half_life_days: float = 180.0,
        min_collaborative_interactions: int = 5,
        as_of: datetime | date | None = None,
    ) -> None:
        if not math.isfinite(half_life_days) or half_life_days <= 0:
            raise ValueError("half_life_days doit être un nombre positif.")
        if min_collaborative_interactions < 1:
            raise ValueError(
                "min_collaborative_interactions doit être supérieur ou égal à 1."
            )

        self.half_life_days = float(half_life_days)
        self.min_collaborative_interactions = min_collaborative_interactions
        self.as_of = _date_utc(as_of, "as_of") if as_of is not None else None
        self.text_encoder = TfidfTextEncoder()
        self.items_: dict[str, dict[str, Any]] = {}
        self.item_vectors_: dict[str, np.ndarray] = {}
        self.interactions_: list[dict[str, Any]] = []
        self.interactions_by_user_: dict[str, list[dict[str, Any]]] = {}
        self.interactions_by_pair_: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.declared_interests_by_user_: dict[str, set[str]] = {}
        self.reference_datetime_: datetime | None = None
        self.is_fitted_ = False

    @staticmethod
    def _normaliser_objet(
        objet: Any,
        numero: int,
    ) -> tuple[str, dict[str, Any]]:
        """Valide et normalise un objet selon la liste blanche du modèle."""
        if not isinstance(objet, Mapping):
            raise ValueError(f"L'objet {numero} doit être un dictionnaire.")
        objet_id = _identifiant(objet.get("id"), f"items[{numero}].id")
        type_objet = _texte(
            objet.get("type_objet"),
            f"items[{numero}].type_objet",
        )
        if type_objet not in {"campagne", "evenement"}:
            raise ValueError(
                f"Le type de l'objet {objet_id!r} doit être campagne ou evenement."
            )

        return objet_id, {
            "id": objet_id,
            "type_objet": type_objet,
            "titre": _texte(objet.get("titre"), f"{objet_id}.titre"),
            "description": _texte(
                objet.get("description"),
                f"{objet_id}.description",
            ),
            "theme": _texte(objet.get("theme"), f"{objet_id}.theme"),
            "ville": _texte(objet.get("ville"), f"{objet_id}.ville"),
            "periode": _texte(objet.get("periode"), f"{objet_id}.periode"),
        }

    def fit(
        self,
        items: Sequence[Mapping[str, Any]],
        positive_interactions: Sequence[Mapping[str, Any]],
    ) -> "HybridFeatureBuilder":
        return self._fit(items, positive_interactions, text_encoder=None)

    def fit_with_encoder(
        self,
        items: Sequence[Mapping[str, Any]],
        positive_interactions: Sequence[Mapping[str, Any]],
        text_encoder: TfidfTextEncoder,
    ) -> "HybridFeatureBuilder":
        """Construit l'état d'inférence avec un TF-IDF restauré, sans le réajuster."""
        if not isinstance(text_encoder, TfidfTextEncoder) or not text_encoder.is_fitted_:
            raise ValueError("Un encodeur TF-IDF déjà entraîné est requis.")
        return self._fit(items, positive_interactions, text_encoder=text_encoder)

    def _fit(
        self,
        items: Sequence[Mapping[str, Any]],
        positive_interactions: Sequence[Mapping[str, Any]],
        text_encoder: TfidfTextEncoder | None,
    ) -> "HybridFeatureBuilder":
        """Prépare le catalogue et les profils sans lire la vérité terrain."""
        _verifier_absence_verite_terrain(items, "items")
        _verifier_absence_verite_terrain(
            positive_interactions,
            "positive_interactions",
        )
        if isinstance(items, (str, bytes)) or not items:
            raise ValueError("Il faut fournir au moins un objet à recommander.")
        if isinstance(positive_interactions, (str, bytes)):
            raise ValueError("Les interactions doivent être une séquence.")

        objets_normalises: dict[str, dict[str, Any]] = {}
        for numero, objet in enumerate(items):
            objet_id, objet_normalise = self._normaliser_objet(objet, numero)
            if objet_id in objets_normalises:
                raise ValueError(f"L'identifiant d'objet {objet_id!r} est dupliqué.")
            objets_normalises[objet_id] = objet_normalise

        textes = [
            f"{objet['titre']} {objet['description']}".strip()
            for objet in objets_normalises.values()
        ]
        if text_encoder is None:
            nouvel_encodeur = TfidfTextEncoder()
            vecteurs = nouvel_encodeur.fit_transform(textes)
        else:
            nouvel_encodeur = text_encoder
            vecteurs = nouvel_encodeur.transform(textes)
        nouveaux_vecteurs = {
            objet_id: vecteurs[index]
            for index, objet_id in enumerate(objets_normalises)
        }

        lignes_interactions = []
        for numero, interaction in enumerate(positive_interactions):
            if not isinstance(interaction, Mapping):
                raise ValueError(
                    f"L'interaction {numero} doit être un dictionnaire."
                )
            utilisateur_id = _identifiant(
                interaction.get("utilisateur_id"),
                f"positive_interactions[{numero}].utilisateur_id",
            )
            objet_id = _identifiant(
                interaction.get("objet_id"),
                f"positive_interactions[{numero}].objet_id",
            )
            if objet_id not in objets_normalises:
                raise ValueError(
                    f"L'objet {objet_id!r} de l'interaction est introuvable."
                )
            label = interaction.get("label", 1)
            if isinstance(label, bool) or label != 1:
                raise ValueError(
                    "positive_interactions ne doit contenir que des labels positifs (1)."
                )

            date_interaction = _date_utc(
                interaction.get("date_interaction"),
                f"positive_interactions[{numero}].date_interaction",
            )
            force_signal = interaction.get("force_signal")
            if force_signal is not None and not isinstance(force_signal, str):
                raise ValueError("force_signal doit être une chaîne.")
            poids_signal = _POIDS_SIGNAL.get(force_signal, 1.0)

            lignes_interactions.append(
                {
                    "utilisateur_id": utilisateur_id,
                    "objet_id": objet_id,
                    "date_interaction": date_interaction,
                    "poids_signal": poids_signal,
                }
            )

        dates = [ligne["date_interaction"] for ligne in lignes_interactions]
        reference = self.as_of or (
            max(dates)
            if dates
            else datetime.min.replace(tzinfo=timezone.utc)
        )
        if any(date_interaction > reference for date_interaction in dates):
            raise ValueError(
                "Une interaction est postérieure à la date de référence as_of."
            )

        par_utilisateur: dict[str, list[dict[str, Any]]] = defaultdict(list)
        par_utilisateur_objet: dict[
            tuple[str, str], list[dict[str, Any]]
        ] = defaultdict(list)
        for ligne in lignes_interactions:
            par_utilisateur[ligne["utilisateur_id"]].append(ligne)
            par_utilisateur_objet[
                (ligne["utilisateur_id"], ligne["objet_id"])
            ].append(ligne)

        for lignes in par_utilisateur.values():
            lignes.sort(key=lambda ligne: ligne["date_interaction"])
        for lignes in par_utilisateur_objet.values():
            lignes.sort(key=lambda ligne: ligne["date_interaction"])

        nouveaux_interactions_par_utilisateur = dict(par_utilisateur)
        nouvelles_interactions_par_pair = dict(par_utilisateur_objet)

        # L'état publié n'est remplacé qu'une fois toutes les données validées.
        self.text_encoder = nouvel_encodeur
        self.items_ = objets_normalises
        self.item_vectors_ = nouveaux_vecteurs
        self.interactions_ = lignes_interactions
        self.interactions_by_user_ = nouveaux_interactions_par_utilisateur
        self.interactions_by_pair_ = nouvelles_interactions_par_pair
        self.reference_datetime_ = reference
        self.is_fitted_ = True
        return self

    def add_items(
        self,
        items: Sequence[Mapping[str, Any]],
    ) -> "HybridFeatureBuilder":
        """Ajoute des objets avec le TF-IDF appris, sans le réajuster."""
        self._exiger_entraine()
        _verifier_absence_verite_terrain(items, "items")
        if isinstance(items, (str, bytes)) or not items:
            raise ValueError("Il faut fournir au moins un nouvel objet.")

        nouveaux_objets: dict[str, dict[str, Any]] = {}
        for numero, objet in enumerate(items):
            objet_id, objet_normalise = self._normaliser_objet(objet, numero)
            if objet_id in self.items_ or objet_id in nouveaux_objets:
                raise ValueError(f"L'identifiant d'objet {objet_id!r} existe déjà.")
            nouveaux_objets[objet_id] = objet_normalise

        textes = [
            f"{objet['titre']} {objet['description']}".strip()
            for objet in nouveaux_objets.values()
        ]
        vecteurs = self.text_encoder.transform(textes)
        if vecteurs.shape != (
            len(nouveaux_objets),
            len(self.text_encoder.vocabulary_),
        ):
            raise ValueError("La dimension des nouveaux vecteurs TF-IDF est invalide.")
        if not np.all(np.isfinite(vecteurs)):
            raise ValueError("Les nouveaux vecteurs TF-IDF contiennent une valeur non finie.")

        nouveaux_vecteurs = {
            objet_id: vecteurs[index].copy()
            for index, objet_id in enumerate(nouveaux_objets)
        }
        catalogue_complet = self.items_.copy()
        catalogue_complet.update(nouveaux_objets)
        vecteurs_complets = self.item_vectors_.copy()
        vecteurs_complets.update(nouveaux_vecteurs)

        self.items_, self.item_vectors_ = catalogue_complet, vecteurs_complets
        return self

    def set_user_interests(
        self, utilisateur_id: Any, interests: Sequence[str]
    ) -> "HybridFeatureBuilder":
        """Ajoute au profil courant les thèmes déclarés explicitement par le citoyen."""
        self._exiger_entraine()
        user_key = _identifiant(utilisateur_id, "utilisateur_id")
        if isinstance(interests, (str, bytes)):
            raise ValueError("Les centres d'intérêt doivent être une séquence.")
        normalized = {_texte(value, "interest").casefold() for value in interests}
        self.declared_interests_by_user_[user_key] = normalized
        return self

    def _exiger_entraine(self) -> None:
        if not self.is_fitted_:
            raise ValueError("HybridFeatureBuilder doit d'abord être entraîné avec fit().")

    def _poids_recence(
        self,
        interaction: Mapping[str, Any],
        reference: datetime,
    ) -> float:
        age_jours = max(
            0.0,
            (reference - interaction["date_interaction"]).total_seconds()
            / 86400.0,
        )
        recence = 2.0 ** (-age_jours / self.half_life_days)
        return float(interaction["poids_signal"] * recence)

    def _profil(
        self,
        utilisateur_id: str,
        avant: datetime | None = None,
    ) -> dict[str, Any]:
        self._exiger_entraine()
        reference = avant or self.reference_datetime_
        assert reference is not None
        lignes = [
            interaction
            for interaction in self.interactions_by_user_.get(utilisateur_id, [])
            if avant is None or interaction["date_interaction"] < avant
        ]

        profil_texte = np.zeros(len(self.text_encoder.vocabulary_), dtype=np.float64)
        preferences: dict[str, Counter[str]] = {
            "theme": Counter(),
            "ville": Counter(),
            "periode": Counter(),
            "type_objet": Counter(),
        }
        historique = []

        for interaction in lignes:
            poids = self._poids_recence(interaction, reference)
            objet = self.items_[interaction["objet_id"]]
            profil_texte += poids * self.item_vectors_[interaction["objet_id"]]
            for cle_profil, cle_objet in (
                ("theme", "theme"),
                ("ville", "ville"),
                ("periode", "periode"),
                ("type_objet", "type_objet"),
            ):
                valeur = objet[cle_objet]
                if valeur:
                    preferences[cle_profil][valeur] += poids
            historique.append((interaction["objet_id"], poids))

        declared_interests = self.declared_interests_by_user_.get(utilisateur_id, set())
        for interest in declared_interests:
            preferences["theme"][interest] += 1.0
        if declared_interests:
            declared_text = self.text_encoder.transform(sorted(declared_interests))
            if declared_text.shape[0]:
                profil_texte += np.sum(declared_text, axis=0)

        total_poids = sum(poids for _, poids in historique)
        if total_poids > 0:
            for compteurs in preferences.values():
                total = sum(compteurs.values())
                if total > 0:
                    for valeur in tuple(compteurs):
                        compteurs[valeur] /= total

        return {
            "vecteur_texte": _normaliser(profil_texte),
            "preferences": preferences,
            "historique": historique,
            "a_un_historique": bool(historique or declared_interests),
        }

    def _signal_collaboratif(
        self,
        utilisateur_id: str,
        objet_id: str,
        historique: Sequence[tuple[str, float]],
        avant: datetime | None,
    ) -> float:
        """Estime une proximité d'objets sans traiter le silence comme un négatif."""
        interactions = [
            ligne
            for ligne in self.interactions_
            if ligne["utilisateur_id"] != utilisateur_id
            and (avant is None or ligne["date_interaction"] < avant)
        ]
        utilisateurs = {ligne["utilisateur_id"] for ligne in interactions}
        if (
            len(interactions) < self.min_collaborative_interactions
            or len(utilisateurs) < 2
            or not historique
        ):
            return _SCORE_NEUTRE

        utilisateurs_par_objet: dict[str, set[str]] = defaultdict(set)
        for ligne in interactions:
            utilisateurs_par_objet[ligne["objet_id"]].add(
                ligne["utilisateur_id"]
            )

        utilisateurs_candidat = utilisateurs_par_objet.get(objet_id, set())
        if not utilisateurs_candidat:
            return _SCORE_NEUTRE

        somme_scores = 0.0
        somme_poids = 0.0
        for historique_id, poids in historique:
            utilisateurs_historique = utilisateurs_par_objet.get(
                historique_id,
                set(),
            )
            denominateur = math.sqrt(
                len(utilisateurs_candidat) * len(utilisateurs_historique)
            )
            if denominateur == 0.0:
                continue
            similarite = len(
                utilisateurs_candidat & utilisateurs_historique
            ) / denominateur
            if similarite > 0:
                somme_scores += poids * similarite
                somme_poids += poids

        if somme_poids == 0.0:
            return _SCORE_NEUTRE
        return float(somme_scores / somme_poids)

    def feature_vector(
        self,
        utilisateur_id: Any,
        objet_id: Any,
        as_of: datetime | date | None = None,
    ) -> np.ndarray:
        """Calcule les six caractéristiques numériques d'un utilisateur-objet."""
        self._exiger_entraine()
        user_key = _identifiant(utilisateur_id, "utilisateur_id")
        item_key = _identifiant(objet_id, "objet_id")
        if item_key not in self.items_:
            raise ValueError(f"L'objet {item_key!r} est introuvable.")

        cutoff = _date_utc(as_of, "as_of") if as_of is not None else None
        profil = self._profil(user_key, avant=cutoff)
        objet = self.items_[item_key]

        if profil["a_un_historique"]:
            vecteur_objet = self.item_vectors_[item_key]
            vecteur_profil = profil["vecteur_texte"]
            if np.linalg.norm(vecteur_objet) and np.linalg.norm(vecteur_profil):
                similarite_textuelle = float(
                    np.clip(np.dot(vecteur_objet, vecteur_profil), 0.0, 1.0)
                )
            else:
                similarite_textuelle = _SCORE_NEUTRE
            preferences = profil["preferences"]
            correspondances = [
                max(
                    preferences["theme"].get(objet["theme"], 0.0),
                    1.0 if objet["theme"].casefold() in self.declared_interests_by_user_.get(user_key, set()) else 0.0,
                )
                if objet["theme"]
                else _SCORE_NEUTRE,
                preferences["ville"].get(objet["ville"], 0.0)
                if objet["ville"]
                else _SCORE_NEUTRE,
                preferences["periode"].get(objet["periode"], 0.0)
                if objet["periode"]
                else _SCORE_NEUTRE,
                preferences["type_objet"].get(objet["type_objet"], 0.0),
            ]
        else:
            similarite_textuelle = _SCORE_NEUTRE
            correspondances = [_SCORE_NEUTRE] * 4

        signal_collaboratif = self._signal_collaboratif(
            user_key,
            item_key,
            profil["historique"],
            cutoff,
        )
        resultat = np.asarray(
            [
                similarite_textuelle,
                *correspondances,
                signal_collaboratif,
            ],
            dtype=np.float64,
        )
        if resultat.shape != (len(self.FEATURE_NAMES),):
            raise ValueError("La dimension des caractéristiques est invalide.")
        if not np.all(np.isfinite(resultat)):
            raise ValueError("Les caractéristiques contiennent une valeur non finie.")
        return resultat

    def pairwise_differences(
        self,
        pairs: Sequence[Mapping[str, Any]],
    ) -> np.ndarray:
        """Crée les vecteurs positif moins négatif, sans inclure la cible au profil."""
        self._exiger_entraine()
        _verifier_absence_verite_terrain(pairs, "pairs")
        if isinstance(pairs, (str, bytes)) or not pairs:
            raise ValueError("Il faut fournir au moins une paire d'entraînement.")

        differences = []
        for numero, pair in enumerate(pairs):
            if not isinstance(pair, Mapping):
                raise ValueError(f"La paire {numero} doit être un dictionnaire.")
            user_id = _identifiant(
                pair.get("utilisateur_id"),
                f"pairs[{numero}].utilisateur_id",
            )
            positive_id = _identifiant(
                pair.get("objet_positif_id"),
                f"pairs[{numero}].objet_positif_id",
            )
            negative_id = _identifiant(
                pair.get("objet_negatif_id"),
                f"pairs[{numero}].objet_negatif_id",
            )
            date_cible = _date_utc(
                pair.get("date_cible"),
                f"pairs[{numero}].date_cible",
            )
            autre_user = pair.get("utilisateur_negatif_id", user_id)
            if _identifiant(autre_user, "utilisateur_negatif_id") != user_id:
                raise ValueError("Les deux objets d'une paire doivent avoir le même utilisateur.")
            if positive_id == negative_id:
                raise ValueError("Le positif et le négatif doivent être distincts.")
            if positive_id not in self.items_ or negative_id not in self.items_:
                raise ValueError("Une paire référence un objet absent du catalogue.")

            interactions_positives = self.interactions_by_pair_.get(
                (user_id, positive_id),
                [],
            )
            if not interactions_positives:
                raise ValueError(
                    f"Le positif {positive_id!r} n'a pas d'interaction positive connue."
                )

            # Le profil ne voit que les interactions antérieures à la cible.
            vecteur_positif = self.feature_vector(
                user_id,
                positive_id,
                as_of=date_cible,
            )
            vecteur_negatif = self.feature_vector(
                user_id,
                negative_id,
                as_of=date_cible,
            )
            differences.append(vecteur_positif - vecteur_negatif)

        matrice = np.asarray(differences, dtype=np.float64)
        if matrice.ndim != 2 or matrice.shape[1] != len(self.FEATURE_NAMES):
            raise ValueError("La matrice des différences a une dimension invalide.")
        if not np.all(np.isfinite(matrice)):
            raise ValueError("La matrice des différences contient une valeur non finie.")
        return matrice


class PairwiseRanker:
    """Apprend des poids linéaires avec une perte logistique pairwise NumPy."""

    def __init__(
        self,
        learning_rate: float = 0.05,
        epochs: int = 200,
        l2: float = 0.01,
    ) -> None:
        if not math.isfinite(learning_rate) or learning_rate <= 0:
            raise ValueError("learning_rate doit être un nombre positif.")
        if epochs < 1:
            raise ValueError("epochs doit être supérieur ou égal à 1.")
        if not math.isfinite(l2) or l2 < 0:
            raise ValueError("l2 doit être un nombre positif ou nul.")

        self.learning_rate = float(learning_rate)
        self.epochs = epochs
        self.l2 = float(l2)
        self.weights_: np.ndarray | None = None
        self.n_features_in_: int | None = None
        self.loss_history_: list[float] = []

    def _loss(self, differences: np.ndarray) -> float:
        assert self.weights_ is not None
        margins = differences @ self.weights_
        logistic_loss = float(np.mean(np.logaddexp(0.0, -margins)))
        regularisation = 0.5 * self.l2 * float(np.dot(self.weights_, self.weights_))
        return logistic_loss + regularisation

    def fit(self, pair_differences: Any) -> "PairwiseRanker":
        """Apprend les poids à partir des différences positif moins négatif."""
        differences = np.asarray(pair_differences, dtype=np.float64)
        if differences.ndim != 2:
            raise ValueError("pair_differences doit être une matrice à deux dimensions.")
        if differences.shape[0] == 0 or differences.shape[1] == 0:
            raise ValueError("La matrice d'entraînement ne peut pas être vide.")
        if not np.all(np.isfinite(differences)):
            raise ValueError("La matrice d'entraînement contient une valeur non finie.")

        self.n_features_in_ = differences.shape[1]
        self.weights_ = np.zeros(self.n_features_in_, dtype=np.float64)
        self.loss_history_ = [self._loss(differences)]

        for _ in range(self.epochs):
            margins = differences @ self.weights_
            # sigmoid(-marge) donne la probabilité d'un ordre incorrect.
            erreurs = _sigmoide(-margins)
            gradient = (
                -(differences.T @ erreurs) / differences.shape[0]
                + self.l2 * self.weights_
            )
            self.weights_ -= self.learning_rate * gradient
            if not np.all(np.isfinite(self.weights_)):
                raise ValueError("L'entraînement a produit des poids non finis.")
            self.loss_history_.append(self._loss(differences))

        return self

    def predict_scores(self, features: Any) -> np.ndarray:
        """Calcule les scores linéaires de une ou plusieurs lignes de features."""
        if self.weights_ is None or self.n_features_in_ is None:
            raise ValueError("Le modèle pairwise doit d'abord être entraîné avec fit().")
        matrice = np.asarray(features, dtype=np.float64)
        if matrice.ndim == 1:
            matrice = matrice.reshape(1, -1)
        if matrice.ndim != 2 or matrice.shape[1] != self.n_features_in_:
            raise ValueError("La dimension des caractéristiques ne correspond pas au modèle.")
        if not np.all(np.isfinite(matrice)):
            raise ValueError("Les caractéristiques contiennent une valeur non finie.")
        return matrice @ self.weights_

    def score(self, features: Any) -> float:
        """Retourne le score linéaire d'un seul objet."""
        scores = self.predict_scores(features)
        if scores.shape[0] != 1:
            raise ValueError("score() attend les caractéristiques d'un seul objet.")
        return float(scores[0])

    def to_state(self) -> dict[str, Any]:
        """Retourne les paramètres appris nécessaires aux prédictions."""
        if self.weights_ is None or self.n_features_in_ is None:
            raise ValueError("Le modèle pairwise doit d'abord être entraîné avec fit().")
        return {
            "learning_rate": self.learning_rate,
            "epochs": self.epochs,
            "l2": self.l2,
            "n_features_in": self.n_features_in_,
            "weights": self.weights_.tolist(),
        }

    @classmethod
    def from_state(cls, state: Mapping[str, Any]) -> "PairwiseRanker":
        """Restaure des poids appris sans appeler fit()."""
        if not isinstance(state, Mapping):
            raise ValueError("L'état du ranker doit être un dictionnaire.")
        try:
            epochs = state["epochs"]
            if isinstance(epochs, bool) or not isinstance(epochs, int):
                raise ValueError("epochs doit être un entier.")
            ranker = cls(
                learning_rate=state["learning_rate"],
                epochs=epochs,
                l2=state["l2"],
            )
            weights = np.asarray(state["weights"], dtype=np.float64)
            nombre_caracteristiques = state["n_features_in"]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("L'état du ranker est incomplet ou invalide.") from exc
        if (
            isinstance(nombre_caracteristiques, bool)
            or not isinstance(nombre_caracteristiques, int)
            or nombre_caracteristiques < 1
            or weights.shape != (nombre_caracteristiques,)
            or not np.all(np.isfinite(weights))
        ):
            raise ValueError("Les poids du ranker sont invalides.")
        ranker.n_features_in_ = nombre_caracteristiques
        ranker.weights_ = weights.copy()
        return ranker


class HybridRecommender:
    """Relie les profils, les caractéristiques et le classement entraîné."""

    def __init__(
        self,
        learning_rate: float = 0.05,
        epochs: int = 200,
        l2: float = 0.01,
        half_life_days: float = 180.0,
        min_collaborative_interactions: int = 5,
    ) -> None:
        self.feature_builder = HybridFeatureBuilder(
            half_life_days=half_life_days,
            min_collaborative_interactions=min_collaborative_interactions,
        )
        self.model = PairwiseRanker(
            learning_rate=learning_rate,
            epochs=epochs,
            l2=l2,
        )
        self.is_fitted_ = False
        self.artifact_source_: str | None = None
        self.artifact_provenance_: dict[str, Any] = {
            "origin": "experimental",
            "stage": "experimental",
        }
        self.artifact_signature_valid_ = False

    def fit(
        self,
        items: Sequence[Mapping[str, Any]],
        positive_interactions: Sequence[Mapping[str, Any]],
        pairs: Sequence[Mapping[str, Any]],
    ) -> "HybridRecommender":
        """Construit les profils, prépare les paires et entraîne le modèle."""
        _verifier_absence_verite_terrain(items, "items")
        _verifier_absence_verite_terrain(positive_interactions, "interactions")
        _verifier_absence_verite_terrain(pairs, "pairs")
        self.feature_builder.fit(items, positive_interactions)
        differences = self.feature_builder.pairwise_differences(pairs)
        self.model.fit(differences)
        self.is_fitted_ = True
        return self

    @classmethod
    def from_artifact(
        cls,
        artifact: Mapping[str, Any],
        items: Sequence[Mapping[str, Any]],
        positive_interactions: Sequence[Mapping[str, Any]],
        as_of: datetime | date | None = None,
    ) -> "HybridRecommender":
        """Restaure le ranker et le TF-IDF, puis prépare le catalogue courant."""
        if not isinstance(artifact, Mapping):
            raise ValueError("L'artefact du recommandeur doit être un dictionnaire.")
        version = artifact.get("artifact_version")
        if (
            isinstance(version, bool)
            or not isinstance(version, int)
            or version not in {1, 2}
        ):
            raise ValueError("La version de l'artefact du recommandeur est invalide.")
        feature_names = artifact.get("feature_names")
        if (
            not isinstance(feature_names, (list, tuple))
            or tuple(feature_names) != HybridFeatureBuilder.FEATURE_NAMES
        ):
            raise ValueError("Les caractéristiques de l'artefact ne correspondent pas.")

        builder_state = artifact.get("feature_builder")
        ranker_state = artifact.get("ranker")
        if not isinstance(builder_state, Mapping) or not isinstance(
            ranker_state,
            Mapping,
        ):
            raise ValueError("L'artefact ne contient pas l'état du modèle.")
        try:
            builder = HybridFeatureBuilder(
                half_life_days=builder_state["half_life_days"],
                min_collaborative_interactions=builder_state[
                    "min_collaborative_interactions"
                ],
                as_of=as_of,
            )
            encoder = TfidfTextEncoder.from_state(builder_state["text_encoder"])
            ranker = PairwiseRanker.from_state(ranker_state)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("L'état de l'artefact est incomplet ou invalide.") from exc
        if ranker.n_features_in_ != len(HybridFeatureBuilder.FEATURE_NAMES):
            raise ValueError("Le nombre de poids de l'artefact est invalide.")

        if version == 1:
            legacy_source = artifact.get("source")
            provenance = {
                "origin": (
                    "synthetic"
                    if legacy_source == "synthetic"
                    else "experimental"
                ),
                "stage": "experimental",
                "dataset_fingerprint": None,
                "training_cutoff": None,
                "training_run_id": None,
                "legacy_source": (
                    legacy_source if isinstance(legacy_source, str) else None
                ),
            }
        else:
            provenance_data = artifact.get("provenance")
            if not isinstance(provenance_data, Mapping):
                raise ValueError("La provenance structurée de l'artefact est invalide.")
            origin = provenance_data.get("origin")
            stage = provenance_data.get("stage")
            if (
                not isinstance(origin, str)
                or origin not in {"synthetic", "experimental", "django"}
                or not isinstance(stage, str)
                or stage not in {"experimental", "validated"}
                or (origin != "django" and stage != "experimental")
            ):
                raise ValueError("La provenance structurée de l'artefact est invalide.")
            provenance = dict(provenance_data)
            for key in (
                "dataset_fingerprint",
                "training_cutoff",
                "training_run_id",
            ):
                value = provenance.get(key)
                if value is not None and not isinstance(value, str):
                    raise ValueError("Les métadonnées de provenance sont invalides.")
            if origin == "django":
                raise ValueError(
                    "Les artefacts Django sont refusés tant qu'un pipeline "
                    "d'entraînement Django autorisé n'existe pas."
                )

        builder.fit_with_encoder(items, positive_interactions, encoder)
        recommender = cls(
            learning_rate=ranker.learning_rate,
            epochs=ranker.epochs,
            l2=ranker.l2,
            half_life_days=builder.half_life_days,
            min_collaborative_interactions=(
                builder.min_collaborative_interactions
            ),
        )
        recommender.feature_builder = builder
        recommender.model = ranker
        recommender.is_fitted_ = True
        recommender.artifact_provenance_ = provenance
        recommender.artifact_source_ = provenance["origin"]
        return recommender

    def score_user_item(
        self,
        utilisateur_id: Any,
        objet_id: Any,
        as_of: datetime | date | None = None,
    ) -> float:
        """Calcule le score appris d'un utilisateur pour un objet."""
        if not self.is_fitted_:
            raise ValueError("HybridRecommender doit d'abord être entraîné avec fit().")
        features = self.feature_builder.feature_vector(
            utilisateur_id,
            objet_id,
            as_of=as_of,
        )
        return self.model.score(features)

    def rank_items(
        self,
        utilisateur_id: Any,
        candidate_ids: Sequence[Any],
        top_n: int | None = None,
        as_of: datetime | date | None = None,
        exclude_seen: bool = True,
    ) -> list[dict[str, Any]]:
        """Classe des identifiants candidats par score décroissant."""
        if not self.is_fitted_:
            raise ValueError("HybridRecommender doit d'abord être entraîné avec fit().")
        if isinstance(candidate_ids, (str, bytes)):
            raise ValueError("candidate_ids doit être une séquence d'identifiants.")
        if top_n is not None and top_n < 1:
            raise ValueError("top_n doit être supérieur ou égal à 1.")

        user_key = _identifiant(utilisateur_id, "utilisateur_id")
        seen = {
            ligne["objet_id"]
            for ligne in self.feature_builder.interactions_by_user_.get(user_key, [])
        }
        resultats = []
        for candidate_id in candidate_ids:
            item_key = _identifiant(candidate_id, "candidate_id")
            if exclude_seen and item_key in seen:
                continue
            score = self.score_user_item(
                user_key,
                item_key,
                as_of=as_of,
            )
            resultats.append({"objet_id": item_key, "score": score})

        resultats.sort(key=lambda resultat: (-resultat["score"], resultat["objet_id"]))
        return resultats[:top_n] if top_n is not None else resultats
