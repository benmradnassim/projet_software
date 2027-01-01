"""Persistance JSON des paramètres d'inférence, sans historique utilisateur."""

import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from django.core import signing

from .algorithm import (
    HybridFeatureBuilder,
    HybridRecommender,
    PairwiseRanker,
)


ARTIFACT_VERSION = 2
_ARTIFACT_SIGNING_SALT = "api.recommandation.model-artifact.v2"


@dataclass(frozen=True, init=False)
class ModelProvenance:
    """Provenance contrôlée; les artefacts Django doivent venir du pipeline autorisé."""

    origin: str
    stage: str
    dataset_fingerprint: str | None
    training_cutoff: str | None
    training_run_id: str | None

    def __init__(
        self,
        origin: str,
        stage: str,
        dataset_fingerprint: str | None = None,
        training_cutoff: str | None = None,
        training_run_id: str | None = None,
    ) -> None:
        if (
            not isinstance(origin, str)
            or origin not in {"synthetic", "experimental", "django"}
        ):
            raise ValueError("Origine de provenance inconnue.")
        if (
            not isinstance(stage, str)
            or stage not in {"experimental", "validated"}
        ):
            raise ValueError("Étape de provenance inconnue.")
        if origin == "django":
            raise ValueError(
                "La provenance Django ne peut être émise que par un pipeline "
                "d'entraînement Django validé, qui n'existe pas encore."
            )
        elif stage != "experimental":
            raise ValueError(
                "Seul un modèle Django peut porter le statut validated."
            )

        object.__setattr__(self, "origin", origin)
        object.__setattr__(self, "stage", stage)
        object.__setattr__(self, "dataset_fingerprint", dataset_fingerprint)
        object.__setattr__(self, "training_cutoff", training_cutoff)
        object.__setattr__(self, "training_run_id", training_run_id)

    @classmethod
    def synthetic(cls, seed: int | None = None) -> "ModelProvenance":
        run_id = f"synthetic-seed-{seed}" if seed is not None else None
        return cls(
            origin="synthetic",
            stage="experimental",
            training_run_id=run_id,
        )

    @classmethod
    def experimental(cls) -> "ModelProvenance":
        return cls(origin="experimental", stage="experimental")

    def to_dict(self) -> dict[str, Any]:
        return {
            "origin": self.origin,
            "stage": self.stage,
            "dataset_fingerprint": self.dataset_fingerprint,
            "training_cutoff": self.training_cutoff,
            "training_run_id": self.training_run_id,
        }


def _verifier_signature(artifact: Mapping[str, Any]) -> None:
    signature = artifact.get("integrity_signature")
    if not isinstance(signature, str) or not signature:
        raise ValueError("La signature de l'artefact est absente.")
    contenu = {
        cle: valeur
        for cle, valeur in artifact.items()
        if cle != "integrity_signature"
    }
    try:
        contenu_signe = signing.loads(
            signature,
            salt=_ARTIFACT_SIGNING_SALT,
        )
    except signing.BadSignature as exc:
        raise ValueError("La signature de l'artefact est invalide.") from exc
    if contenu_signe != contenu:
        raise ValueError("Le contenu de l'artefact ne correspond pas à sa signature.")


def create_model_artifact(
    feature_builder: HybridFeatureBuilder,
    ranker: PairwiseRanker,
    provenance: ModelProvenance,
) -> dict[str, Any]:
    """Crée un artefact sérialisable sans stocker d'utilisateurs ni d'interactions."""
    if not feature_builder.is_fitted_:
        raise ValueError("Le constructeur de caractéristiques n'est pas ajusté.")
    if ranker.weights_ is None or ranker.n_features_in_ is None:
        raise ValueError("Le ranker n'est pas ajusté.")
    if ranker.n_features_in_ != len(HybridFeatureBuilder.FEATURE_NAMES):
        raise ValueError("La dimension du ranker ne correspond pas aux caractéristiques.")
    if not isinstance(provenance, ModelProvenance):
        raise ValueError("Une provenance contrôlée est obligatoire.")

    artifact = {
        "artifact_version": ARTIFACT_VERSION,
        "provenance": provenance.to_dict(),
        "feature_names": list(HybridFeatureBuilder.FEATURE_NAMES),
        "feature_builder": {
            "half_life_days": feature_builder.half_life_days,
            "min_collaborative_interactions": (
                feature_builder.min_collaborative_interactions
            ),
            "text_encoder": feature_builder.text_encoder.to_state(),
        },
        "ranker": ranker.to_state(),
    }
    artifact["integrity_signature"] = signing.dumps(
        artifact,
        salt=_ARTIFACT_SIGNING_SALT,
    )
    return artifact


def save_model_artifact(
    artifact: Mapping[str, Any],
    output_path: str | Path,
) -> Path:
    """Écrit atomiquement l'artefact JSON dans le chemin fourni."""
    if not isinstance(artifact, Mapping):
        raise ValueError("L'artefact du modèle doit être un dictionnaire.")
    if artifact.get("artifact_version") != ARTIFACT_VERSION:
        raise ValueError("Seuls les artefacts de version courante peuvent être sauvegardés.")
    _verifier_signature(artifact)
    contenu = json.dumps(
        artifact,
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )
    destination = Path(output_path)
    chemin_temporaire: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as fichier:
            chemin_temporaire = Path(fichier.name)
            fichier.write(contenu + "\n")
        os.replace(chemin_temporaire, destination)
    finally:
        if chemin_temporaire is not None and chemin_temporaire.exists():
            chemin_temporaire.unlink()
    return destination


def load_model_artifact(
    input_path: str | Path,
    items: Sequence[Mapping[str, Any]],
    positive_interactions: Sequence[Mapping[str, Any]],
    as_of: datetime | date | None = None,
) -> HybridRecommender:
    """Charge les poids/IDF sauvegardés et prépare les données Django courantes."""
    with Path(input_path).open("r", encoding="utf-8") as fichier:
        artifact = json.load(fichier)
    if not isinstance(artifact, Mapping):
        raise ValueError("Le fichier d'artefact doit contenir un objet JSON.")
    version = artifact.get("artifact_version")
    if version == ARTIFACT_VERSION:
        _verifier_signature(artifact)
    elif version != 1:
        raise ValueError("La version de l'artefact est inconnue.")
    recommender = HybridRecommender.from_artifact(
        artifact,
        items=items,
        positive_interactions=positive_interactions,
        as_of=as_of,
    )
    recommender.artifact_signature_valid_ = version == ARTIFACT_VERSION
    return recommender
