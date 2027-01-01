"""Shared deterministic helpers and signed artifact storage."""

import hashlib
import hmac
import json
import os
import tempfile
from pathlib import Path

from django.conf import settings


ARTIFACT_DIR = Path(settings.BASE_DIR) / "var" / "smart_participation"


def json_safe(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def signed_artifact_path(name):
    if name not in {"attendance", "capacity", "qr_security", "organizer_insights"}:
        raise ValueError("Unknown Smart Participation artifact.")
    return ARTIFACT_DIR / f"{name}.joblib"


def _signature(payload):
    return hmac.new(str(settings.SECRET_KEY).encode("utf-8"), payload, hashlib.sha256).hexdigest()


def _manifest_signature(digest, metadata):
    manifest = json.dumps({"sha256": digest, "metadata": json_safe(metadata)}, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return _signature(manifest)


def save_signed_artifact(name, estimator, metadata):
    """Atomically write a trusted local artifact and a signed provenance file."""
    import joblib

    if not metadata.get("validated") or not metadata.get("evaluation"):
        raise ValueError("Only evaluated, validated artifacts may be persisted.")
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    model_path = signed_artifact_path(name)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{name}-", suffix=".tmp", dir=ARTIFACT_DIR)
    os.close(fd)
    try:
        joblib.dump(estimator, temporary_name, compress=3)
        payload = Path(temporary_name).read_bytes()
        os.replace(temporary_name, model_path)
        provenance = {
            "artifact": model_path.name,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "metadata": json_safe(metadata),
        }
        provenance["signature"] = _signature(payload)
        provenance["manifest_signature"] = _manifest_signature(provenance["sha256"], provenance["metadata"])
        sidecar = model_path.with_suffix(".json")
        sidecar.write_text(json.dumps(provenance, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)
    return model_path


def load_signed_artifact(name):
    """Verify provenance before deserializing; only local signed files are trusted."""
    import joblib

    model_path = signed_artifact_path(name)
    sidecar = model_path.with_suffix(".json")
    if not model_path.is_file() or not sidecar.is_file():
        return None, {"active": False, "reason": "Aucun artefact validé n'est disponible."}
    try:
        payload = model_path.read_bytes()
        provenance = json.loads(sidecar.read_text(encoding="utf-8"))
        metadata = provenance["metadata"]
        valid = (
            metadata.get("validated") is True
            and hmac.compare_digest(provenance["sha256"], hashlib.sha256(payload).hexdigest())
            and hmac.compare_digest(provenance["signature"], _signature(payload))
            and hmac.compare_digest(provenance["manifest_signature"], _manifest_signature(provenance["sha256"], metadata))
        )
        if not valid:
            return None, {"active": False, "reason": "Signature ou provenance d'artefact invalide."}
        return joblib.load(model_path), {"active": True, "metadata": metadata}
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None, {"active": False, "reason": "Artefact illisible ou provenance invalide."}


def ready_status(*, observations, minimum, reason, model_name, evaluation=None):
    enough = observations >= minimum
    return {
        "model": model_name,
        "state": "candidate_ready_for_evaluation" if enough else "waiting_for_data",
        "observations": observations,
        "minimum_observations": minimum,
        "training_performed": False,
        "active": False,
        "evaluation": evaluation,
        "reason": reason if enough else f"Données insuffisantes : {observations}/{minimum}. {reason}",
    }

