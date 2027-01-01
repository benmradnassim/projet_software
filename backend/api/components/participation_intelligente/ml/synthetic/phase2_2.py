"""Phase 2.2: isolated synthetic experiments with explicit prediction times.

The runner imports only the generic matrix/split helpers from the synthetic
experiment module. It does not access the ORM, real datasets, production model
loaders, QR business rules, or PairwiseRanker.
"""

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import random
import re
import statistics

import joblib
import numpy as np
import sklearn
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.linear_model import LogisticRegression, PoissonRegressor
from sklearn.metrics import (
    adjusted_rand_score,
    average_precision_score,
    brier_score_loss,
    log_loss,
    mean_absolute_error,
    mean_squared_error,
    normalized_mutual_info_score,
    precision_score,
    recall_score,
    roc_auc_score,
    silhouette_score,
)
from sklearn.pipeline import make_pipeline

from .experiment import (
    _feature_frame,
    _structured_preprocessor,
    _temporal_split,
)

GENERATOR_VERSION = "2.2.0"
SEEDS = (20270201, 20270202, 20270203, 20270204, 20270205)
CITIES = ("Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul")
CATEGORIES = ("education", "environment", "solidarity", "health")
ATT_NUMERIC = [
    "event_weekday", "event_month", "event_hour", "event_capacity",
    "has_campaign", "days_from_request_to_event", "prior_verified_attendances",
]
ATT_CATEGORICAL = ["event_city", "campaign_category"]
CAP_NUMERIC = ["weekday", "month", "hour", "capacity", "accepted_at_close", "has_campaign"]
CAP_CATEGORICAL = ["city"]
QR_FEATURES = [
    "attempts", "failed_attempts", "successes", "distinct_qr_fingerprints",
    "repeated_fingerprint_attempts", "distinct_targets", "active_minutes",
    "has_event_target",
]
INS_PRE_NUMERIC = ["weekday", "month", "hour", "capacity", "has_campaign"]
INS_PRE_CATEGORICAL = ["city", "category"]
INS_RETRO_NUMERIC = INS_PRE_NUMERIC + ["accepted_real", "participation_rate"]
PREDICTION_PROTOCOLS = {
    "attendance_temporal": "future event cohort; citizen overlap is allowed and recorded",
    "attendance_cold_start": "future event cohort and disjoint citizen cohorts across train/validation/test",
    "capacity": "at registration close, before event start; uses a timestamped signup-close snapshot",
    "qr_security": "as_of is the end of a fixed 30-minute observation window",
    "organizer_pre_event": "before event start; metadata only",
    "organizer_retrospective": "after event; accepted and attendance-rate aggregates are allowed",
}


def _iso(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _json_lines(rows):
    return "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for row in rows
    ).encode("utf-8")


