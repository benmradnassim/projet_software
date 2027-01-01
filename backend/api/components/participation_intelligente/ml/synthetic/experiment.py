"""Train/evaluate experimental models using JSONL inputs only (no ORM imports)."""

from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import hashlib
import math

import joblib
import numpy as np
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, PoissonRegressor
from sklearn.metrics import (adjusted_mutual_info_score, adjusted_rand_score,
                             brier_score_loss, log_loss, mean_absolute_error,
                             mean_squared_error, normalized_mutual_info_score,
                             precision_score, recall_score, silhouette_score,
                             confusion_matrix)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


ATT_NUMERIC = ["event_weekday", "event_month", "event_hour", "event_capacity", "has_campaign",
               "days_from_request_to_event", "prior_verified_attendances"]
ATT_CATEGORICAL = ["event_city", "campaign_category"]
CAP_NUMERIC = ["weekday", "month", "hour", "capacity", "accepted_at_close", "has_campaign"]
INS_NUMERIC = ["weekday", "month", "hour", "capacity", "accepted_real", "has_campaign"]
QR_FEATURES = ["attempts", "failed_attempts", "successes", "distinct_qr_fingerprints",
               "repeated_fingerprint_attempts", "distinct_targets", "active_minutes", "has_event_target"]


def read_jsonl(path):
    with Path(path).open("r", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _temporal_split(rows, group_key, date_key, *, fractions=(0.6, 0.2, 0.2)):
    groups = {}
    for row in rows:
        groups.setdefault(row[group_key], row[date_key])
    ordered = sorted(groups, key=lambda group: (groups[group], str(group)))
    if len(ordered) < 5:
        raise ValueError("Au moins cinq groupes distincts sont requis pour train/validation/test temporels.")
    train_end = max(1, int(len(ordered) * fractions[0]))
    validation_end = max(train_end + 1, int(len(ordered) * (fractions[0] + fractions[1])))
    validation_end = min(validation_end, len(ordered) - 1)
    sets = (set(ordered[:train_end]), set(ordered[train_end:validation_end]), set(ordered[validation_end:]))
    if not all(sets) or any(sets[i] & sets[j] for i in range(3) for j in range(i + 1, 3)):
        raise ValueError("Partition temporelle vide ou groupes partagés.")
    return tuple([row for row in rows if row[group_key] in group_set] for group_set in sets)


def _structured_preprocessor(numeric, categorical):
    """Preprocessor over a stable numeric-then-categorical NumPy matrix."""
    numeric_indices = list(range(len(numeric)))
    categorical_indices = list(range(len(numeric), len(numeric) + len(categorical)))
    return ColumnTransformer([
        ("numeric", make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler()), numeric_indices),
        ("categorical", make_pipeline(SimpleImputer(strategy="most_frequent", keep_empty_features=True),
                                       OneHotEncoder(handle_unknown="ignore")), categorical_indices),
    ])


def _feature_frame(rows, numeric, categorical):
    """Build an explicit 2D object matrix: numeric columns, then categories.

    Only the supplied feature keys are read. Targets and metadata therefore
    cannot enter the model matrix by accident. Numeric nulls remain np.nan for
    SimpleImputer; categorical nulls become np.nan for most_frequent imputation.
    """
    columns = [*numeric, *categorical]
    values = np.empty((len(rows), len(columns)), dtype=object)
    for row_index, row in enumerate(rows):
        features = row["features"]
        for column_index, key in enumerate(numeric):
            value = features.get(key)
            if value is None:
                values[row_index, column_index] = np.nan
            else:
                try:
                    values[row_index, column_index] = float(value)
                except (TypeError, ValueError) as error:
                    raise ValueError(f"La caractéristique numérique {key!r} n'est pas numérique.") from error
        for offset, key in enumerate(categorical, start=len(numeric)):
            value = features.get(key)
            values[row_index, offset] = np.nan if value is None else str(value)
    return values


