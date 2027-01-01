"""Attendance prediction: explicit closed-event labels and temporal evaluation."""

from collections import Counter

from django.conf import settings

from ..attendance_dataset import extract_attendance_outcomes, split_attendance_temporally
from .common import load_signed_artifact, ready_status


NUMERIC = ("event_weekday", "event_month", "event_hour", "event_capacity", "has_campaign",
           "days_from_request_to_event", "prior_verified_attendances")
CATEGORICAL = ("event_city", "campaign_category")
MIN_OBSERVATIONS = 100
MIN_PER_CLASS = 20
MIN_EVENTS = 10


def extract_dataset(*, as_of=None):
    return extract_attendance_outcomes(as_of=as_of)


def _rows(samples):
    return [{key: sample["features"][key] for key in (*NUMERIC, *CATEGORICAL)} for sample in samples]


def _pipeline():
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    from sklearn.pipeline import make_pipeline

    preprocess = ColumnTransformer([
        ("numeric", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), list(NUMERIC)),
        ("category", make_pipeline(SimpleImputer(strategy="most_frequent"), OneHotEncoder(handle_unknown="ignore")), list(CATEGORICAL)),
    ])
    return Pipeline([("features", preprocess), ("classifier", LogisticRegression(max_iter=1000, random_state=42))])


def evaluate_and_train(dataset):
    """Fit only a candidate; no artifact is written here."""
    from sklearn.metrics import brier_score_loss, log_loss, precision_score, recall_score

    samples = dataset["samples"]
    labels = [int(sample["label"]) for sample in samples]
    summary = dataset["summary"]
    if (len(samples) < MIN_OBSERVATIONS or min(Counter(labels).values(), default=0) < MIN_PER_CLASS
            or summary.get("events", 0) < MIN_EVENTS):
        return None, {"validated": False, "reason": "Seuil minimal: 100 labels, 20 par classe et 10 événements."}
    split = split_attendance_temporally(samples, test_fraction=0.2, validation_fraction=0.2)
    if not split["ready"]:
        return None, {"validated": False, "reason": split["reason"]}
    train, test = split["train"], split["test"]
    train_y = [int(row["label"]) for row in train]
    test_y = [int(row["label"]) for row in test]
    if len(set(train_y)) < 2 or len(set(test_y)) < 2 or len({row["event_group"] for row in test}) < 2:
        return None, {"validated": False, "reason": "Les partitions temporelles doivent contenir les deux classes et plusieurs événements test."}
    estimator = _pipeline()
    estimator.fit(_rows(train), train_y)
    probabilities = estimator.predict_proba(_rows(test))[:, 1]
    predictions = (probabilities >= 0.5).astype(int)
    baseline_probability = sum(train_y) / len(train_y)
    brier = float(brier_score_loss(test_y, probabilities))
    baseline_brier = float(brier_score_loss(test_y, [baseline_probability] * len(test_y)))
    metrics = {
        "test_observations": len(test), "test_events": len({row["event_group"] for row in test}),
        "brier_score": brier, "baseline_brier_score": baseline_brier,
        "log_loss": float(log_loss(test_y, probabilities, labels=[0, 1])),
        "precision_at_0_5": float(precision_score(test_y, predictions, zero_division=0)),
        "recall_at_0_5": float(recall_score(test_y, predictions, zero_division=0)),
        "calibration_bins": _calibration_bins(test_y, probabilities),
    }
    validated = brier < baseline_brier and metrics["recall_at_0_5"] >= 0.4
    return estimator, {"validated": validated, "metrics": metrics,
                       "reason": "Critères atteints." if validated else "Échec de comparaison au baseline: Brier inférieur requis et rappel minimal 0,40."}


def _calibration_bins(labels, probabilities, bins=5):
    output = []
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        values = [(y, p) for y, p in zip(labels, probabilities) if low <= p < high or (index == bins - 1 and p == 1)]
        if values:
            output.append({"bin": index + 1, "count": len(values), "mean_probability": round(sum(p for _, p in values) / len(values), 5),
                           "observed_rate": round(sum(y for y, _ in values) / len(values), 5)})
    return output


def predict_presence(features):
    estimator, status = load_signed_artifact("attendance")
    if estimator is None:
        return None, status
    row = {key: features[key] for key in (*NUMERIC, *CATEGORICAL)}
    return float(estimator.predict_proba([row])[0, 1]), status


def status(dataset=None):
    dataset = dataset or extract_dataset()
    summary = dataset["summary"]
    result = ready_status(observations=summary["labeled"], minimum=MIN_OBSERVATIONS,
                          reason=f"Il faut aussi {MIN_PER_CLASS} labels par classe et {MIN_EVENTS} événements clôturés.",
                          model_name="LogisticRegression")
    result.update({"positive_labels": summary["training_presences"], "negative_labels": summary["training_absences"],
                   "events": summary["events"], "unknown_excluded": summary["unknown_excluded"]})
    _, artifact = load_signed_artifact("attendance")
    result["active"] = bool(artifact.get("active"))
    if not result["active"]:
        result["reason"] = summary["reason"]
    return result