def generate(seed):
    """Create four separate datasets, with stable anonymous split-only groups."""
    rng = random.Random(seed)
    events = 120
    citizens = {
        "train": [f"citizen-syn-{index:04d}" for index in range(0, 144)],
        "validation": [f"citizen-syn-{index:04d}" for index in range(144, 192)],
        "test": [f"citizen-syn-{index:04d}" for index in range(192, 240)],
    }
    event_start = datetime(2023, 1, 1, 10, tzinfo=timezone.utc)
    cities = CITIES
    categories = CATEGORIES
    history = {citizen: 0 for cohort in citizens.values() for citizen in cohort}
    citizen_cohort = {citizen: cohort for cohort, values in citizens.items() for citizen in values}

    attendance = []
    for event_index in range(events):
        event_at = event_start + timedelta(days=7 * event_index, hours=rng.randrange(0, 5))
        city = rng.choice(cities)
        category = rng.choice(categories)
        capacity = rng.randint(30, 180)
        attendees = []
        for cohort, count in (("train", 12), ("validation", 4), ("test", 4)):
            attendees.extend((citizen, cohort) for citizen in rng.sample(citizens[cohort], count))
        rng.shuffle(attendees)
        for citizen, cohort in attendees:
            prior = history[citizen]
            # Held-out cohorts model cold-start citizens: their pre-event
            # history is deliberately not provided to the cold-start features.
            prior_feature = prior if cohort == "train" else 0
            delay = rng.randint(1, 60)
            linear = (-0.30 + 0.028 * prior_feature - 0.020 * delay
                      - 0.020 * max(0, event_at.hour - 17)
                      + (0.10 if event_at.weekday() < 5 else -0.10)
                      + rng.gauss(0, 0.28))
            probability = 1 / (1 + math.exp(-linear))
            unknown = rng.random() < 0.10
            label = None if unknown else int(rng.random() < probability)
            if label == 1:
                history[citizen] += 1
            attendance.append({
                "sample_id": f"attendance-{event_index:04d}-{citizen}",
                "event_group": f"event-{event_index:04d}",
                "event_order": event_index,
                "citizen_group": citizen,
                "citizen_cohort": cohort,
                "event_at": _iso(event_at),
                "prediction_as_of": _iso(event_at - timedelta(days=1)),
                "label": label,
                "features": {
                    "event_weekday": event_at.weekday(), "event_month": event_at.month,
                    "event_hour": event_at.hour, "event_capacity": capacity,
                    "event_city": city, "campaign_category": category,
                    "has_campaign": int(rng.random() < 0.6),
                    "days_from_request_to_event": float(delay),
                    "prior_verified_attendances": prior_feature,
                },
                "synthetic": True,
            })

    capacity_rows = []
    for event_index in range(events):
        event_at = event_start + timedelta(days=7 * event_index, hours=rng.randrange(0, 5))
        registration_closed_at = event_at - timedelta(days=rng.randint(5, 14))
        event_capacity = rng.choice((20, 40, 80, 150, 250, 350))
        accepted_snapshot = rng.randint(0, event_capacity)
        city = rng.choice(cities)
        category_rate = {"Tunis": 0.48, "Sfax": 0.43, "Sousse": 0.46,
                         "Bizerte": 0.40, "Nabeul": 0.42}[city]
        if accepted_snapshot == 0:
            verified_presence_count = 0
        else:
            rate = max(0.08, min(0.92, category_rate + rng.gauss(0, 0.16)))
            verified_presence_count = min(
                accepted_snapshot,
                max(0, round(accepted_snapshot * rate + rng.gauss(0, max(1, accepted_snapshot * 0.06)))),
            )
        capacity_rows.append({
            "event_group": f"capacity-event-{event_index:04d}",
            "event_order": event_index,
            "event_at": _iso(event_at),
            "prediction_as_of": _iso(registration_closed_at),
            "registration_closed_at": _iso(registration_closed_at),
            "target_kind": "verified_presence_count",
            "target": verified_presence_count,
            "features": {
                "weekday": event_at.weekday(), "month": event_at.month,
                "hour": event_at.hour, "capacity": event_capacity,
                "accepted_at_close": accepted_snapshot, "city": city,
                "has_campaign": int(rng.random() < 0.6),
            },
            "synthetic": True,
        })

    qr_rows = []
    qr_scenarios = {
        "ordinary": (4, 0, 45),
        "read_retry": (6, 2, 30),
        "technical_repeat": (11, 4, 18),
        "unusual_pattern": (20, 12, 7),
        "overlap_pattern": (14, 7, 12),
    }
    qr_weights = (0.45, 0.18, 0.17, 0.12, 0.08)
    for actor_index in range(100):
        cohort = "train" if actor_index < 60 else "validation" if actor_index < 80 else "test"
        start_day = {"train": 1, "validation": 61, "test": 81}[cohort]
        for observation_index in range(6):
            scenario = rng.choices(tuple(qr_scenarios), qr_weights)[0]
            typical_attempts, typical_failed, typical_minutes = qr_scenarios[scenario]
            attempts = max(1, round(rng.gauss(typical_attempts, max(1.5, typical_attempts * 0.3))))
            failed = min(attempts, max(0, round(rng.gauss(typical_failed, 1.5))))
            repeated = min(attempts, max(0, round(rng.gauss(max(0.5, typical_failed * 0.75), 1.5))))
            observation_end = (datetime(2024, 1, 1, tzinfo=timezone.utc)
                               + timedelta(days=start_day - 1 + observation_index))
            window_start = observation_end - timedelta(minutes=30)
            synthetic_class = "unusual_pattern" if scenario in {"unusual_pattern", "overlap_pattern"} else "expected_or_technical"
            qr_rows.append({
                "sample_id": f"qr-{actor_index:03d}-{observation_index:02d}",
                "synthetic_actor_group": f"scanner-syn-{actor_index:03d}",
                "cohort": cohort,
                "group_date": observation_end.date().isoformat(),
                "window_start": _iso(window_start), "window_end": _iso(observation_end),
                "as_of": _iso(observation_end),
                "scenario": scenario,
                "synthetic_behavior_class": synthetic_class,
                "features": {
                    "attempts": attempts, "failed_attempts": failed,
                    "successes": attempts - failed,
                    "distinct_qr_fingerprints": max(1, attempts - repeated),
                    "repeated_fingerprint_attempts": repeated,
                    "distinct_targets": rng.randint(1, 3),
                    "active_minutes": max(1, round(rng.gauss(typical_minutes, 4))),
                    "has_event_target": int(rng.random() < 0.75),
                },
                "synthetic": True,
            })

    insights = []
    profiles = (
        ("small_local", 30, 0.30, 9, 0.30),
        ("community", 90, 0.52, 14, 0.55),
        ("large_city", 190, 0.70, 18, 0.78),
    )
    for event_index in range(300):
        profile_index = rng.randrange(3)
        profile, typical_capacity, accepted_rate, typical_hour, campaign_rate = profiles[profile_index]
        event_at = event_start + timedelta(
            days=5 * event_index, hours=max(7, min(21, round(rng.gauss(typical_hour, 2))))
        )
        capacity_value = max(10, round(rng.gauss(typical_capacity, typical_capacity * 0.18)))
        accepted_real = max(0, min(capacity_value, round(
            rng.gauss(capacity_value * accepted_rate, capacity_value * 0.10)
        )))
        participation_rate = max(0.02, min(0.98, accepted_rate + rng.gauss(0, 0.12)))
        pre_event = {
            "weekday": event_at.weekday(), "month": event_at.month,
            "hour": event_at.hour, "capacity": capacity_value,
            "has_campaign": int(rng.random() < campaign_rate),
            "city": rng.choice(cities), "category": rng.choice(categories),
        }
        retrospective = {
            **pre_event, "accepted_real": accepted_real,
            "participation_rate": participation_rate,
        }
        insights.append({
            "event_id": f"insight-event-{event_index:04d}",
            "event_at": _iso(event_at), "latent_profile": profile,
            "features_pre_event": pre_event,
            "features_retrospective": retrospective,
            "synthetic": True,
        })

    return {
        "attendance": attendance,
        "capacity": capacity_rows,
        "qr_security": qr_rows,
        "organizer_insights": insights,
    }


def _chronological_split(rows, group_key, date_key):
    train, validation, test = _temporal_split(rows, group_key, date_key)
    sets = [{row[group_key] for row in part} for part in (train, validation, test)]
    assert not any(sets[i] & sets[j] for i in range(3) for j in range(i + 1, 3))
    dates = {row[group_key]: row[date_key] for row in rows}
    assert max(dates[key] for key in sets[0]) < min(dates[key] for key in sets[1])
    assert max(dates[key] for key in sets[1]) < min(dates[key] for key in sets[2])
    return train, validation, test


