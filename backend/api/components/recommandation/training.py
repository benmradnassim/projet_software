"""Entraînement et évaluation du recommandeur sur des données synthétiques."""

import json
import math
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from .algorithm import HybridFeatureBuilder, PairwiseRanker
from .dataset import SOURCE_SYNTHETIQUE, generate_synthetic_dataset
from .model_persistence import (
    ModelProvenance,
    create_model_artifact,
    save_model_artifact,
)


def _lire_date_utc(value: Any, contexte: str) -> datetime:
    """Convertit une date ISO ou un datetime en UTC."""
    if isinstance(value, datetime):
        resultat = value
    elif isinstance(value, str) and value.strip():
        texte_date = value.strip()
        if texte_date.endswith("Z"):
            texte_date = texte_date[:-1] + "+00:00"
        try:
            resultat = datetime.fromisoformat(texte_date)
        except ValueError as exc:
            raise ValueError(f"{contexte} n'est pas une date ISO valide.") from exc
    else:
        raise ValueError(f"{contexte} doit être une date ISO.")

    if resultat.tzinfo is None:
        resultat = resultat.replace(tzinfo=timezone.utc)
    return resultat.astimezone(timezone.utc)


def _separer_paires_globalement(
    pairs: Sequence[Mapping[str, Any]],
    validation_fraction: float,
    cutoff: datetime | str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], datetime]:
    """Sépare globalement les paires sans scinder un même horodatage."""
    paires_datees: list[tuple[datetime, dict[str, Any]]] = []
    for numero, pair in enumerate(pairs):
        if not isinstance(pair, Mapping):
            raise ValueError(f"La paire {numero} doit être un dictionnaire.")

        valeurs_identifiants = (
            pair.get("utilisateur_id"),
            pair.get("objet_positif_id"),
            pair.get("objet_negatif_id"),
        )
        if any(
            valeur is None or isinstance(valeur, bool) or not str(valeur).strip()
            for valeur in valeurs_identifiants
        ):
            raise ValueError(
                f"La paire {numero} doit contenir des identifiants non vides."
            )
        date_cible = _lire_date_utc(
            pair.get("date_cible"),
            f"paires_apprentissage[{numero}].date_cible",
        )
        paire_normalisee = dict(pair)
        paire_normalisee["utilisateur_id"] = str(valeurs_identifiants[0]).strip()
        paire_normalisee["objet_positif_id"] = str(valeurs_identifiants[1]).strip()
        paire_normalisee["objet_negatif_id"] = str(valeurs_identifiants[2]).strip()
        paire_normalisee["date_cible"] = date_cible.isoformat()
        paires_datees.append((date_cible, paire_normalisee))

    if not paires_datees:
        raise ValueError("Il faut fournir au moins une paire datée.")

    if cutoff is None:
        dates_distinctes = sorted({date_cible for date_cible, _ in paires_datees})
        if len(dates_distinctes) < 2:
            raise ValueError(
                "Un cutoff global exige au moins deux dates cibles distinctes."
            )
        nombre_dates_entrainement = math.floor(
            (1.0 - validation_fraction) * len(dates_distinctes)
        )
        nombre_dates_entrainement = max(
            1,
            min(len(dates_distinctes) - 1, nombre_dates_entrainement),
        )
        date_cutoff = dates_distinctes[nombre_dates_entrainement - 1]
    else:
        date_cutoff = _lire_date_utc(cutoff, "cutoff")

    paires_entrainement = [
        paire for date_cible, paire in paires_datees if date_cible <= date_cutoff
    ]
    paires_validation = [
        paire for date_cible, paire in paires_datees if date_cible > date_cutoff
    ]
    if not paires_entrainement:
        raise ValueError("Le cutoff global ne produit aucune paire d'entraînement.")

    return paires_entrainement, paires_validation, date_cutoff


_CATEGORIES_VALIDATION = (
    "known_known",
    "known_new",
    "new_known",
    "new_new",
)


