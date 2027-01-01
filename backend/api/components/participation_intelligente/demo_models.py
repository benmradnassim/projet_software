"""Read-only inference from hash-verified synthetic experiment artifacts.

These artifacts stay under the experimental/synthetic directory and are never
copied to, or accepted by, the production signed-artifact loader.
"""

from functools import lru_cache
import hashlib
import json
from pathlib import Path

from django.conf import settings

PHASE22_RUN = "run-20261231T131211Z-phase2_2-seeds-20270201-20270205"
SAMPLE_SEED = 20270205
RUN_PATH = (Path(settings.BASE_DIR) / "var" / "smart_participation" / "experimental"
            / "synthetic" / "phase2_2" / PHASE22_RUN).resolve()


@lru_cache(maxsize=8)
def _artifact(filename):
    manifest_path = RUN_PATH / "manifest.json"
    if not manifest_path.is_file():
        return None, "Artefact expérimental synthétique indisponible."
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("origin") != "synthetic" or manifest.get("activation_allowed") is not False:
            return None, "Le manifeste ne prouve pas l'isolation synthétique de l'artefact."
        path = (RUN_PATH / filename).resolve()
        if not path.is_relative_to(RUN_PATH) or not path.is_file():
            return None, "Fichier artefact absent ou hors du laboratoire synthétique."
        expected = manifest.get("file_sha256", {}).get(filename)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if not expected or expected != actual:
            return None, "Empreinte SHA-256 de l'artefact incorrecte."
        import joblib
        artifact = joblib.load(path)
        if not isinstance(artifact, dict) or artifact.get("synthetic_only") is not True:
            return None, "L'artefact n'est pas marqué synthetic_only."
        return artifact, None
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError, ImportError) as error:
        return None, f"Chargement expérimental impossible : {type(error).__name__}."


def _matrix(rows, numeric, categorical):
    from api.components.participation_intelligente.ml.synthetic.phase2_2 import _feature_frame
    return _feature_frame(rows, list(numeric), list(categorical))


def artifact_status():
    specs = {
        "attendance": f"attendance-cold_start_unseen_citizens-seed-{SAMPLE_SEED}.joblib",
        "capacity": f"capacity-PoissonRegressor-seed-{SAMPLE_SEED}.joblib",
        "qr_security": f"qr_security-isolation_forest-seed-{SAMPLE_SEED}.joblib",
        "organizer_pre_event": f"organizer_insights-pre_event-seed-{SAMPLE_SEED}.joblib",
        "organizer_retrospective": f"organizer_insights-retrospective-seed-{SAMPLE_SEED}.joblib",
    }
    output = {}
    for name, filename in specs.items():
        artifact, reason = _artifact(filename)
        output[name] = {
            "available": artifact is not None,
            "artifact": filename if artifact is not None else None,
            "training_origin": "synthetic_experiment" if artifact is not None else None,
            "production_active": False,
            "validated_on_real_data": False,
            "reason": reason,
        }
    return output


def predict_attendance(features):
    artifact, reason = _artifact(f"attendance-cold_start_unseen_citizens-seed-{SAMPLE_SEED}.joblib")
    if artifact is None:
        return None, reason
    row = {"features": features}
    matrix = _matrix([row], artifact["features_numeric"], artifact["features_categorical"])
    return float(artifact["model"].predict_proba(matrix)[0, 1]), None


def predict_capacity(features):
    artifact, reason = _artifact(f"capacity-PoissonRegressor-seed-{SAMPLE_SEED}.joblib")
    if artifact is None:
        return None, reason
    matrix = _matrix([{"features": features}], artifact["features_numeric"], artifact["features_categorical"])
    return max(0.0, float(artifact["model"].predict(matrix)[0])), None


def score_qr(features):
    artifact, reason = _artifact(f"qr_security-isolation_forest-seed-{SAMPLE_SEED}.joblib")
    if artifact is None:
        return None, None, reason
    keys = artifact["features"]
    matrix = [[features[key] for key in keys]]
    score = float(-artifact["model"].decision_function(matrix)[0])
    return score, score >= float(artifact["threshold"]), None


def assign_organizer_cluster(features, *, retrospective=False):
    track = "retrospective" if retrospective else "pre_event"
    artifact, reason = _artifact(f"organizer_insights-{track}-seed-{SAMPLE_SEED}.joblib")
    if artifact is None:
        return None, reason
    numeric, categorical = artifact["features_numeric"], artifact["features_categorical"]
    matrix = _matrix([{"features": features}], numeric, categorical)
    transformed = artifact["preprocessor"].transform(matrix)
    return int(artifact["clusterer"].predict(transformed)[0]), None