def _attendance_cold_split(known):
    train = [row for row in known if row["event_order"] < 72 and row["citizen_cohort"] == "train"]
    validation = [row for row in known if 72 <= row["event_order"] < 96 and row["citizen_cohort"] == "validation"]
    test = [row for row in known if row["event_order"] >= 96 and row["citizen_cohort"] == "test"]
    parts = (train, validation, test)
    events = [{row["event_group"] for row in part} for part in parts]
    citizens = [{row["citizen_group"] for row in part} for part in parts]
    assert all(parts), "cold-start partition is empty"
    assert not any(events[i] & events[j] for i in range(3) for j in range(i + 1, 3))
    assert not any(citizens[i] & citizens[j] for i in range(3) for j in range(i + 1, 3))
    return parts


def _partition_info(parts, group_key, *, citizen_key=None):
    names = ("train", "validation", "test")
    result = {}
    for name, rows in zip(names, parts):
        result[name] = {
            "rows": len(rows), "groups": len({row[group_key] for row in rows}),
            "date_min": min(row.get("event_at", row.get("group_date")) for row in rows),
            "date_max": max(row.get("event_at", row.get("group_date")) for row in rows),
            "citizens": len({row[citizen_key] for row in rows}) if citizen_key else None,
            "actors": len({row["synthetic_actor_group"] for row in rows}) if "synthetic_actor_group" in rows[0] else None,
        }
    group_sets = [{row[group_key] for row in rows} for rows in parts]
    result["group_overlap"] = any(group_sets[i] & group_sets[j] for i in range(3) for j in range(i + 1, 3))
    if citizen_key:
        sets = [{row[citizen_key] for row in rows} for rows in parts]
        result["citizen_overlap"] = any(sets[i] & sets[j] for i in range(3) for j in range(i + 1, 3))
    if "synthetic_actor_group" in parts[0][0]:
        sets = [{row["synthetic_actor_group"] for row in rows} for rows in parts]
        result["actor_overlap"] = any(sets[i] & sets[j] for i in range(3) for j in range(i + 1, 3))
    return result


def _f1(y_true, y_pred):
    precision = precision_score(y_true, y_pred, zero_division=0)
    recall = recall_score(y_true, y_pred, zero_division=0)
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _calibration(probabilities, labels, bins=10):
    probabilities = np.asarray(probabilities, dtype=float)
    labels = np.asarray(labels, dtype=int)
    rows, ece = [], 0.0
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        mask = (probabilities >= low) & ((probabilities < high) | ((index == bins - 1) & (probabilities <= high)))
        if mask.any():
            confidence = float(probabilities[mask].mean())
            observed = float(labels[mask].mean())
            ece += float(mask.mean()) * abs(confidence - observed)
            rows.append({"bin": index + 1, "count": int(mask.sum()),
                         "mean_probability": confidence, "observed_rate": observed})
    return {"expected_calibration_error": float(ece), "bins": rows}