def _categorie_paire_validation(
    pair: Mapping[str, Any],
    objets_connus: set[str],
) -> str:
    """Classe une paire selon la présence de ses objets au cutoff."""
    positif_connu = str(pair["objet_positif_id"]) in objets_connus
    negatif_connu = str(pair["objet_negatif_id"]) in objets_connus
    return (
        ("known" if positif_connu else "new")
        + "_"
        + ("known" if negatif_connu else "new")
    )


def _resumer_marges_pairwise(
    marges: Sequence[float],
    minimum_paires: int,
) -> dict[str, Any]:
    """Calcule l'exactitude et signale les échantillons trop petits."""
    valeurs = np.asarray(marges, dtype=np.float64)
    nombre = int(valeurs.size)
    correctes = int(np.count_nonzero(valeurs > 0.0))
    egalites = int(np.count_nonzero(valeurs == 0.0))
    return {
        "pair_count": nombre,
        "correct_predictions": correctes,
        "tie_count": egalites,
        "pairwise_accuracy": (
            float((correctes + 0.5 * egalites) / nombre)
            if nombre
            else None
        ),
        "insufficient_sample": nombre < minimum_paires,
        "evaluable": nombre > 0,
    }


def _verifier_disponibilite_paire(
    pair: Mapping[str, Any],
    objets_par_id: Mapping[str, Mapping[str, Any]],
) -> datetime:
    """Vérifie que les deux objets de la paire sont disponibles à sa date."""
    date_cible = _lire_date_utc(pair["date_cible"], "date_cible")
    for cle_id in ("objet_positif_id", "objet_negatif_id"):
        objet_id = str(pair[cle_id])
        objet = objets_par_id.get(objet_id)
        if objet is None:
            raise ValueError(
                f"La paire référence l'objet inconnu {objet_id!r}."
            )

        publication = _lire_date_utc(
            objet.get("date_publication"),
            f"{objet_id}.date_publication",
        )
        if publication > date_cible:
            raise ValueError(
                f"L'objet {objet_id!r} n'était pas publié à date_cible."
            )

        type_objet = objet.get("type_objet")
        statut_attendu = {
            "campagne": "en_cours",
            "evenement": "planifie",
        }.get(type_objet)
        if statut_attendu is None or objet.get("statut") != statut_attendu:
            raise ValueError(
                f"L'objet {objet_id!r} n'a pas un statut admissible."
            )

        try:
            if type_objet == "campagne":
                date_fin = date.fromisoformat(str(objet["date_fin"]))
                fin_validite = datetime.combine(
                    date_fin,
                    time.max,
                    tzinfo=timezone.utc,
                )
            else:
                fin_validite = _lire_date_utc(
                    objet.get("date_evenement"),
                    f"{objet_id}.date_evenement",
                )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"La fin de validité de l'objet {objet_id!r} est invalide."
            ) from exc

        if date_cible > fin_validite:
            raise ValueError(
                f"L'objet {objet_id!r} avait expiré à date_cible."
            )
    return date_cible


def _calculer_exactitude_pairwise(
    ranker: PairwiseRanker,
    differences: np.ndarray,
) -> float | None:
    """Mesure la proportion de paires où le positif obtient un meilleur score."""
    if differences.shape[0] == 0:
        return None
    marges = ranker.predict_scores(differences)
    exactitudes = (marges > 0.0).astype(np.float64)
    exactitudes[marges == 0.0] = 0.5
    return float(np.mean(exactitudes))