def train_attendance(rows):
    known = [row for row in rows if row["label"] in (0, 1)]
    train, validation, test = _temporal_split(known, "event_group", "event_at")
    y_train = [row["label"] for row in train]
    y_val = [row["label"] for row in validation]
    y_test = [row["label"] for row in test]
    if min(Counter(y_train).values(), default=0) < 2 or min(Counter(y_val).values(), default=0) < 2 or min(Counter(y_test).values(), default=0) < 2:
        raise ValueError("Une partition Attendance ne contient pas les deux classes; métriques non fiables.")
    x_train = _feature_frame(train, ATT_NUMERIC, ATT_CATEGORICAL)
    x_val = _feature_frame(validation, ATT_NUMERIC, ATT_CATEGORICAL)
    x_test = _feature_frame(test, ATT_NUMERIC, ATT_CATEGORICAL)
    estimator = make_pipeline(_structured_preprocessor(ATT_NUMERIC, ATT_CATEGORICAL),
                              LogisticRegression(max_iter=1000, random_state=42))
    estimator.fit(x_train, y_train)
    validation_probability = estimator.predict_proba(x_val)[:, 1]
    # No hyperparameter tuning; validation is retained as a distinct report partition.
    validation_brier = float(brier_score_loss(y_val, validation_probability))
    final = make_pipeline(_structured_preprocessor(ATT_NUMERIC, ATT_CATEGORICAL),
                          LogisticRegression(max_iter=1000, random_state=42))
    fit_rows = train + validation
    final.fit(_feature_frame(fit_rows, ATT_NUMERIC, ATT_CATEGORICAL), [row["label"] for row in fit_rows])
    probabilities = final.predict_proba(x_test)[:, 1]
    predictions = (probabilities >= 0.5).astype(int)
    baseline_rate = float(np.mean([row["label"] for row in fit_rows]))
    calibration = []
    for index in range(5):
        low, high = index / 5, (index + 1) / 5
        mask = (probabilities >= low) & ((probabilities < high) | ((index == 4) & (probabilities <= high)))
        if mask.any():
            calibration.append({"bin": index + 1, "count": int(mask.sum()),
                                "mean_probability": float(probabilities[mask].mean()),
                                "observed_rate": float(np.mean(np.asarray(y_test)[mask]))})
    metrics = {"test_labeled": len(test), "validation_labeled": len(validation),
               "unknown_excluded_total": len(rows) - len(known),
               "class_counts": dict(Counter(y_test)),
               "brier_score": float(brier_score_loss(y_test, probabilities)),
               "baseline_brier_score": float(brier_score_loss(y_test, np.full(len(y_test), baseline_rate))),
               "validation_brier_score": validation_brier,
               "log_loss": float(log_loss(y_test, probabilities, labels=[0, 1])),
               "precision_at_0_5": float(precision_score(y_test, predictions, zero_division=0)),
               "recall_at_0_5": float(recall_score(y_test, predictions, zero_division=0)),
               "calibration_bins": calibration,
               "baseline_rate": baseline_rate}
    metrics["better_brier_than_baseline"] = metrics["brier_score"] < metrics["baseline_brier_score"]
    return final, _partition_info(train, validation, test, "event_group", metrics), metrics


def train_capacity(rows):
    train, validation, test = _temporal_split(rows, "event_group", "event_at")
    numeric, categorical = CAP_NUMERIC, ["city"]
    def xy(part):
        return _feature_frame(part, CAP_NUMERIC, ["city"]), [row["target"] for row in part]
    x_train, y_train = xy(train)
    x_val, y_val = xy(validation)
    x_test, y_test = xy(test)
    estimator = make_pipeline(_structured_preprocessor(numeric, categorical), PoissonRegressor(alpha=1.0, max_iter=1000))
    estimator.fit(x_train, y_train)
    validation_prediction = np.maximum(0, estimator.predict(x_val))
    final = make_pipeline(_structured_preprocessor(numeric, categorical), PoissonRegressor(alpha=1.0, max_iter=1000))
    fit_rows = train + validation
    final.fit(_feature_frame(fit_rows, CAP_NUMERIC, categorical), [row["target"] for row in fit_rows])
    prediction = np.maximum(0, final.predict(x_test))
    baseline = float(np.mean([row["target"] for row in fit_rows]))
    metrics = {"validation_mae": float(mean_absolute_error(y_val, validation_prediction)),
               "test_events": len(test), "test_zero_presence_events": sum(row["target"] == 0 for row in test),
               "mae": float(mean_absolute_error(y_test, prediction)),
               "baseline_mae": float(mean_absolute_error(y_test, np.full(len(y_test), baseline))),
               "rmse": float(mean_squared_error(y_test, prediction) ** 0.5),
               "baseline_mean_verified_presence_count": baseline,
               "target_kind": "verified_presence_count"}
    metrics["better_mae_than_baseline"] = metrics["mae"] < metrics["baseline_mae"]
    return final, _partition_info(train, validation, test, "event_group", metrics), metrics


