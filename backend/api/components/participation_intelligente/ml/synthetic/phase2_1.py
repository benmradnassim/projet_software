"""Phase 2.1 synthetic-only model improvement and multi-seed evaluation.

This module is deliberately independent from Django ORM and production model
loading. Its outputs are experimental artifacts and cannot be activated by the
application.
"""

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import random

import joblib
import numpy as np
from sklearn.cluster import KMeans
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    IsolationForest,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LogisticRegression, PoissonRegressor
from sklearn.metrics import (
    adjusted_rand_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    log_loss,
    mean_absolute_error,
    mean_squared_error,
    normalized_mutual_info_score,
    precision_score,
    recall_score,
    roc_auc_score,
    silhouette_score,
)
from sklearn.neighbors import LocalOutlierFactor

from .experiment import (
    ATT_CATEGORICAL,
    ATT_NUMERIC,
    CAP_NUMERIC,
    QR_FEATURES,
    _feature_frame,
    _structured_preprocessor,
    _temporal_split,
)

GENERATOR_VERSION = "2.1.1"
SEEDS = (20270101, 20270102, 20270103, 20270104, 20270105)
INS_NUMERIC_PHASE21 = [
    "weekday", "month", "hour", "capacity", "accepted_real",
    "participation_rate", "has_campaign",
]
INS_CATEGORICAL_PHASE21 = ["city", "category"]