def train_synthetic_model(
    seed: int = 42,
    validation_fraction: float = 0.25,
    dataset_options: Mapping[str, Any] | None = None,
    learning_rate: float = 0.05,
    epochs: int = 200,
    l2: float = 0.01,
    half_life_days: float = 180.0,
    min_collaborative_interactions: int = 5,
    cutoff: datetime | str | None = None,
    min_validation_pairs_per_category: int = 10,
) -> dict[str, Any]:
    """Entraîne le ranker avec un cutoff temporel global."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed doit être un entier.")
    if (
        not math.isfinite(validation_fraction)
        or validation_fraction <= 0.0
        or validation_fraction >= 1.0
    ):
        raise ValueError("validation_fraction doit être comprise entre 0 et 1.")
    if (
        isinstance(min_validation_pairs_per_category, bool)
        or not isinstance(min_validation_pairs_per_category, int)
        or min_validation_pairs_per_category < 1
    ):
        raise ValueError(
            "min_validation_pairs_per_category doit être un entier positif."
        )

    options = dict(dataset_options or {})
    if "seed" in options:
        raise ValueError("La seed du dataset doit être fournie avec le paramètre seed.")

    dataset = generate_synthetic_dataset(seed=seed, **options)
    metadata = dataset.get("metadata", {})
    if metadata.get("source") != SOURCE_SYNTHETIQUE:
        raise ValueError("Cet entraînement accepte uniquement le dataset synthétique.")

    paires_entrainement, paires_validation, date_cutoff = _separer_paires_globalement(
        dataset["paires_apprentissage"],
        validation_fraction,
        cutoff,
    )

    tous_les_objets = dataset["campagnes"] + dataset["evenements"]
    objets_par_id: dict[str, Mapping[str, Any]] = {}
    dates_publication: dict[str, datetime] = {}
    for numero, objet in enumerate(tous_les_objets):
        if not isinstance(objet, Mapping):
            raise ValueError(f"Le catalogue contient un objet invalide à l'index {numero}.")
        objet_id = str(objet.get("id", "")).strip()
        if not objet_id or objet_id in objets_par_id:
            raise ValueError(
                f"L'identifiant d'objet à l'index {numero} est vide ou dupliqué."
            )
        objets_par_id[objet_id] = objet
        dates_publication[objet_id] = _lire_date_utc(
            objet.get("date_publication"),
            f"objets[{numero}].date_publication",
        )

    objets_connus = {
        objet_id
        for objet_id, publication in dates_publication.items()
        if publication <= date_cutoff
    }
    catalogue_connu = [
        objet
        for objet in tous_les_objets
        if str(objet["id"]) in objets_connus
    ]
    if not catalogue_connu:
        raise ValueError("Aucun objet n'était publié à la date du cutoff global.")

    for pair in paires_entrainement + paires_validation:
        _verifier_disponibilite_paire(pair, objets_par_id)

    toutes_interactions = dataset["interactions_positives"]
    interactions_entrainement = []
    for numero, interaction in enumerate(toutes_interactions):
        if not isinstance(interaction, Mapping):
            raise ValueError(
                f"L'interaction positive {numero} doit être un dictionnaire."
            )
        date_interaction = _lire_date_utc(
            interaction.get("date_interaction"),
            f"interactions_positives[{numero}].date_interaction",
        )
        if date_interaction > date_cutoff:
            continue
        objet_id = str(interaction.get("objet_id", "")).strip()
        if objet_id not in objets_connus:
            raise ValueError(
                f"L'interaction {numero} référence un objet absent du catalogue au cutoff."
            )
        interactions_entrainement.append(interaction)

    constructeur = HybridFeatureBuilder(
        half_life_days=half_life_days,
        min_collaborative_interactions=min_collaborative_interactions,
    )
    constructeur.fit(catalogue_connu, interactions_entrainement)
    differences_entrainement = constructeur.pairwise_differences(
        paires_entrainement
    )

    differences_validation: list[np.ndarray] = []
    categories_validation: list[str] = []
    objets_ajoutes: set[str] = set()
    paires_validation_triees = sorted(
        paires_validation,
        key=lambda pair: _lire_date_utc(pair["date_cible"], "date_cible"),
    )
    for pair in paires_validation_triees:
        date_cible = _lire_date_utc(pair["date_cible"], "date_cible")
        ids_paire = (
            str(pair["objet_positif_id"]),
            str(pair["objet_negatif_id"]),
        )
        nouveaux_objets = []
        for objet_id in ids_paire:
            if objet_id not in constructeur.items_ and objet_id not in objets_ajoutes:
                if dates_publication[objet_id] > date_cible:
                    raise ValueError(
                        f"L'objet {objet_id!r} n'était pas publié à date_cible."
                    )
                nouveaux_objets.append(objets_par_id[objet_id])
                objets_ajoutes.add(objet_id)
        if nouveaux_objets:
            constructeur.add_items(nouveaux_objets)

        utilisateur_id = str(pair["utilisateur_id"])
        positif_id = str(pair["objet_positif_id"])
        negatif_id = str(pair["objet_negatif_id"])
        vecteur_positif = constructeur.feature_vector(
            utilisateur_id,
            positif_id,
            as_of=date_cible,
        )
        vecteur_negatif = constructeur.feature_vector(
            utilisateur_id,
            negatif_id,
            as_of=date_cible,
        )
        differences_validation.append(vecteur_positif - vecteur_negatif)
        categories_validation.append(
            _categorie_paire_validation(pair, objets_connus)
        )

    if differences_validation:
        matrice_validation = np.asarray(differences_validation, dtype=np.float64)
    else:
        matrice_validation = np.empty(
            (0, len(HybridFeatureBuilder.FEATURE_NAMES)),
            dtype=np.float64,
        )

    if differences_entrainement.ndim != 2:
        raise ValueError("La matrice d'entraînement doit être en deux dimensions.")
    if matrice_validation.ndim != 2:
        raise ValueError("La matrice de validation doit être en deux dimensions.")
    if differences_entrainement.shape[1] != len(HybridFeatureBuilder.FEATURE_NAMES):
        raise ValueError("La dimension des caractéristiques d'entraînement est invalide.")
    if matrice_validation.shape[1] != differences_entrainement.shape[1]:
        raise ValueError("Les dimensions entraînement/validation ne correspondent pas.")
    if not np.all(np.isfinite(matrice_validation)):
        raise ValueError("La matrice de validation contient une valeur non finie.")

    ranker = PairwiseRanker(
        learning_rate=learning_rate,
        epochs=epochs,
        l2=l2,
    ).fit(differences_entrainement)

    perte_initiale = float(ranker.loss_history_[0])
    perte_finale = float(ranker.loss_history_[-1])
    marges_validation = ranker.predict_scores(matrice_validation)
    metriques_par_categorie = {
        categorie: _resumer_marges_pairwise(
            [
                float(marge)
                for marge, categorie_paire in zip(
                    marges_validation,
                    categories_validation,
                )
                if categorie_paire == categorie
            ],
            min_validation_pairs_per_category,
        )
        for categorie in _CATEGORIES_VALIDATION
    }
    metriques_validation = _resumer_marges_pairwise(
        marges_validation,
        min_validation_pairs_per_category,
    )
    metrics = {
        "train_pairwise_accuracy": _calculer_exactitude_pairwise(
            ranker,
            differences_entrainement,
        ),
        "validation_pairwise_accuracy": metriques_validation["pairwise_accuracy"],
        "initial_training_loss": perte_initiale,
        "final_training_loss": perte_finale,
        "training_pair_count": int(differences_entrainement.shape[0]),
        "validation_pair_count": int(matrice_validation.shape[0]),
        "validation_correct_predictions": metriques_validation[
            "correct_predictions"
        ],
        "validation_tie_count": metriques_validation["tie_count"],
        "validation_insufficient_sample": metriques_validation[
            "insufficient_sample"
        ],
        "validation_by_category": metriques_par_categorie,
    }

    return {
        "source": SOURCE_SYNTHETIQUE,
        "seed": seed,
        "feature_names": list(HybridFeatureBuilder.FEATURE_NAMES),
        "weights": [float(weight) for weight in ranker.weights_],
        "model_artifact": create_model_artifact(
            constructeur,
            ranker,
            provenance=ModelProvenance.synthetic(seed=seed),
        ),
        "loss_history": [float(loss) for loss in ranker.loss_history_],
        "training_parameters": {
            "learning_rate": ranker.learning_rate,
            "epochs": ranker.epochs,
            "l2": ranker.l2,
            "half_life_days": constructeur.half_life_days,
            "min_collaborative_interactions": (
                constructeur.min_collaborative_interactions
            ),
            "validation_fraction": validation_fraction,
            "cutoff": date_cutoff.isoformat(),
            "cutoff_strategy": (
                "explicit" if cutoff is not None else "global_date_fraction"
            ),
            "min_validation_pairs_per_category": (
                min_validation_pairs_per_category
            ),
            "split_strategy": "global_temporal_cutoff",
            "tfidf_fit_scope": "catalogue_published_at_or_before_cutoff",
        },
        "split": {
            "cutoff": date_cutoff.isoformat(),
            "training_user_count": len(
                {str(pair["utilisateur_id"]) for pair in paires_entrainement}
            ),
            "validation_user_count": len(
                {
                    str(pair["utilisateur_id"])
                    for pair in paires_validation
                }
            ),
            "training_interaction_count": len(interactions_entrainement),
            "training_object_count": len(catalogue_connu),
            "validation_known_object_count": len(
                {
                    objet_id
                    for pair in paires_validation
                    for objet_id in (
                        str(pair["objet_positif_id"]),
                        str(pair["objet_negatif_id"]),
                    )
                    if objet_id in objets_connus
                }
            ),
            "validation_new_object_count": len(
                {
                    objet_id
                    for pair in paires_validation
                    for objet_id in (
                        str(pair["objet_positif_id"]),
                        str(pair["objet_negatif_id"]),
                    )
                    if objet_id not in objets_connus
                }
            ),
            "validation_pair_count_before_object_filter": len(paires_validation),
            "validation_pair_count_skipped_unseen_objects": 0,
        },
        "metrics": metrics,
    }


def save_training_result(
    result: Mapping[str, Any],
    output_path: str | Path,
) -> Path:
    """Enregistre le rapport d'entraînement synthétique en JSON."""
    if result.get("source") != SOURCE_SYNTHETIQUE:
        raise ValueError("Seuls les résultats synthétiques peuvent être enregistrés ici.")

    destination = Path(output_path)
    contenu = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    destination.write_text(contenu + "\n", encoding="utf-8")
    return destination