def train_qr(rows):
    train, validation, test = _temporal_split(rows, "sample_id", "group_date")
    def matrix(part):
        return np.asarray([[row["features"][key] for key in QR_FEATURES] for row in part], dtype=float)
    model = IsolationForest(n_estimators=200, contamination="auto", random_state=42).fit(matrix(train))
    # Synthetic stress scenarios are evaluation labels only, never training inputs.
    unusual = {"high_repeat", "rapid_mixed"}
    test_labels = np.asarray([int(row["scenario"] in unusual) for row in test])
    prediction = (model.predict(matrix(test)) == -1).astype(int)
    tn, fp, fn, tp = confusion_matrix(test_labels, prediction, labels=[0, 1]).ravel()
    metrics = {"validation_groups": len(validation), "test_groups": len(test),
               "test_scenario_counts": dict(Counter(row["scenario"] for row in test)),
               "precision_synthetic_unusual_scenarios": float(precision_score(test_labels, prediction, zero_division=0)),
               "recall_synthetic_unusual_scenarios": float(recall_score(test_labels, prediction, zero_division=0)),
               "false_positive_rate_on_ordinary_or_technical": float(fp / (fp + tn)) if fp + tn else None,
               "confusion_matrix_tn_fp_fn_tp": [int(tn), int(fp), int(fn), int(tp)],
               "scenario_labels_are_synthetic_not_fraud": True}
    model.synthetic_feature_names_ = QR_FEATURES
    return model, _partition_info(train, validation, test, "sample_id", metrics), metrics


def train_insights(rows):
    train, validation, test = _temporal_split(rows, "event_id", "event_at")
    numeric, categorical = INS_NUMERIC, ["city"]
    transformer = _structured_preprocessor(numeric, categorical)
    train_x = transformer.fit_transform(_feature_frame(train, numeric, categorical))
    validation_x = transformer.transform(_feature_frame(validation, numeric, categorical))
    test_x = transformer.transform(_feature_frame(test, numeric, categorical))
    train_truth = [row["latent_profile"] for row in train]
    test_truth = [row["latent_profile"] for row in test]
    best = None
    stability_rows = []
    for clusters in (2, 3, 4, 5):
        if clusters >= len(train) or clusters >= len(set(train_truth)) + 3:
            continue
        candidate = KMeans(n_clusters=clusters, n_init=20, random_state=42).fit(train_x)
        val_labels = candidate.predict(validation_x)
        val_silhouette = float(silhouette_score(validation_x, val_labels)) if len(set(val_labels)) > 1 else -1.0
        runs = [KMeans(n_clusters=clusters, n_init=20, random_state=seed).fit(train_x).labels_ for seed in (7, 17, 27, 37)]
        stability = float(np.mean([adjusted_rand_score(runs[0], labels) for labels in runs[1:]]))
        test_labels = candidate.predict(test_x)
        test_silhouette = float(silhouette_score(test_x, test_labels)) if len(set(test_labels)) > 1 else -1.0
        ari = float(adjusted_rand_score(test_truth, test_labels))
        nmi = float(normalized_mutual_info_score(test_truth, test_labels))
        ami = float(adjusted_mutual_info_score(test_truth, test_labels))
        result = {"clusters": clusters, "validation_silhouette": val_silhouette,
                  "test_silhouette": test_silhouette, "stability_ari_between_seeds": stability,
                  "test_ari_vs_latent_profiles": ari, "test_nmi_vs_latent_profiles": nmi,
                  "test_ami_vs_latent_profiles": ami}
        stability_rows.append(result)
        if best is None or (val_silhouette, stability) > (best[0], best[1]):
            best = (val_silhouette, stability, candidate, result)
    if best is None:
        raise ValueError("Impossible d'évaluer KMeans sur les profils générés.")
    _, _, clusterer, chosen = best
    final_transformer = _structured_preprocessor(numeric, categorical)
    fit_x = final_transformer.fit_transform(_feature_frame(train + validation, numeric, categorical))
    final_clusterer = KMeans(n_clusters=chosen["clusters"], n_init=20, random_state=42).fit(fit_x)
    metrics = {**chosen, "all_cluster_configurations": stability_rows,
               "test_events": len(test), "latent_profiles_are_synthetic_only": True}
    return {"transformer": final_transformer, "clusterer": final_clusterer}, _partition_info(train, validation, test, "event_id", metrics), metrics