def _classification_metrics(artifact, rows, baseline_rate):
    model, threshold = artifact["model"], float(artifact["threshold"])
    labels = np.asarray([row["label"] for row in rows], dtype=int)
    probabilities = model.predict_proba(_feature_frame(rows, ATT_NUMERIC, ATT_CATEGORICAL))[:, 1]
    predictions = (probabilities >= threshold).astype(int)
    return {
        "test_rows": len(rows), "brier": float(brier_score_loss(labels, probabilities)),
        "baseline_brier": float(brier_score_loss(labels, np.full(len(labels), baseline_rate))),
        "log_loss": float(log_loss(labels, probabilities, labels=[0, 1])),
        "roc_auc": float(roc_auc_score(labels, probabilities)),
        "pr_auc": float(average_precision_score(labels, probabilities)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "recall": float(recall_score(labels, predictions, zero_division=0)),
        "threshold": threshold, "calibration": _calibration(probabilities, labels),
    }


def _fit_attendance(train, validation, test, output, name):
    if any(len({row["label"] for row in rows}) < 2 for rows in (train, validation, test)):
        raise ValueError(f"{name}: une partition ne contient pas les deux classes.")
    model = make_pipeline(
        _structured_preprocessor(ATT_NUMERIC, ATT_CATEGORICAL),
        LogisticRegression(max_iter=1200, C=1.0, solver="lbfgs", random_state=42),
    )
    model.fit(_feature_frame(train, ATT_NUMERIC, ATT_CATEGORICAL), [row["label"] for row in train])
    validation_probability = model.predict_proba(_feature_frame(validation, ATT_NUMERIC, ATT_CATEGORICAL))[:, 1]
    candidates = (0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70)
    threshold = max(candidates, key=lambda value: _f1(
        [row["label"] for row in validation], (validation_probability >= value).astype(int)
    ))
    artifact = {"model": model, "threshold": float(threshold),
                "threshold_selection": "validation_f1", "features_numeric": ATT_NUMERIC,
                "features_categorical": ATT_CATEGORICAL,
                "synthetic_only": True, "random_state": 42}
    artifact_path = output / f"{name}.joblib"
    joblib.dump(artifact, artifact_path, compress=3)
    loaded = joblib.load(artifact_path)
    baseline_rate = float(np.mean([row["label"] for row in train]))
    metrics = _classification_metrics(loaded, test, baseline_rate)
    # Explicitly verify the object read from disk is the one that produced the
    # test metrics; this also catches accidental threshold loss.
    expected_probabilities = loaded["model"].predict_proba(
        _feature_frame(test, ATT_NUMERIC, ATT_CATEGORICAL)
    )[:, 1]
    assert metrics["threshold"] == loaded["threshold"]
    assert np.array_equal(expected_probabilities >= loaded["threshold"],
                          (expected_probabilities >= metrics["threshold"]))
    return metrics, artifact_path


def _attendance_run(rows, output, seed):
    known = [row for row in rows if row["label"] in (0, 1)]
    unknown = len(rows) - len(known)
    temporal = _chronological_split(known, "event_group", "event_at")
    cold = _attendance_cold_split(known)
    results, artifacts = {}, {}
    for protocol, parts in (("temporal_future_events", temporal), ("cold_start_unseen_citizens", cold)):
        name = f"attendance-{protocol}-seed-{seed}"
        metrics, artifact_path = _fit_attendance(*parts, output, name)
        part_info = _partition_info(parts, "event_group", citizen_key="citizen_group")
        if protocol == "cold_start_unseen_citizens":
            assert part_info["citizen_overlap"] is False
        metrics.update({
            "unknown_labels_excluded": unknown,
            "partitions": part_info,
            "artifact_reloaded_before_scoring": True,
            "threshold_selected_on_validation": True,
            "prediction_as_of": "before event start",
        })
        results[protocol] = metrics
        artifacts[protocol] = {"file": artifact_path.name, "sha256": _sha256(artifact_path)}
    return {"seed": seed, "protocols": results}, artifacts


def _capacity_run(rows, output, seed):
    train, validation, test = _chronological_split(rows, "event_group", "event_at")
    for row in rows:
        if not (row["prediction_as_of"] == row["registration_closed_at"] < row["event_at"]):
            raise ValueError("Capacity prediction timestamp must be signup close, strictly before event start.")
        if row["features"]["accepted_at_close"] > row["features"]["capacity"]:
            raise ValueError("Capacity signup-close snapshot exceeds event capacity.")
    configs = {
        "PoissonRegressor": {"alpha": 2.0, "max_iter": 1200},
        "RandomForestRegressor": {"n_estimators": 180, "min_samples_leaf": 4, "random_state": 42},
    }
    val_scores = {}
    for model_name, params in configs.items():
        estimator = (PoissonRegressor(**params) if model_name == "PoissonRegressor"
                     else RandomForestRegressor(**params))
        prep = _structured_preprocessor(CAP_NUMERIC, CAP_CATEGORICAL)
        model = make_pipeline(prep, estimator)
        model.fit(_feature_frame(train, CAP_NUMERIC, CAP_CATEGORICAL), [row["target"] for row in train])
        prediction = np.maximum(0, model.predict(_feature_frame(validation, CAP_NUMERIC, CAP_CATEGORICAL)))
        val_scores[model_name] = float(mean_absolute_error([row["target"] for row in validation], prediction))
    selected = min(val_scores, key=val_scores.get)
    fit_rows = train + validation
    y_fit = [row["target"] for row in fit_rows]
    baseline_mean = float(np.mean(y_fit))
    results, artifacts = {}, {}
    for model_name, params in configs.items():
        estimator = (PoissonRegressor(**params) if model_name == "PoissonRegressor"
                     else RandomForestRegressor(**params))
        model = make_pipeline(_structured_preprocessor(CAP_NUMERIC, CAP_CATEGORICAL), estimator)
        model.fit(_feature_frame(fit_rows, CAP_NUMERIC, CAP_CATEGORICAL), y_fit)
        artifact = {"model": model, "features_numeric": CAP_NUMERIC,
                    "features_categorical": CAP_CATEGORICAL,
                    "prediction_time": "registration_close_before_event",
                    "target_kind": "verified_presence_count_not_physical_attendance",
                    "synthetic_only": True, "hyperparameters": params}
        path = output / f"capacity-{model_name}-seed-{seed}.joblib"
        joblib.dump(artifact, path, compress=3)
        loaded = joblib.load(path)
        y_test = np.asarray([row["target"] for row in test])
        prediction = np.maximum(0, loaded["model"].predict(
            _feature_frame(test, CAP_NUMERIC, CAP_CATEGORICAL)
        ))
        results[model_name] = {
            "validation_mae": val_scores[model_name],
            "test_mae": float(mean_absolute_error(y_test, prediction)),
            "test_rmse": float(mean_squared_error(y_test, prediction) ** 0.5),
            "baseline_train_validation_mean_mae": float(mean_absolute_error(
                y_test, np.full(len(y_test), baseline_mean)
            )),
            "test_rows": len(test), "artifact_reloaded_before_scoring": True,
            "prediction_time": "registration_close_before_event",
            "target_kind": "verified_presence_count_not_physical_attendance",
        }
        artifacts[model_name] = {"file": path.name, "sha256": _sha256(path)}
    return {
        "seed": seed, "models": results, "validation_selected_model": selected,
        "baseline": {"name": "train_validation_mean", "value": baseline_mean},
        "partitions": _partition_info((train, validation, test), "event_group"),
        "prediction_time_contract_checked": True,
    }, artifacts


def _matrix(rows, keys):
    return np.asarray([[row["features"][key] for key in keys] for row in rows], dtype=float).reshape((len(rows), len(keys)))


def _robust_scores(train_expected, rows):
    train_x = _matrix(train_expected, QR_FEATURES)
    x = _matrix(rows, QR_FEATURES)
    center = np.median(train_x, axis=0)
    mad = np.median(np.abs(train_x - center), axis=0)
    scale = np.where(mad > 1e-9, 1.4826 * mad, 1.0)
    return np.max(np.abs((x - center) / scale), axis=1), center, scale


def _qr_run(rows, output, seed):
    train = [row for row in rows if row["cohort"] == "train"]
    validation = [row for row in rows if row["cohort"] == "validation"]
    test = [row for row in rows if row["cohort"] == "test"]
    actor_sets = [{row["synthetic_actor_group"] for row in part} for part in (train, validation, test)]
    assert not any(actor_sets[i] & actor_sets[j] for i in range(3) for j in range(i + 1, 3))
    assert max(row["as_of"] for row in train) < min(row["as_of"] for row in validation)
    assert max(row["as_of"] for row in validation) < min(row["as_of"] for row in test)
    expected_train = [row for row in train if row["synthetic_behavior_class"] == "expected_or_technical"]
    expected_validation = [row for row in validation if row["synthetic_behavior_class"] == "expected_or_technical"]
    if not expected_train or not expected_validation:
        raise ValueError("QR expected/technical cohorts are required for novelty fitting and thresholding.")
    model = IsolationForest(n_estimators=250, contamination="auto", random_state=42)
    model.fit(_matrix(expected_train, QR_FEATURES))
    expected_scores = -model.decision_function(_matrix(expected_validation, QR_FEATURES))
    threshold = float(np.quantile(expected_scores, 0.90))
    artifact = {
        "model": model, "threshold": threshold, "features": QR_FEATURES,
        "observation_window_minutes": 30, "threshold_source": "validation expected_or_technical q90",
        "synthetic_only": True,
        "label_semantics": "synthetic behavior pattern only; never a fraud label",
    }
    path = output / f"qr_security-isolation_forest-seed-{seed}.joblib"
    joblib.dump(artifact, path, compress=3)
    loaded = joblib.load(path)
    test_score = -loaded["model"].decision_function(_matrix(test, QR_FEATURES))
    predicted = test_score >= loaded["threshold"]
    truth = np.asarray([row["synthetic_behavior_class"] == "unusual_pattern" for row in test])
    expected_mask = ~truth
    robust_validation, center, scale = _robust_scores(expected_train, expected_validation)
    robust_threshold = float(np.quantile(robust_validation, 0.90))
    robust_test, _, _ = _robust_scores(expected_train, test)
    robust_alert = robust_test >= robust_threshold
    no_alert = np.zeros(len(test), dtype=bool)

    def metrics(alert):
        return {
            "precision": float(precision_score(truth, alert, zero_division=0)),
            "recall": float(recall_score(truth, alert, zero_division=0)),
            "false_positive_rate": float(np.mean(alert[expected_mask])) if expected_mask.any() else None,
            "alert_rate": float(np.mean(alert)),
        }

    scenarios = {}
    for scenario in sorted({row["scenario"] for row in test}):
        mask = np.asarray([row["scenario"] == scenario for row in test])
        scenarios[scenario] = {"count": int(mask.sum()), "is_synthetic_unusual_class": bool(truth[mask][0]),
                              "is_fraud_label": False, "isolation_alert_rate": float(np.mean(predicted[mask]))}
    return {
        "seed": seed,
        "partitions": _partition_info((train, validation, test), "sample_id"),
        "synthetic_actor_group_overlap": False,
        "observation_window_minutes": 30,
        "as_of_contract": "window_end; features use attempts in [window_start, window_end] only",
        "models": {
            "IsolationForest": {**metrics(predicted), "threshold": loaded["threshold"],
                                "threshold_selected_on_validation": True,
                                "artifact_reloaded_before_scoring": True},
            "robust_mad_rule": {**metrics(robust_alert), "threshold": robust_threshold,
                                "threshold_selected_on_validation": True},
            "no_alerts_baseline": metrics(no_alert),
        },
        "scenario_metrics": scenarios,
        "label_warning": "Synthetic expected/unusual behavior classes are not fraud outcomes.",
    }, {"IsolationForest": {"file": path.name, "sha256": _sha256(path)}}


def _silhouette(matrix, labels):
    return float(silhouette_score(matrix, labels)) if len(set(labels)) > 1 else -1.0


def _insight_track(rows, output, seed, track):
    train, validation, test = _chronological_split(rows, "event_id", "event_at")
    if track == "pre_event":
        numeric, categorical = INS_PRE_NUMERIC, INS_PRE_CATEGORICAL
        key = "features_pre_event"
    else:
        numeric, categorical = INS_RETRO_NUMERIC, INS_PRE_CATEGORICAL
        key = "features_retrospective"
    feature_rows = [{"features": row[key]} for row in rows]
    train_features = [row[key] for row in train]
    val_features = [row[key] for row in validation]
    test_features = [row[key] for row in test]
    preprocessor = _structured_preprocessor(numeric, categorical)
    x_train = preprocessor.fit_transform(_feature_frame([{"features": x} for x in train_features], numeric, categorical))
    x_validation = preprocessor.transform(_feature_frame([{"features": x} for x in val_features], numeric, categorical))
    x_test = preprocessor.transform(_feature_frame([{"features": x} for x in test_features], numeric, categorical))
    candidate_scores = {}
    candidates = {}
    for k in (2, 3, 4, 5):
        model = KMeans(n_clusters=k, n_init=30, random_state=42).fit(x_train)
        labels = model.predict(x_validation)
        candidate_scores[k] = _silhouette(x_validation, labels)
        candidates[k] = model
    chosen_k = max(candidate_scores, key=candidate_scores.get)
    selected = candidates[chosen_k]
    baseline = candidates.get(3) or KMeans(n_clusters=3, n_init=30, random_state=42).fit(x_train)
    truth = [row["latent_profile"] for row in test]
    selected_labels = selected.predict(x_test)
    baseline_labels = baseline.predict(x_test)

    def stability(k):
        labels = [KMeans(n_clusters=k, n_init=30, random_state=random_state).fit(x_train).labels_
                  for random_state in (11, 23, 37, 53, 71)]
        return float(np.mean([adjusted_rand_score(labels[0], other) for other in labels[1:]]))

    artifact = {
        "preprocessor": preprocessor, "clusterer": selected,
        "features_numeric": numeric, "features_categorical": categorical,
        "scenario": track, "selected_k_on_validation": chosen_k,
        "baseline_k_fixed": 3, "synthetic_only": True,
    }
    path = output / f"organizer_insights-{track}-seed-{seed}.joblib"
    joblib.dump(artifact, path, compress=3)
    loaded = joblib.load(path)
    loaded_test = loaded["preprocessor"].transform(
        _feature_frame([{"features": x} for x in test_features], numeric, categorical)
    )
    exact_labels = loaded["clusterer"].predict(loaded_test)
    assert np.array_equal(exact_labels, selected_labels)
    metrics = {
        "selected_k": chosen_k,
        "validation_silhouette_by_k": {str(k): float(v) for k, v in candidate_scores.items()},
        "selected_test_silhouette": _silhouette(loaded_test, exact_labels),
        "fixed_k3_test_silhouette": _silhouette(x_test, baseline_labels),
        "selected_test_ari": float(adjusted_rand_score(truth, exact_labels)),
        "fixed_k3_test_ari": float(adjusted_rand_score(truth, baseline_labels)),
        "selected_test_nmi": float(normalized_mutual_info_score(truth, exact_labels)),
        "fixed_k3_test_nmi": float(normalized_mutual_info_score(truth, baseline_labels)),
        "selected_stability_ari": stability(chosen_k),
        "fixed_k3_stability_ari": stability(3),
        "test_cluster_sizes": {str(k): int(v) for k, v in Counter(exact_labels.tolist()).items()},
        "test_rows": len(test), "artifact_reloaded_before_scoring": True,
        "post_event_features_used": track == "retrospective",
        "latent_profiles_are_synthetic_only": True,
    }
    return metrics, {"file": path.name, "sha256": _sha256(path)}, _partition_info((train, validation, test), "event_id")


def _insights_run(rows, output, seed):
    tracks, artifacts = {}, {}
    for track in ("pre_event", "retrospective"):
        metrics, artifact, partitions = _insight_track(rows, output, seed, track)
        metrics["partitions"] = partitions
        tracks[track] = metrics
        artifacts[track] = artifact
    return {"seed": seed, "tracks": tracks,
            "baseline_definition": "KMeans(k=3 fixed), fitted on train and scored on the exact same test partition."}, artifacts


def _aggregate(values):
    values = [float(value) for value in values]
    return {
        "per_seed": values,
        "mean": statistics.fmean(values),
        "std_population": statistics.pstdev(values),
        "std_sample": statistics.stdev(values) if len(values) > 1 else 0.0,
    }


def _aggregate_runs(model_name, runs):
    aggregate = {}
    if model_name == "attendance":
        for protocol in ("temporal_future_events", "cold_start_unseen_citizens"):
            for metric in ("brier", "baseline_brier", "log_loss", "roc_auc", "pr_auc", "precision", "recall", "threshold"):
                aggregate[f"{protocol}.{metric}"] = _aggregate([run["protocols"][protocol][metric] for run in runs])
            aggregate[f"{protocol}.ece"] = _aggregate([
                run["protocols"][protocol]["calibration"]["expected_calibration_error"] for run in runs
            ])
    elif model_name == "capacity":
        for estimator in ("PoissonRegressor", "RandomForestRegressor"):
            for metric in ("validation_mae", "test_mae", "test_rmse", "baseline_train_validation_mean_mae"):
                aggregate[f"{estimator}.{metric}"] = _aggregate([run["models"][estimator][metric] for run in runs])
    elif model_name == "qr_security":
        for estimator in ("IsolationForest", "robust_mad_rule", "no_alerts_baseline"):
            for metric in ("precision", "recall", "false_positive_rate", "alert_rate"):
                aggregate[f"{estimator}.{metric}"] = _aggregate([run["models"][estimator][metric] for run in runs])
    else:
        for track in ("pre_event", "retrospective"):
            for metric in (
                "selected_test_silhouette", "fixed_k3_test_silhouette",
                "selected_test_ari", "fixed_k3_test_ari",
                "selected_test_nmi", "fixed_k3_test_nmi",
                "selected_stability_ari", "fixed_k3_stability_ari",
            ):
                aggregate[f"{track}.{metric}"] = _aggregate([run["tracks"][track][metric] for run in runs])
    return aggregate


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _source_hashes(extra_sources=()):
    backend = Path(__file__).resolve().parents[5]
    paths = [
        Path(__file__).resolve(),
        Path(__file__).with_name("experiment.py").resolve(),
        backend / "api" / "management" / "commands" / "run_smart_participation_phase2_2.py",
        backend / "api" / "tests" / "test_smart_participation_phase2_2.py",
        backend / "requirements.txt",
        *[Path(source).resolve() for source in extra_sources],
    ]
    unique = {}
    for path in paths:
        if path.is_file():
            relative = str(path.relative_to(backend)) if path.is_relative_to(backend) else str(path)
            unique[relative] = _sha256(path)
    return unique


def _write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")


def run_phase22(root, run_id, seeds=SEEDS, extra_sources=()):
    """Execute a new synthetic-only run without touching earlier experiment paths."""
    if not re.fullmatch(r"run-[A-Za-z0-9_-]+", run_id):
        raise ValueError("run_id must be a simple run-* directory name.")
    root = Path(root).resolve()
    output = root / "experimental" / "synthetic" / "phase2_2" / run_id
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True, exist_ok=False)
    sources = _source_hashes(extra_sources)
    file_hashes, volumes = {}, {}
    results = {name: [] for name in ("attendance", "capacity", "qr_security", "organizer_insights")}
    artifacts = {name: [] for name in results}
    try:
        for seed in seeds:
            data = generate(seed)
            for model_name, rows in data.items():
                dataset_path = output / f"{model_name}-seed-{seed}.jsonl"
                dataset_path.write_bytes(_json_lines(rows))
                file_hashes[dataset_path.name] = _sha256(dataset_path)
                volumes[f"{model_name}-seed-{seed}"] = len(rows)

                if model_name == "attendance":
                    run, written = _attendance_run(rows, output, seed)
                    results[model_name].append(run)
                    for protocol, item in written.items():
                        artifacts[model_name].append({"seed": seed, "protocol": protocol, **item})
                        file_hashes[item["file"]] = item["sha256"]
                elif model_name == "capacity":
                    run, written = _capacity_run(rows, output, seed)
                    results[model_name].append(run)
                    for estimator, item in written.items():
                        artifacts[model_name].append({"seed": seed, "estimator": estimator, **item})
                        file_hashes[item["file"]] = item["sha256"]
                elif model_name == "qr_security":
                    run, written = _qr_run(rows, output, seed)
                    results[model_name].append(run)
                    for estimator, item in written.items():
                        artifacts[model_name].append({"seed": seed, "estimator": estimator, **item})
                        file_hashes[item["file"]] = item["sha256"]
                else:
                    run, written = _insights_run(rows, output, seed)
                    results[model_name].append(run)
                    for track, item in written.items():
                        artifacts[model_name].append({"seed": seed, "track": track, **item})
                        file_hashes[item["file"]] = item["sha256"]

        aggregate = {name: _aggregate_runs(name, runs) for name, runs in results.items()}
        model_manifests = output / "manifests"
        model_manifests.mkdir()
        for name in results:
            _write_json(model_manifests / f"{name}.json", {
                "experiment_id": run_id, "origin": "synthetic", "model": name,
                "generator_version": GENERATOR_VERSION, "seeds": list(seeds),
                "runs": results[name], "aggregate": aggregate[name],
                "artifacts": artifacts[name], "activation_allowed": False,
            })
            path = model_manifests / f"{name}.json"
            file_hashes[str(path.relative_to(output))] = _sha256(path)

        config = {
            "generator": {
                "shared_cities": list(CITIES),
                "shared_campaign_categories": list(CATEGORIES),
                "attendance": {
                    "events": 120, "event_start_utc": "2023-01-01T10:00:00Z",
                    "event_interval_days": 7, "event_hour_jitter_hours": [0, 4],
                    "citizens": 240, "cohorts": {"train": 144, "validation": 48, "test": 48},
                    "participants_per_event": {"train": 12, "validation": 4, "test": 4},
                    "capacity_integer_range_inclusive": [30, 180],
                    "request_delay_days_integer_range_inclusive": [1, 60],
                    "unknown_label_probability": 0.10,
                    "probability_logit": "-0.30 + 0.028*prior - 0.020*delay - 0.020*max(0,hour-17) + weekday_effect + Normal(0,0.28)",
                    "weekday_effect": {"weekday": 0.10, "weekend": -0.10},
                    "has_campaign_probability": 0.60,
                    "cold_start_prior_feature": 0,
                    "pre_event_prediction_lead_days": 1,
                },
                "capacity": {
                    "events": 120, "event_start_utc": "2023-01-01T10:00:00Z",
                    "event_interval_days": 7, "event_hour_jitter_hours": [0, 4],
                    "capacity_choices": [20, 40, 80, 150, 250, 350],
                    "accepted_snapshot_sampling": "Uniform integer from 0 to event capacity, inclusive",
                    "registration_close_lead_days_integer_range_inclusive": [5, 14],
                    "city_attendance_rate_centers": {"Tunis": 0.48, "Sfax": 0.43,
                        "Sousse": 0.46, "Bizerte": 0.40, "Nabeul": 0.42},
                    "attendance_rate_noise_std": 0.16,
                    "attendance_rate_clamp": [0.08, 0.92],
                    "presence_count_noise_std": "max(1, accepted_at_close*0.06)",
                    "has_campaign_probability": 0.60,
                    "target_cap": "min(accepted_at_close, max(0, rounded noisy verified-presence count))",
                },
                "qr_security": {
                    "actors": 100, "observations_per_actor": 6,
                    "cohort_actor_ranges": {"train": [0, 59], "validation": [60, 79], "test": [80, 99]},
                    "cohort_first_day_of_2024": {"train": 1, "validation": 61, "test": 81},
                    "window_minutes": 30,
                    "scenario_names": ["ordinary", "read_retry", "technical_repeat", "unusual_pattern", "overlap_pattern"],
                    "scenario_weights": [0.45, 0.18, 0.17, 0.12, 0.08],
                    "attempt_failure_active_minute_centers": {
                        "ordinary": [4, 0, 45], "read_retry": [6, 2, 30],
                        "technical_repeat": [11, 4, 18], "unusual_pattern": [20, 12, 7],
                        "overlap_pattern": [14, 7, 12]},
                    "attempt_noise_std": "max(1.5, typical_attempts*0.3)",
                    "failure_and_repeat_noise_std": 1.5,
                    "failure_count_clamp": "integer in [0, attempts]",
                    "repeat_center": "max(0.5, typical_failed*0.75)",
                    "repeat_count_clamp": "integer in [0, attempts]",
                    "distinct_targets_integer_range_inclusive": [1, 3],
                    "attempts_minimum": 1,
                    "distinct_fingerprint_minimum": 1,
                    "active_minutes_minimum": 1,
                    "active_minutes_noise_std": 4,
                    "has_event_target_probability": 0.75,
                    "threshold_quantile": 0.90,
                    "scenario_labels_are_fraud_labels": False,
                },
                "organizer_insights": {
                    "events": 300, "event_start_utc": "2023-01-01T10:00:00Z",
                    "event_interval_days": 5, "event_hour_bounds": [7, 21],
                    "profiles": {
                        "small_local": [30, 0.30, 9, 0.30],
                        "community": [90, 0.52, 14, 0.55],
                        "large_city": [190, 0.70, 18, 0.78]},
                    "capacity_noise_fraction": 0.18,
                    "event_hour_noise_std": 2.0,
                    "capacity_minimum": 10,
                    "accepted_count_noise_fraction": 0.10,
                    "accepted_count_clamp": "integer in [0, generated capacity]",
                    "participation_rate_noise_std": 0.12,
                    "participation_rate_clamp": [0.02, 0.98],
                    "campaign_probability_by_profile": {"small_local": 0.30,
                        "community": 0.55, "large_city": 0.78},
                    "categories_sampled_independently_of_profile": list(CATEGORIES),
                    "cities": list(CITIES),
                    "pre_event_excludes": ["accepted_real", "participation_rate"],
                    "retrospective_includes": ["accepted_real", "participation_rate"],
                },
            },
            "attendance": {"events": 120, "citizens": 240, "participants_per_event": 20,
                           "cohort_sizes": {"train": 144, "validation": 48, "test": 48},
                           "unknown_label_rate": 0.10, "cold_start_train_events": 72,
                           "cold_start_validation_events": 24, "cold_start_test_events": 24,
                           "features": {"numeric": ATT_NUMERIC, "categorical": ATT_CATEGORICAL}},
            "capacity": {"events": 120, "prediction_time": "registration close, strictly before event",
                         "target": "verified_presence_count", "features": {"numeric": CAP_NUMERIC,
                         "categorical": CAP_CATEGORICAL}},
            "qr_security": {"actors": 100, "observations_per_actor": 6,
                            "window_minutes": 30, "threshold_quantile": 0.90,
                            "features": QR_FEATURES,
                            "scenario_labels": "synthetic expected/unusual behavior, not fraud"},
            "organizer_insights": {"events": 300, "candidate_k": [2, 3, 4, 5],
                                   "baseline": "KMeans k=3 fixed",
                                   "pre_event_features": {"numeric": INS_PRE_NUMERIC,
                                                          "categorical": INS_PRE_CATEGORICAL},
                                   "retrospective_features": {"numeric": INS_RETRO_NUMERIC,
                                                               "categorical": INS_PRE_CATEGORICAL}},
            "model_hyperparameters": {
                "attendance": {"class": "LogisticRegression", "max_iter": 1200, "C": 1.0,
                               "solver": "lbfgs", "random_state": 42,
                               "threshold_candidates": [0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70],
                               "threshold_metric": "validation F1"},
                "capacity": {"PoissonRegressor": {"alpha": 2.0, "max_iter": 1200},
                             "RandomForestRegressor": {"n_estimators": 180, "min_samples_leaf": 4,
                                                       "random_state": 42}},
                "qr_security": {"IsolationForest": {"n_estimators": 250, "contamination": "auto",
                                                     "random_state": 42},
                                "threshold": "validation expected/technical q90",
                                "robust_baseline": "median/MAD feature score, validation expected/technical q90"},
                "organizer_insights": {"KMeans": {"n_init": 30, "random_state": 42},
                                       "stability_random_states": [11, 23, 37, 53, 71]},
            },
            "preprocessing": {
                "numeric": "median imputation then StandardScaler for Attendance, Capacity and Organizer; QR raw numeric matrix",
                "categorical": "most_frequent imputation then OneHotEncoder(handle_unknown='ignore')",
                "feature_order": "explicit numeric list followed by explicit categorical list",
            },
            "split_fractions": {"temporal_event_group": [0.60, 0.20, 0.20]},
        }
        report = {
            "experiment_id": run_id, "origin": "synthetic", "generator_version": GENERATOR_VERSION,
            "seeds": list(seeds), "activation_allowed": False,
            "volumes": volumes, "results": {
                name: {"runs": results[name], "aggregate": aggregate[name], "artifacts": artifacts[name]}
                for name in results
            },
            "prediction_protocols": PREDICTION_PROTOCOLS,
            "limitations": [
                "All datasets and labels are synthetic and do not establish real-world performance.",
                "QR labels describe generated behavior patterns, not fraud.",
                "Capacity target is verified presence count, not confirmed physical attendance.",
                "Organizer retrospective track is post-event analysis only.",
            ],
        }
        report_path = output / "aggregate_report.json"
        _write_json(report_path, report)
        file_hashes[report_path.name] = _sha256(report_path)
        manifest = {
            **report,
            "parameters": config,
            "runtime": {"python": platform.python_version(), "numpy": np.__version__,
                        "scikit_learn": sklearn.__version__, "joblib": joblib.__version__},
            "source_sha256": sources,
            "file_sha256": file_hashes,
            "split_definitions": {
                "temporal": "chronological 60/20/20 by event/group; unknown Attendance labels excluded, not recoded",
                "attendance_cold_start": "first 72 events/train citizens; next 24/validation citizens; last 24/test citizens; both event and citizen groups disjoint",
                "qr": "disjoint synthetic actor cohorts, with strictly increasing observation dates; 30-minute windows",
            },
            "artifact_evaluation_contract": "Metrics are calculated after joblib serialization and reload from the exact artifact listed for that run.",
            "baseline_definitions": {
                "attendance": "constant training prevalence; threshold selected on validation F1 and persisted",
                "capacity": "mean target over train+validation; both candidate artifacts evaluated on the same test partition",
                "qr_security": "no-alert baseline and median/MAD robust-score baseline; thresholds from validation only",
                "organizer_insights": "KMeans k=3 fixed, trained on train and scored on the same test as validation-selected k",
            },
            "detached_manifest_digest": "manifest.sha256",
        }
        root_manifest = output / "manifest.json"
        _write_json(root_manifest, manifest)
        digest = _sha256(root_manifest)
        (output / "manifest.sha256").write_text(f"{digest}  manifest.json\n", encoding="ascii")
        return output, manifest
    except Exception:
        # Preserve any partial output for audit; never delete or overwrite.
        raise