def _iso(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _matrix(rows, keys):
    """Return an explicit dense numeric 2D matrix for QR estimators."""
    return np.asarray([[row["features"].get(key, np.nan) for key in keys]
                       for row in rows], dtype=float).reshape((len(rows), len(keys)))


def _dense(values):
    """Convert ColumnTransformer output to the dense input expected by HGB."""
    return values.toarray() if hasattr(values, "toarray") else np.asarray(values)


def generate(seed):
    """Generate four independent, reproducible datasets without personal data."""
    rng = random.Random(seed)
    attendance, capacity, qr_security, organizer_insights = [], [], [], []
    start = datetime(2022, 1, 1, tzinfo=timezone.utc)
    cities = ("Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul")
    categories = ("education", "environment", "solidarity", "health")
    profiles = (
        ("local_small", 25, 0.32, 9, 0.34),
        ("community_medium", 75, 0.52, 14, 0.58),
        ("city_large", 170, 0.66, 18, 0.78),
    )
    history = [0] * 20

    for event_index in range(120):
        event_at = start + timedelta(days=event_index * 8, hours=rng.randrange(8, 20))
        city, category, event_capacity = rng.choice(cities), rng.choice(categories), rng.randint(20, 180)
        for person_index in range(20):
            delay = rng.randint(1, 60)
            prior = history[person_index]
            logit = (-0.45 + 0.035 * prior - 0.018 * delay
                     - 0.025 * max(0, event_at.hour - 17)
                     + (0.12 if event_at.weekday() < 5 else -0.12)
                     + rng.gauss(0, 0.3))
            probability = 1 / (1 + math.exp(-logit))
            unknown = rng.random() < 0.10
            label = None if unknown else int(rng.random() < probability)
            if label == 1:
                history[person_index] += 1
            attendance.append({
                "sample_id": f"a{event_index:04d}-{person_index:03d}",
                "event_group": f"a-event-{event_index:04d}",
                "event_at": _iso(event_at),
                "label": label,
                "features": {
                    "event_weekday": event_at.weekday(), "event_month": event_at.month,
                    "event_hour": event_at.hour, "event_capacity": event_capacity,
                    "event_city": city, "campaign_category": category,
                    "has_campaign": int(rng.random() < 0.6),
                    "days_from_request_to_event": float(delay),
                    "prior_verified_attendances": prior,
                },
                "synthetic": True,
            })

        event_capacity = rng.choice((10, 20, 50, 100, 200, 350))
        scenario = rng.choices(
            ("zero", "low", "mid", "high", "near_capacity"),
            (0.12, 0.20, 0.30, 0.25, 0.13),
        )[0]
        accepted = rng.randint(0, event_capacity)
        expected_rate = {"zero": 0.0, "low": 0.12, "mid": 0.38,
                         "high": 0.68, "near_capacity": 0.90}[scenario]
        present = min(accepted, max(0, round(
            accepted * expected_rate + rng.gauss(0, max(1, accepted * 0.08))
        )))
        capacity.append({
            "event_group": f"c-event-{event_index:04d}", "event_at": _iso(event_at),
            "scenario": scenario,
            "features": {
                "weekday": event_at.weekday(), "month": event_at.month,
                "hour": event_at.hour, "capacity": event_capacity,
                "accepted_at_close": accepted, "city": rng.choice(cities),
                "has_campaign": int(rng.random() < 0.6),
            },
            "target": present, "synthetic": True,
        })

    qr_scenarios = {
        "normal": (4, 0, 45), "read_retry": (6, 1, 30),
        "technical_repeat": (12, 3, 12), "unusual": (22, 13, 5),
        "overlap": (9, 4, 20),
    }
    for group_index in range(600):
        scenario = rng.choices(
            tuple(qr_scenarios), (0.55, 0.15, 0.12, 0.10, 0.08)
        )[0]
        typical_attempts, typical_failed, typical_minutes = qr_scenarios[scenario]
        attempts = max(1, round(rng.gauss(typical_attempts, max(2, typical_attempts * 0.35))))
        failed = min(attempts, max(0, round(rng.gauss(typical_failed, 2))))
        repeated = min(attempts, max(0, round(rng.gauss(typical_failed * 0.7, 2))))
        qr_security.append({
            "sample_id": f"q{group_index:05d}",
            "group_date": (datetime(2023, 1, 1, tzinfo=timezone.utc)
                           + timedelta(days=group_index)).date().isoformat(),
            "scenario": scenario,
            "features": {
                "attempts": attempts, "failed_attempts": failed,
                "successes": attempts - failed,
                "distinct_qr_fingerprints": max(1, attempts - repeated),
                "repeated_fingerprint_attempts": repeated,
                "distinct_targets": rng.randint(1, 3),
                "active_minutes": max(1, round(rng.gauss(typical_minutes, 5))),
                "has_event_target": int(rng.random() < 0.75),
            },
            "synthetic": True,
        })

    for event_index in range(300):
        profile_index = rng.randrange(len(profiles))
        profile_name, typical_capacity, fill_rate, typical_hour, campaign_rate = profiles[profile_index]
        event_at = start + timedelta(
            days=event_index * 5,
            hours=max(7, min(21, round(rng.gauss(typical_hour, 1.8)))),
        )
        event_capacity = max(8, round(rng.gauss(typical_capacity, typical_capacity * 0.16)))
        accepted = max(0, min(event_capacity, round(
            rng.gauss(event_capacity * fill_rate, event_capacity * 0.10)
        )))
        attendance_rate = max(0.05, min(0.95, fill_rate + rng.gauss(0, 0.09)))
        # Category is not a proxy label: it is independently sampled so the
        # clusterer cannot recover latent profiles from a copied label field.
        organizer_insights.append({
            "event_id": f"i{event_index:04d}", "event_at": _iso(event_at),
            "latent_profile": profile_name,
            "features": {
                "weekday": event_at.weekday(), "month": event_at.month,
                "hour": event_at.hour, "capacity": event_capacity,
                "accepted_real": accepted, "participation_rate": attendance_rate,
                "category": rng.choice(categories),
                "has_campaign": int(rng.random() < campaign_rate),
                "city": rng.choice(cities),
            },
            "synthetic": True,
        })

    return {
        "attendance": attendance,
        "capacity": capacity,
        "qr_security": qr_security,
        "organizer_insights": organizer_insights,
    }


def _split(rows, group_key, date_key):
    train, validation, test = _temporal_split(rows, group_key, date_key)
    group_sets = [
        {row[group_key] for row in part} for part in (train, validation, test)
    ]
    if any(group_sets[i] & group_sets[j]
           for i in range(3) for j in range(i + 1, 3)):
        raise AssertionError("Fuite détectée entre groupes temporels.")
    return train, validation, test


def _binary_f1(y_true, predictions):
    precision = precision_score(y_true, predictions, zero_division=0)
    recall = recall_score(y_true, predictions, zero_division=0)
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _metrics_attendance(rows):
    known = [row for row in rows if row["label"] in (0, 1)]
    train, validation, test = _split(known, "event_group", "event_at")
    for part in (train, validation, test):
        if len({row["label"] for row in part}) < 2:
            raise ValueError("Attendance: chaque partition doit contenir les deux classes.")
    y_train = np.asarray([row["label"] for row in train])
    y_val = np.asarray([row["label"] for row in validation])
    y_test = np.asarray([row["label"] for row in test])
    models = (
        ("LogisticRegression", LogisticRegression(max_iter=1000, random_state=42)),
        ("RandomForestClassifier", RandomForestClassifier(
            n_estimators=160, min_samples_leaf=4, max_features="sqrt", random_state=42
        )),
        ("HistGradientBoostingClassifier", HistGradientBoostingClassifier(
            max_iter=100, max_leaf_nodes=15, l2_regularization=2, random_state=42
        )),
    )
    result = {}
    for name, estimator in models:
        preprocessor = _structured_preprocessor(ATT_NUMERIC, ATT_CATEGORICAL)
        x_train = _dense(preprocessor.fit_transform(
            _feature_frame(train, ATT_NUMERIC, ATT_CATEGORICAL)
        ))
        x_validation = _dense(preprocessor.transform(
            _feature_frame(validation, ATT_NUMERIC, ATT_CATEGORICAL)
        ))
        x_test = _dense(preprocessor.transform(
            _feature_frame(test, ATT_NUMERIC, ATT_CATEGORICAL)
        ))
        estimator.fit(x_train, y_train)
        validation_probability = estimator.predict_proba(x_validation)[:, 1]
        thresholds = (0.30, 0.40, 0.50, 0.60, 0.70)
        threshold = max(thresholds, key=lambda value: _binary_f1(
            y_val, (validation_probability >= value).astype(int)
        ))
        probability = estimator.predict_proba(x_test)[:, 1]
        predictions = (probability >= threshold).astype(int)
        baseline_rate = float(y_train.mean())
        result[name] = {
            "brier": float(brier_score_loss(y_test, probability)),
            "baseline_brier": float(brier_score_loss(
                y_test, np.full(len(y_test), baseline_rate)
            )),
            "log_loss": float(log_loss(y_test, probability, labels=[0, 1])),
            "precision": float(precision_score(y_test, predictions, zero_division=0)),
            "recall": float(recall_score(y_test, predictions, zero_division=0)),
            "roc_auc": float(roc_auc_score(y_test, probability)),
            "pr_auc": float(average_precision_score(y_test, probability)),
            "threshold_selected_validation_f1": threshold,
            "baseline_rate_train": baseline_rate,
        }
    return {
        "models": result,
        "partitions": _partition_counts(train, validation, test, "event_group"),
        "unknown_labels_excluded": len(rows) - len(known),
        "features": {"numeric": ATT_NUMERIC, "categorical": ATT_CATEGORICAL},
    }


def _metrics_capacity(rows):
    train, validation, test = _split(rows, "event_group", "event_at")
    categorical = ["city"]
    y_train = np.asarray([row["target"] for row in train])
    y_validation = np.asarray([row["target"] for row in validation])
    y_test = np.asarray([row["target"] for row in test])
    candidates = (
        ("PoissonRegressor", PoissonRegressor(alpha=2, max_iter=1000)),
        ("RandomForestRegressor", RandomForestRegressor(
            n_estimators=180, min_samples_leaf=4, random_state=42
        )),
    )
    result = {}
    for name, estimator in candidates:
        preprocessor = _structured_preprocessor(CAP_NUMERIC, categorical)
        x_train = _dense(preprocessor.fit_transform(_feature_frame(train, CAP_NUMERIC, categorical)))
        x_validation = _dense(preprocessor.transform(_feature_frame(validation, CAP_NUMERIC, categorical)))
        x_test = _dense(preprocessor.transform(_feature_frame(test, CAP_NUMERIC, categorical)))
        estimator.fit(x_train, y_train)
        validation_prediction = np.maximum(0, estimator.predict(x_validation))
        prediction = np.maximum(0, estimator.predict(x_test))
        baseline = float(y_train.mean())
        slices = {
            "zero_presence": y_test == 0,
            "low_presence_ratio": np.asarray([
                row["target"] > 0 and row["target"] / max(1, row["features"]["capacity"]) < 0.30
                for row in test
            ]),
            "high_presence_ratio": np.asarray([
                row["target"] / max(1, row["features"]["capacity"]) >= 0.65
                for row in test
            ]),
        }
        result[name] = {
            "mae": float(mean_absolute_error(y_test, prediction)),
            "rmse": float(mean_squared_error(y_test, prediction) ** 0.5),
            "baseline_train_mean_mae": float(mean_absolute_error(
                y_test, np.full(len(y_test), baseline)
            )),
            "validation_mae": float(mean_absolute_error(y_validation, validation_prediction)),
            "error_by_test_slice": {
                key: (float(mean_absolute_error(y_test[mask], prediction[mask])) if mask.any() else None)
                for key, mask in slices.items()
            },
            "zero_test_count": int(slices["zero_presence"].sum()),
        }
    return {
        "models": result,
        "partitions": _partition_counts(train, validation, test, "event_group"),
        "features": {"numeric": CAP_NUMERIC, "categorical": categorical},
        "target": "synthetic_verified_presence_count",
    }


def _metrics_qr(rows):
    train, validation, test = _split(rows, "sample_id", "group_date")
    unusual = {"unusual", "overlap"}
    y_validation = np.asarray([row["scenario"] in unusual for row in validation])
    y_test = np.asarray([row["scenario"] in unusual for row in test])
    train_matrix, validation_matrix, test_matrix = (
        _matrix(part, QR_FEATURES) for part in (train, validation, test)
    )
    result = {}
    for name, estimator in (
        ("IsolationForest", IsolationForest(
            n_estimators=250, contamination="auto", random_state=42
        )),
        ("LocalOutlierFactor_novelty", LocalOutlierFactor(
            n_neighbors=min(25, len(train) - 1), novelty=True, contamination="auto"
        )),
    ):
        estimator.fit(train_matrix)
        validation_score = -estimator.decision_function(validation_matrix)
        normal_scores = validation_score[~y_validation]
        threshold = float(np.quantile(normal_scores, 0.90))
        score = -estimator.decision_function(test_matrix)
        prediction = score >= threshold
        tn, fp, fn, tp = confusion_matrix(y_test, prediction, labels=[False, True]).ravel()
        ordinary = ~y_test
        result[name] = {
            "threshold_validation_normal_q90": threshold,
            "precision": float(precision_score(y_test, prediction, zero_division=0)),
            "recall": float(recall_score(y_test, prediction, zero_division=0)),
            "false_positive_rate": float(fp / (fp + tn)) if fp + tn else None,
            "alert_rate": float(np.mean(prediction)),
            "confusion_tn_fp_fn_tp": [int(tn), int(fp), int(fn), int(tp)],
            "scenario_alert_rates": {
                scenario: float(np.mean(prediction[[row["scenario"] == scenario for row in test]]))
                for scenario in sorted({row["scenario"] for row in test})
            },
            "ordinary_or_technical_fpr": (
                float(np.mean(prediction[ordinary])) if ordinary.any() else None
            ),
        }
    result["no_alerts_baseline"] = {
        "precision": 0.0, "recall": 0.0, "false_positive_rate": 0.0, "alert_rate": 0.0,
    }
    return {
        "models": result,
        "partitions": _partition_counts(train, validation, test, "sample_id"),
        "features": QR_FEATURES,
        "scenario_labels_are_synthetic_not_fraud": True,
    }


def _metrics_insights(rows):
    train, validation, test = _split(rows, "event_id", "event_at")
    numeric, categorical = INS_NUMERIC_PHASE21, INS_CATEGORICAL_PHASE21
    preprocessor = _structured_preprocessor(numeric, categorical)
    x_train = _dense(preprocessor.fit_transform(_feature_frame(train, numeric, categorical)))
    x_validation = _dense(preprocessor.transform(_feature_frame(validation, numeric, categorical)))
    x_test = _dense(preprocessor.transform(_feature_frame(test, numeric, categorical)))
    candidates = []
    for clusters in (2, 3, 4, 5):
        if clusters >= len(train):
            continue
        model = KMeans(n_clusters=clusters, n_init=20, random_state=42).fit(x_train)
        labels = model.predict(x_validation)
        silhouette = (float(silhouette_score(x_validation, labels))
                      if len(set(labels)) > 1 else -1.0)
        candidates.append((silhouette, clusters))
    validation_silhouette, chosen = max(candidates)
    model = KMeans(n_clusters=chosen, n_init=30, random_state=42).fit(x_train)
    test_labels = model.predict(x_test)
    truth = [row["latent_profile"] for row in test]
    baseline_model = KMeans(n_clusters=3, n_init=30, random_state=42).fit(x_train)
    baseline_labels = baseline_model.predict(x_test)
    stability_models = [
        KMeans(n_clusters=chosen, n_init=30, random_state=seed).fit(x_train).labels_
        for seed in (3, 13, 23, 33, 43)
    ]
    stability = [adjusted_rand_score(stability_models[0], labels)
                 for labels in stability_models[1:]]
    counts = Counter(test_labels.tolist())
    return {
        "partitions": _partition_counts(train, validation, test, "event_id"),
        "features": {"numeric": numeric, "categorical": categorical},
        "chosen_k_validation": chosen,
        "validation_silhouette_candidates": {
            str(clusters): score for score, clusters in candidates
        },
        "validation_silhouette": float(validation_silhouette),
        "test_silhouette": float(silhouette_score(x_test, test_labels)),
        "test_ari": float(adjusted_rand_score(truth, test_labels)),
        "test_nmi": float(normalized_mutual_info_score(truth, test_labels)),
        "baseline_fixed_k3": {
            "test_silhouette": float(silhouette_score(x_test, baseline_labels)),
            "test_ari": float(adjusted_rand_score(truth, baseline_labels)),
            "test_nmi": float(normalized_mutual_info_score(truth, baseline_labels)),
        },
        "stability_ari_mean": float(np.mean(stability)),
        "cluster_sizes": {str(key): int(value) for key, value in counts.items()},
        "cluster_size_min_max_ratio": float(min(counts.values()) / max(counts.values())),
        "latent_profiles_are_synthetic_only": True,
    }


def _partition_counts(train, validation, test, group_key):
    return {
        name: {"rows": len(part), "groups": len({row[group_key] for row in part})}
        for name, part in (("train", train), ("validation", validation), ("test", test))
    }


def _artifact(name, rows, result):
    """Fit each primary estimator on train+validation, never on test."""
    if name == "attendance":
        known = [row for row in rows if row["label"] in (0, 1)]
        train, validation, _ = _split(known, "event_group", "event_at")
        fit_rows = train + validation
        prep = _structured_preprocessor(ATT_NUMERIC, ATT_CATEGORICAL)
        matrix = _dense(prep.fit_transform(_feature_frame(fit_rows, ATT_NUMERIC, ATT_CATEGORICAL)))
        model = LogisticRegression(max_iter=1000, random_state=42).fit(
            matrix, [row["label"] for row in fit_rows]
        )
        return {"preprocessor": prep, "model": model,
                "features": {"numeric": ATT_NUMERIC, "categorical": ATT_CATEGORICAL}}
    if name == "capacity":
        train, validation, _ = _split(rows, "event_group", "event_at")
        fit_rows, categorical = train + validation, ["city"]
        prep = _structured_preprocessor(CAP_NUMERIC, categorical)
        matrix = _dense(prep.fit_transform(_feature_frame(fit_rows, CAP_NUMERIC, categorical)))
        model = PoissonRegressor(alpha=2, max_iter=1000).fit(
            matrix, [row["target"] for row in fit_rows]
        )
        return {"preprocessor": prep, "model": model,
                "features": {"numeric": CAP_NUMERIC, "categorical": categorical}}
    if name == "qr_security":
        train, validation, _ = _split(rows, "sample_id", "group_date")
        model = IsolationForest(n_estimators=250, contamination="auto", random_state=42)
        model.fit(_matrix(train, QR_FEATURES))
        threshold = result["models"]["IsolationForest"]["threshold_validation_normal_q90"]
        return {"model": model, "features": QR_FEATURES,
                "threshold_validation_normal_q90": threshold}
    train, validation, _ = _split(rows, "event_id", "event_at")
    numeric, categorical = INS_NUMERIC_PHASE21, INS_CATEGORICAL_PHASE21
    prep = _structured_preprocessor(numeric, categorical)
    matrix = _dense(prep.fit_transform(_feature_frame(train, numeric, categorical)))
    model = KMeans(n_clusters=result["chosen_k_validation"], n_init=30, random_state=42).fit(matrix)
    return {"preprocessor": prep, "clusterer": model,
            "features": {"numeric": numeric, "categorical": categorical}}


def _aggregate_metrics(name, runs):
    """Aggregate scalar test metrics, retaining the exact ordered seed values."""
    paths = {
        "attendance": [("models", model, metric) for model in (
            "LogisticRegression", "RandomForestClassifier", "HistGradientBoostingClassifier"
        ) for metric in ("brier", "baseline_brier", "log_loss", "precision", "recall", "roc_auc", "pr_auc")],
        "capacity": [("models", model, metric) for model in (
            "PoissonRegressor", "RandomForestRegressor"
        ) for metric in ("mae", "rmse", "baseline_train_mean_mae", "validation_mae")],
        "qr_security": [("models", model, metric) for model in (
            "IsolationForest", "LocalOutlierFactor_novelty", "no_alerts_baseline"
        ) for metric in ("precision", "recall", "false_positive_rate", "alert_rate")],
        "organizer_insights": [("", "", metric) for metric in (
            "validation_silhouette", "test_silhouette", "test_ari", "test_nmi", "stability_ari_mean"
        )] + [("baseline_fixed_k3", "", metric) for metric in (
            "test_silhouette", "test_ari", "test_nmi"
        )],
    }[name]
    aggregate = {}
    for section, model, metric in paths:
        values = []
        for run in runs:
            if name == "organizer_insights":
                value = (run.get(section, {}).get(metric) if section
                         else run.get(metric))
            else:
                value = run.get(section, {}).get(model, {}).get(metric)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                values.append(float(value))
        if values:
            key = (f"{model}.{metric}" if model else
                   f"{section}.{metric}" if section else metric)
            aggregate[key] = {
                "mean": float(np.mean(values)),
                "std_population": float(np.std(values)),
                "per_seed": values,
            }
    return aggregate


def run_phase21(root, run_id, seeds=SEEDS):
    """Run all model/seed experiments under experimental/synthetic/phase2_1."""
    root = Path(root).resolve()
    output = root / "experimental" / "synthetic" / "phase2_1" / run_id
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True, exist_ok=False)
    model_functions = {
        "attendance": _metrics_attendance,
        "capacity": _metrics_capacity,
        "qr_security": _metrics_qr,
        "organizer_insights": _metrics_insights,
    }
    metrics_by_model = {name: [] for name in model_functions}
    hashes, volumes, artifacts = {}, {}, {}
    try:
        for seed in seeds:
            datasets = generate(seed)
            for name, rows in datasets.items():
                payload = "".join(
                    json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
                    for row in rows
                ).encode("utf-8")
                dataset_path = output / f"{name}-seed-{seed}.jsonl"
                dataset_path.write_bytes(payload)
                hashes[dataset_path.name] = hashlib.sha256(payload).hexdigest()
                volumes[f"{name}-seed-{seed}"] = len(rows)
                result = model_functions[name](rows)
                metrics_by_model[name].append({"seed": seed, **result})
                artifact = _artifact(name, rows, result)
                artifact_path = output / f"{name}-seed-{seed}.joblib"
                joblib.dump(artifact, artifact_path, compress=3)
                hashes[artifact_path.name] = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
                artifacts.setdefault(name, []).append({
                    "seed": seed, "file": artifact_path.name,
                    "sha256": hashes[artifact_path.name],
                })

        results = {
            name: {"runs": runs, "aggregate": _aggregate_metrics(name, runs)}
            for name, runs in metrics_by_model.items()
        }
        manifests_dir = output / "manifests"
        manifests_dir.mkdir()
        for name, runs in metrics_by_model.items():
            model_manifest = {
                "experiment_id": run_id, "model": name, "origin": "synthetic",
                "generator_version": GENERATOR_VERSION, "seeds": list(seeds),
                "activation_allowed": False, "artifacts": artifacts[name],
                "runs": runs, "aggregate": results[name]["aggregate"],
            }
            model_path = manifests_dir / f"{name}.json"
            model_path.write_text(
                json.dumps(model_manifest, ensure_ascii=False, sort_keys=True, indent=2),
                encoding="utf-8",
            )
            hashes[str(model_path.relative_to(output))] = hashlib.sha256(model_path.read_bytes()).hexdigest()

        report = {
            "experiment_id": run_id, "origin": "synthetic", "generator_version": GENERATOR_VERSION,
            "seeds": list(seeds), "activation_allowed": False,
            "volumes": volumes, "results": results,
            "limitations": [
                "Toutes les lignes et étiquettes sont synthétiques.",
                "Ces résultats ne mesurent pas les performances sur les données réelles.",
                "Les scénarios QR inhabituels ne sont pas des labels de fraude.",
            ],
        }
        report_path = output / "aggregate_report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
        hashes[report_path.name] = hashlib.sha256(report_path.read_bytes()).hexdigest()
        manifest = {
            **report,
            "artifacts": artifacts,
            "files_sha256": hashes,
            "partition_protocol": "tri chronologique par événement/groupe; test séparé; transformations apprises sur train; artefacts finaux ajustés train+validation uniquement",
            "baseline_protocol": "Attendance et Capacity: moyenne du train; QR: aucune alerte; Organizer Insights: sélection de k sur silhouette validation",
        }
        (output / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
        )
        return output, manifest
    except Exception:
        # Preserve partial experimental outputs for inspection; never delete.
        raise