def _partition_info(train, validation, test, group_key, metrics):
    partitions = {name: {"rows": len(part), "groups": len({row[group_key] for row in part}),
                         "group_ids": sorted({row[group_key] for row in part})}
                  for name, part in (("train", train), ("validation", validation), ("test", test))}
    all_groups = [set(partitions[name]["group_ids"]) for name in ("train", "validation", "test")]
    if any(all_groups[i] & all_groups[j] for i in range(3) for j in range(i + 1, 3)):
        raise AssertionError("Data leakage: a group is present in multiple partitions.")
    return {"partitions": {name: {"rows": item["rows"], "groups": item["groups"]} for name, item in partitions.items()},
            "group_overlap": False, "metrics": metrics}


def run_experiment(run_dir, output_dir):
    run_dir, output_dir = Path(run_dir).resolve(), Path(output_dir).resolve()
    manifest_path = run_dir / "manifest.json"
    source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if source_manifest.get("origin") != "synthetic":
        raise ValueError("Source manifest is not synthetic.")
    inputs = {}
    for name, details in source_manifest["datasets"].items():
        path = run_dir / details["file"]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != source_manifest["files"][details["file"]]["sha256"]:
            raise ValueError(f"Source dataset hash mismatch: {details['file']}")
        inputs[name] = read_jsonl(path)
        if any(row.get("synthetic") is not True for row in inputs[name]):
            raise ValueError(f"Non-synthetic row found in {details['file']}")
    trainers = {"attendance": train_attendance, "capacity": train_capacity,
                "qr_security": train_qr, "organizer_insights": train_insights}
    if set(inputs) != set(trainers):
        raise ValueError("The source manifest must contain all four independent datasets.")
    if output_dir.exists() or not output_dir.name.startswith("run-"):
        raise ValueError("Output must be a new run-* experiment directory.")
    output_dir.mkdir(parents=True, exist_ok=False)
    results, files = {}, {}
    try:
        for name, trainer in trainers.items():
            model, split, metrics = trainer(inputs[name])
            artifact_path = output_dir / f"{name}.joblib"
            joblib.dump(model, artifact_path, compress=3)
            digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
            files[artifact_path.name] = {"sha256": digest, "bytes": artifact_path.stat().st_size}
            results[name] = {"algorithm": {"attendance": "LogisticRegression", "capacity": "PoissonRegressor",
                                             "qr_security": "IsolationForest", "organizer_insights": "KMeans"}[name],
                             "input_rows": len(inputs[name]), "partition": split["partitions"],
                             "group_overlap": split["group_overlap"], "features": list(inputs[name][0]["features"]),
                             "metrics": metrics,
                             "interpretation": "Simulation uniquement; ces scores ne mesurent pas la performance sur des données réelles."}
        experiment_manifest = {"origin": "synthetic", "activation_allowed": False,
                               "generator_version": source_manifest["generator_version"],
                               "source_run": str(run_dir), "source_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                               "seed": source_manifest["seed"], "training_configuration": {"random_state": 42,
                               "split": "chronologique train/validation/test par événement ou groupe; validation jamais mélangée au test"},
                               "results": results, "files": files}
        (output_dir / "manifest.json").write_text(json.dumps(experiment_manifest, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
        return experiment_manifest
    except Exception:
        for path in output_dir.iterdir():
            path.unlink()
        output_dir.rmdir()
        raise