def train_and_display(
    seed: int = 42,
    output_path: str | Path | None = None,
    artifact_output_path: str | Path | None = None,
    **training_options: Any,
) -> dict[str, Any]:
    """Affiche les métriques et peut sauvegarder le rapport et l'artefact séparément."""
    if (
        output_path is not None
        and artifact_output_path is not None
        and Path(output_path).resolve() == Path(artifact_output_path).resolve()
    ):
        raise ValueError(
            "Le rapport et l'artefact doivent être enregistrés dans deux fichiers distincts."
        )

    result = train_synthetic_model(seed=seed, **training_options)
    metrics = result["metrics"]

    print("Résultats d'entraînement sur données synthétiques uniquement")
    print(f"Seed : {result['seed']}")
    print(f"Paires d'entraînement : {metrics['training_pair_count']}")
    print(f"Paires de validation : {metrics['validation_pair_count']}")
    validation_accuracy = metrics["validation_pairwise_accuracy"]
    if validation_accuracy is None:
        print("Exactitude pairwise (validation) : non évaluable")
    else:
        print(
            "Exactitude pairwise (validation) : "
            f"{validation_accuracy:.3f}"
        )
    for categorie, resultats in metrics["validation_by_category"].items():
        exactitude = resultats["pairwise_accuracy"]
        texte_exactitude = (
            "non évaluable"
            if exactitude is None
            else f"{exactitude:.3f}"
        )
        suffixe = (
            " (échantillon insuffisant)"
            if resultats["insufficient_sample"]
            else ""
        )
        print(
            f"  {categorie} : {resultats['pair_count']} paires, "
            f"{resultats['correct_predictions']} correctes, "
            f"exactitude {texte_exactitude}{suffixe}"
        )
    print(
        "Perte d'entraînement : "
        f"{metrics['initial_training_loss']:.6f} -> "
        f"{metrics['final_training_loss']:.6f}"
    )
    print("Ces résultats synthétiques ne représentent pas des performances réelles.")

    if output_path is not None:
        destination = save_training_result(result, output_path)
        print(f"Rapport enregistré : {destination}")
    if artifact_output_path is not None:
        artifact_destination = save_model_artifact(
            result["model_artifact"],
            artifact_output_path,
        )
        print(f"Artefact rechargeable enregistré : {artifact_destination}")
    return result


if __name__ == "__main__":
    train_and_display()
