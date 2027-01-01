"""Phase 3.9 robustness experiments, reusing the Phase 2.2 synthetic contract.

All inputs are generated in memory from the Phase 2.2 generator and enriched
with deterministic stress scenarios. Outputs remain under the existing
synthetic experiment tree. This module has no Django ORM or production imports.
"""

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import random
import statistics

import joblib
import numpy as np
import sklearn
from sklearn.cluster import KMeans
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor, IsolationForest, RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression, PoissonRegressor
from sklearn.metrics import (
    adjusted_rand_score, average_precision_score, brier_score_loss,
    f1_score, log_loss, mean_absolute_error, mean_squared_error,
    normalized_mutual_info_score, precision_score, recall_score,
    roc_auc_score, silhouette_score,
)
from sklearn.pipeline import make_pipeline

from api.components.participation_intelligente.ml.synthetic.experiment import (
    _feature_frame, _structured_preprocessor, _temporal_split,
)
from api.components.participation_intelligente.ml.synthetic.phase2_2 import (
    ATT_CATEGORICAL, ATT_NUMERIC, CAP_CATEGORICAL, CAP_NUMERIC,
    INS_PRE_CATEGORICAL, INS_PRE_NUMERIC, INS_RETRO_NUMERIC,
    QR_FEATURES, SEEDS, _attendance_cold_split, _chronological_split,
    _robust_scores, generate as generate_phase22,
)

GENERATOR_VERSION = "3.9.0"
THRESHOLDS = (0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70)


def _iso_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _jsonl(rows):
    return "".join(json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows).encode("utf-8")


def _enrich_scenarios(seed):
    """Reuse Phase 2.2 rows, add deterministic stress cases, preserve unknowns."""
    data = generate_phase22(seed)
    rng = random.Random(seed ^ 0x39A5)

    attendance_counts = Counter()
    for index, row in enumerate(data["attendance"]):
        feature = row["features"]
        choice = index % 10
        if choice == 0:
            scenario = "low_participation"
        elif choice == 1:
            scenario = "high_participation"
        elif feature["prior_verified_attendances"] == 0:
            scenario = "new_citizen_no_history"
        elif choice in (2, 3):
            scenario = "incomplete_history"
            feature["prior_verified_attendances"] = None
        else:
            scenario = "returning_citizen"
        row["scenario"] = scenario
        if row["label"] is not None and scenario in {"low_participation", "high_participation"}:
            # Deliberate class-imbalance stress cohorts; unknown labels stay unknown.
            probability = 0.12 if scenario == "low_participation" else 0.86
            row["label"] = int(rng.random() < probability)
        attendance_counts[scenario] += 1

    capacity_counts = Counter()
    base_rates = {"Tunis": .48, "Sfax": .43, "Sousse": .46, "Bizerte": .40, "Nabeul": .42}
    capacity_values = (20, 40, 80, 150, 250, 350)
    for index, row in enumerate(data["capacity"]):
        features = row["features"]
        choice = index % 6
        if choice == 0:
            scenario, capacity, ratio = "small_under_capacity", rng.choice(capacity_values[:2]), rng.uniform(.08, .42)
        elif choice == 1:
            scenario, capacity, ratio = "large_under_capacity", rng.choice(capacity_values[-2:]), rng.uniform(.12, .48)
        elif choice == 2:
            scenario, capacity, ratio = "near_saturation", rng.choice(capacity_values), rng.uniform(.88, 1.0)
        elif choice == 3:
            scenario, capacity, ratio = "low_registration", rng.choice(capacity_values), rng.uniform(0, .10)
        elif choice == 4:
            scenario, capacity, ratio = "temporal_downturn", rng.choice(capacity_values), rng.uniform(.30, .82)
        else:
            scenario, capacity, ratio = "standard", rng.choice(capacity_values), rng.uniform(.15, .90)
        accepted = min(capacity, max(0, round(capacity * ratio)))
        features["capacity"] = capacity
        features["accepted_at_close"] = accepted
        city = features["city"]
        drift = -.12 if scenario == "temporal_downturn" else 0.0
        presence_rate = min(.92, max(.08, base_rates[city] + drift + rng.gauss(0, .12)))
        row["target"] = min(accepted, max(0, round(accepted * presence_rate + rng.gauss(0, max(1, accepted * .05)))))
        row["scenario"] = scenario
        capacity_counts[scenario] += 1

    qr_counts = Counter()
    for row in data["qr_security"]:
        draw = rng.random()
        quality = "complete_in_window" if draw < .72 else "boundary_ambiguous" if draw < .90 else "out_of_window_excluded"
        row["observation_quality"] = quality
        # These are counts/metadata only. Out-of-window activity never enters features.
        row["excluded_boundary_attempts"] = rng.randrange(0, 3) if quality == "boundary_ambiguous" else 0
        row["excluded_out_of_window_attempts"] = rng.randrange(1, 5) if quality == "out_of_window_excluded" else 0
        qr_counts[quality] += 1

    insight_counts = Counter()
    for row in data["organizer_insights"]:
        pre = row["features_pre_event"]
        if pre["capacity"] < 60:
            scenario = "small_community"
        elif pre["capacity"] >= 150:
            scenario = "large_capacity"
        elif pre["has_campaign"]:
            scenario = "campaign_linked_mid_capacity"
        else:
            scenario = "mid_capacity_no_campaign"
        row["scenario"] = scenario
        insight_counts[scenario] += 1

    return data, {
        "attendance": dict(sorted(attendance_counts.items())),
        "capacity": dict(sorted(capacity_counts.items())),
        "qr_security": dict(sorted(qr_counts.items())),
        "organizer_insights": dict(sorted(insight_counts.items())),
    }


def _prob_metrics(model, rows, threshold):
    y = np.asarray([row["label"] for row in rows], dtype=int)
    p = model.predict_proba(_feature_frame(rows, ATT_NUMERIC, ATT_CATEGORICAL))[:, 1]
    pred = (p >= threshold).astype(int)
    calibration_bins = []
    ece = 0.0
    for index in range(10):
        mask = (p >= index / 10) & ((p < (index + 1) / 10) | ((index == 9) & (p <= 1)))
        if mask.any():
            confidence, observed = float(p[mask].mean()), float(y[mask].mean())
            ece += float(mask.mean()) * abs(confidence - observed)
            calibration_bins.append({"bin": index + 1, "count": int(mask.sum()),
                                     "mean_probability": confidence, "observed_rate": observed})
    result = {"rows": len(rows), "brier": float(brier_score_loss(y, p)),
              "log_loss": float(log_loss(y, p, labels=[0, 1])),
              "precision": float(precision_score(y, pred, zero_division=0)),
              "recall": float(recall_score(y, pred, zero_division=0)),
              "f1": float(f1_score(y, pred, zero_division=0)), "threshold": float(threshold),
              "expected_calibration_error": float(ece), "calibration_bins": calibration_bins}
    result["roc_auc"] = float(roc_auc_score(y, p)) if len(set(y)) == 2 else None
    result["pr_auc"] = float(average_precision_score(y, p)) if len(set(y)) == 2 else None
    return result


def _attendance(rows, output, seed):
    known = [row for row in rows if row["label"] in (0, 1)]
    protocols = {
        "temporal_future_events": _chronological_split(known, "event_group", "event_at"),
        "cold_start_unseen_citizens": _attendance_cold_split(known),
    }
    configs = {
        "LogisticRegression": lambda: LogisticRegression(C=1.0, max_iter=1200, solver="lbfgs", random_state=seed),
        "RandomForestClassifier": lambda: RandomForestClassifier(n_estimators=180, min_samples_leaf=4, class_weight="balanced", random_state=seed, n_jobs=1),
        "ExtraTreesClassifier": lambda: ExtraTreesClassifier(n_estimators=180, min_samples_leaf=4, class_weight="balanced", random_state=seed, n_jobs=1),
    }
    result = {}
    artifacts = []
    for protocol, (train, validation, test) in protocols.items():
        protocol_results = {}
        for name, factory in configs.items():
            pipe = make_pipeline(_structured_preprocessor(ATT_NUMERIC, ATT_CATEGORICAL), factory())
            pipe.fit(_feature_frame(train, ATT_NUMERIC, ATT_CATEGORICAL), [row["label"] for row in train])
            val_prob = pipe.predict_proba(_feature_frame(validation, ATT_NUMERIC, ATT_CATEGORICAL))[:, 1]
            threshold = max(THRESHOLDS, key=lambda t: f1_score(
                [row["label"] for row in validation], (val_prob >= t).astype(int), zero_division=0))
            artifact = {"model": pipe, "threshold": threshold, "protocol": protocol,
                        "features_numeric": ATT_NUMERIC, "features_categorical": ATT_CATEGORICAL,
                        "synthetic_only": True}
            path = output / f"attendance-{protocol}-{name}-seed-{seed}.joblib"
            joblib.dump(artifact, path, compress=3)
            loaded = joblib.load(path)
            test_metrics = _prob_metrics(loaded["model"], test, loaded["threshold"])
            test_metrics["test_prevalence"] = float(np.mean([row["label"] for row in test]))
            test_metrics["constant_prevalence_brier_baseline"] = float(brier_score_loss(
                [row["label"] for row in test], np.full(len(test), np.mean([r["label"] for r in train]))))
            test_metrics.update({"artifact_reloaded_before_scoring": True,
                                 "unknown_labels_excluded": len(rows) - len(known),
                                 "partitions": {"train": len(train), "validation": len(validation), "test": len(test)}})
            protocol_results[name] = {"validation": _prob_metrics(pipe, validation, threshold), "test": test_metrics}
            artifacts.append({"file": path.name, "sha256": _iso_hash(path), "protocol": protocol, "candidate": name, "seed": seed})
        result[protocol] = protocol_results
    return result, artifacts


def _capacity(rows, output, seed):
    train, validation, test = _chronological_split(rows, "event_group", "event_at")
    configs = {
        "PoissonRegressor": (lambda: PoissonRegressor(alpha=2, max_iter=1200)),
        "RandomForestRegressor": (lambda: RandomForestRegressor(n_estimators=180, min_samples_leaf=4, random_state=seed, n_jobs=1)),
        "ExtraTreesRegressor": (lambda: ExtraTreesRegressor(n_estimators=180, min_samples_leaf=4, random_state=seed, n_jobs=1)),
    }
    baseline = float(np.mean([row["target"] for row in train]))
    result, artifacts = {}, []
    for name, factory in configs.items():
        pipe = make_pipeline(_structured_preprocessor(CAP_NUMERIC, CAP_CATEGORICAL), factory())
        pipe.fit(_feature_frame(train, CAP_NUMERIC, CAP_CATEGORICAL), [row["target"] for row in train])
        val = np.maximum(0, pipe.predict(_feature_frame(validation, CAP_NUMERIC, CAP_CATEGORICAL)))
        path = output / f"capacity-{name}-seed-{seed}.joblib"
        joblib.dump({"model": pipe, "prediction_time": "registration_close_before_event",
                     "target_kind": "verified_presence_count", "synthetic_only": True}, path, compress=3)
        loaded = joblib.load(path)["model"]
        y = np.asarray([row["target"] for row in test])
        pred = np.maximum(0, loaded.predict(_feature_frame(test, CAP_NUMERIC, CAP_CATEGORICAL)))
        result[name] = {"validation_mae": float(mean_absolute_error([r["target"] for r in validation], val)),
                        "test_mae": float(mean_absolute_error(y, pred)),
                        "test_rmse": float(mean_squared_error(y, pred) ** .5),
                        "baseline_train_mean_mae": float(mean_absolute_error(y, np.full(len(y), baseline))),
                        "test_events": len(test), "artifact_reloaded_before_scoring": True}
        artifacts.append({"file": path.name, "sha256": _iso_hash(path), "candidate": name, "seed": seed})
    return {"candidates": result, "baseline_train_mean": baseline,
            "partitions": {"train": len(train), "validation": len(validation), "test": len(test)}}, artifacts


def _safe_silhouette(matrix, labels):
    unique = np.unique(labels)
    if len(unique) < 2 or len(unique) >= len(labels):
        return None
    return float(silhouette_score(matrix, labels))


def _qr(rows, output, seed):
    train = [r for r in rows if r["cohort"] == "train"]
    validation = [r for r in rows if r["cohort"] == "validation"]
    test = [r for r in rows if r["cohort"] == "test"]
    actor_sets = [{r["synthetic_actor_group"] for r in part} for part in (train, validation, test)]
    if any(actor_sets[i] & actor_sets[j] for i in range(3) for j in range(i + 1, 3)):
        raise ValueError("QR synthetic actor groups overlap across partitions.")
    if not (max(r["as_of"] for r in train) < min(r["as_of"] for r in validation)
            < max(r["as_of"] for r in validation) < min(r["as_of"] for r in test)):
        raise ValueError("QR observation windows are not strictly chronological by partition.")
    expected_train = [r for r in train if r["synthetic_behavior_class"] == "expected_or_technical"]
    expected_val = [r for r in validation if r["synthetic_behavior_class"] == "expected_or_technical"]
    model = IsolationForest(n_estimators=250, contamination="auto", random_state=seed).fit(
        np.asarray([[r["features"][k] for k in QR_FEATURES] for r in expected_train], dtype=float))
    val_scores = -model.decision_function(np.asarray([[r["features"][k] for k in QR_FEATURES] for r in expected_val], dtype=float))
    threshold = float(np.quantile(val_scores, .90))
    path = output / f"qr-IsolationForest-seed-{seed}.joblib"
    joblib.dump({"model": model, "threshold": threshold, "features": QR_FEATURES,
                 "synthetic_only": True, "label_semantics": "generated behavior scenario, never fraud"}, path, compress=3)
    loaded = joblib.load(path)
    scores = -loaded["model"].decision_function(np.asarray([[r["features"][k] for k in QR_FEATURES] for r in test], dtype=float))
    alert = scores >= loaded["threshold"]
    truth = np.asarray([r["synthetic_behavior_class"] == "unusual_pattern" for r in test], dtype=int)
    expected = truth == 0
    robust_val, _, _ = _robust_scores(expected_train, expected_val)
    robust_test, _, _ = _robust_scores(expected_train, test)
    robust_alert = robust_test >= np.quantile(robust_val, .90)
    def metrics(pred):
        return {"precision": float(precision_score(truth, pred, zero_division=0)),
                "recall": float(recall_score(truth, pred, zero_division=0)),
                "f1": float(f1_score(truth, pred, zero_division=0)),
                "false_positive_rate": float(np.mean(np.asarray(pred)[expected])) if expected.any() else None,
                "alert_rate": float(np.mean(pred))}
    return {"IsolationForest": {**metrics(alert), "threshold": threshold, "artifact_reloaded_before_scoring": True,
                                "actor_groups_disjoint": True, "chronological_partitions": True},
            "robust_mad_baseline": metrics(robust_alert), "no_alert_baseline": metrics(np.zeros(len(test), dtype=bool)),
            "test_scenarios": dict(Counter(r["scenario"] for r in test)),
            "quality_scenarios": dict(Counter(r["observation_quality"] for r in rows)),
            "interpretation": "synthetic behavior-pattern detection only; not fraud detection"}, [
                {"file": path.name, "sha256": _iso_hash(path), "candidate": "IsolationForest", "seed": seed}]


def _organizer(rows, output, seed):
    train, validation, test = _chronological_split(rows, "event_id", "event_at")
    result, artifacts = {}, []
    for track, num, cat, key in (
        ("pre_event", INS_PRE_NUMERIC, INS_PRE_CATEGORICAL, "features_pre_event"),
        ("retrospective", INS_RETRO_NUMERIC, INS_PRE_CATEGORICAL, "features_retrospective"),
    ):
        prep = _structured_preprocessor(num, cat)
        xtrain = prep.fit_transform(_feature_frame([{"features": r[key]} for r in train], num, cat))
        xval = prep.transform(_feature_frame([{"features": r[key]} for r in validation], num, cat))
        xtest = prep.transform(_feature_frame([{"features": r[key]} for r in test], num, cat))
        truth = [r["latent_profile"] for r in test]
        candidates = {}
        for k in (2, 3, 4, 5):
            cluster = KMeans(n_clusters=k, n_init=30, random_state=seed).fit(xtrain)
            val_labels = cluster.predict(xval)
            val_sil = _safe_silhouette(xval, val_labels)
            test_labels = cluster.predict(xtest)
            baseline_model = KMeans(n_clusters=3, n_init=30, random_state=seed).fit(xtrain)
            baseline_labels = baseline_model.predict(xtest)
            path = output / f"insights-{track}-k{k}-seed-{seed}.joblib"
            joblib.dump({"preprocessor": prep, "clusterer": cluster, "k": k,
                         "track": track, "synthetic_only": True}, path, compress=3)
            loaded = joblib.load(path)
            exact = loaded["clusterer"].predict(loaded["preprocessor"].transform(
                _feature_frame([{"features": r[key]} for r in test], num, cat)))
            stability_labels = [KMeans(n_clusters=k, n_init=30, random_state=state).fit(xtrain).labels_
                                for state in (11, 23, 37, 53, 71)]
            stability = float(np.mean([adjusted_rand_score(stability_labels[0], labels)
                                       for labels in stability_labels[1:]]))
            candidates[str(k)] = {"validation_silhouette": val_sil,
                                  "test_silhouette": _safe_silhouette(xtest, exact),
                                  "test_ari": float(adjusted_rand_score(truth, exact)),
                                  "test_nmi": float(normalized_mutual_info_score(truth, exact)),
                                  "stability_ari": stability,
                                  "fixed_k3_baseline_ari": float(adjusted_rand_score(truth, baseline_labels)),
                                  "fixed_k3_baseline_nmi": float(normalized_mutual_info_score(truth, baseline_labels)),
                                  "artifact_reloaded_before_scoring": True}
            artifacts.append({"file": path.name, "sha256": _iso_hash(path), "track": track, "k": k, "seed": seed})
        result[track] = {"candidates": candidates, "baseline": "KMeans(k=3), same train/test partitions",
                         "post_event_features_used": track == "retrospective",
                         "scenario_distribution": dict(Counter(r["scenario"] for r in rows))}
    return result, artifacts


def _aggregate(values):
    clean = [float(x) for x in values if isinstance(x, (int, float)) and math.isfinite(float(x))]
    if not clean:
        return {"per_seed": [], "mean": None, "std_population": None, "std_sample": None}
    return {"per_seed": clean, "mean": statistics.fmean(clean),
            "std_population": statistics.pstdev(clean),
            "std_sample": statistics.stdev(clean) if len(clean) > 1 else 0.0}


def _dataset_summary(data):
    attendance = data["attendance"]
    capacity = data["capacity"]
    qr = data["qr_security"]
    insights = data["organizer_insights"]
    targets = [row["target"] for row in capacity]
    return {
        "attendance": {"labels": dict(Counter(str(row["label"]) for row in attendance)),
                       "scenarios": dict(Counter(row["scenario"] for row in attendance))},
        "capacity": {"scenarios": dict(Counter(row["scenario"] for row in capacity)),
                     "target_verified_presence_count": {"min": min(targets), "max": max(targets),
                                                        "mean": statistics.fmean(targets),
                                                        "zero_count": sum(value == 0 for value in targets)}},
        "qr_security": {"scenarios": dict(Counter(row["scenario"] for row in qr)),
                        "behavior_classes": dict(Counter(row["synthetic_behavior_class"] for row in qr)),
                        "observation_quality": dict(Counter(row["observation_quality"] for row in qr))},
        "organizer_insights": {"scenarios": dict(Counter(row["scenario"] for row in insights)),
                               "latent_profiles_synthetic_only": dict(Counter(row["latent_profile"] for row in insights))},
    }


def _phase22_reference(root):
    """Read the newest existing Phase 2.2 manifest; never alter old runs."""
    base = Path(root) / "experimental" / "synthetic" / "phase2_2"
    candidates = sorted((p for p in base.glob("run-*") if (p / "manifest.json").is_file()),
                        key=lambda p: p.name)
    if not candidates:
        return None
    path = candidates[-1] / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("origin") != "synthetic":
        raise ValueError("Phase 2.2 reference manifest is not marked synthetic.")
    results = manifest.get("results", {})
    def metrics(module):
        return results.get(module, {}).get("aggregate", {})
    return {"run_id": candidates[-1].name, "manifest_sha256": _iso_hash(path),
            "metrics": {"attendance": metrics("attendance"), "capacity": metrics("capacity"),
                        "qr_security": metrics("qr_security"), "organizer_insights": metrics("organizer_insights")},
            "comparison_note": "reference only; Phase 3.9 uses deliberately shifted scenario distributions, so differences are not a paired model comparison"}


def _metric_aggregates(results):
    """Aggregate only scalar metrics; preserve the seed-level values in runs."""
    aggregate = {}
    def add(path, values):
        if values:
            aggregate[path] = _aggregate(values)
    for protocol in ("temporal_future_events", "cold_start_unseen_citizens"):
        for candidate in ("LogisticRegression", "RandomForestClassifier", "ExtraTreesClassifier"):
            for split in ("validation", "test"):
                for metric in ("brier", "constant_prevalence_brier_baseline", "log_loss", "precision", "recall", "f1", "roc_auc", "pr_auc", "expected_calibration_error"):
                    add(f"attendance.{protocol}.{candidate}.{split}.{metric}", [
                        run["metrics"][protocol][candidate][split].get(metric)
                        for run in results["attendance"]
                    ])
    for candidate in ("PoissonRegressor", "RandomForestRegressor", "ExtraTreesRegressor"):
        for metric in ("validation_mae", "test_mae", "test_rmse", "baseline_train_mean_mae"):
            add(f"capacity.{candidate}.{metric}", [
                run["metrics"]["candidates"][candidate].get(metric) for run in results["capacity"]
            ])
    for candidate, keys in (("IsolationForest", ("precision", "recall", "f1", "false_positive_rate", "alert_rate")),
                            ("robust_mad_baseline", ("precision", "recall", "f1", "false_positive_rate", "alert_rate")),
                            ("no_alert_baseline", ("precision", "recall", "f1", "false_positive_rate", "alert_rate"))):
        for metric in keys:
            add(f"qr_security.{candidate}.{metric}", [run["metrics"][candidate].get(metric) for run in results["qr_security"]])
    for track in ("pre_event", "retrospective"):
        for k in ("2", "3", "4", "5"):
            for metric in ("validation_silhouette", "test_silhouette", "test_ari", "test_nmi", "stability_ari", "fixed_k3_baseline_ari", "fixed_k3_baseline_nmi"):
                add(f"organizer_insights.{track}.k{k}.{metric}", [
                    run["metrics"][track]["candidates"][k].get(metric) for run in results["organizer_insights"]
                ])
    return aggregate


def run_phase39(root, run_id, seeds=SEEDS, extra_sources=()):
    root = Path(root).resolve()
    if not run_id.startswith("run-") or Path(run_id).name != run_id:
        raise ValueError("run_id must be a simple run-* directory name")
    output = root / "experimental" / "synthetic" / "phase3_9" / run_id
    output.mkdir(parents=True, exist_ok=False)
    results = {name: [] for name in ("attendance", "capacity", "qr_security", "organizer_insights")}
    hashes, volumes, distributions, summaries, artifacts = {}, {}, {}, {}, {name: [] for name in results}
    try:
        for seed in seeds:
            data, counts = _enrich_scenarios(seed)
            summaries[str(seed)] = _dataset_summary(data)
            for name, rows in data.items():
                path = output / f"{name}-seed-{seed}.jsonl"
                path.write_bytes(_jsonl(rows))
                hashes[path.name] = _iso_hash(path)
                volumes[f"{name}-seed-{seed}"] = len(rows)
                distributions[f"{name}-seed-{seed}"] = counts[name]
                if name == "attendance":
                    metrics, written = _attendance(rows, output, seed)
                elif name == "capacity":
                    metrics, written = _capacity(rows, output, seed)
                elif name == "qr_security":
                    metrics, written = _qr(rows, output, seed)
                else:
                    metrics, written = _organizer(rows, output, seed)
                results[name].append({"seed": seed, "metrics": metrics})
                artifacts[name].extend(written)
                for item in written:
                    hashes[item["file"]] = item["sha256"]

        report = {"experiment_id": run_id, "origin": "synthetic", "generator_version": GENERATOR_VERSION,
                  "seeds": list(seeds), "activation_allowed": False, "volumes": volumes,
                  "scenario_distributions": distributions, "data_summaries": summaries,
                  "results": results, "artifacts": artifacts,
                  "phase2_2_reference": _phase22_reference(root),
                  "limitations": ["Synthetic scenarios and labels only; no real-world validity claim.",
                                  "QR behavior classes are not fraud labels; window-excluded activity is not a model feature.",
                                  "Capacity target is verified presences, not actual physical attendance.",
                                  "Organizer latent profiles are synthetic evaluation references only.",
                                  "Candidate comparisons are exploratory and do not activate a model."]}
        report_path = output / "aggregate_report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
        hashes[report_path.name] = _iso_hash(report_path)
        source_paths = [Path(__file__).resolve(),
                        Path(__file__).resolve().parents[1] / "phase2_2.py",
                        Path(__file__).resolve().parents[1] / "experiment.py",
                        Path(__file__).resolve().parents[6] / "api" / "management" / "commands" / "run_smart_participation_phase3_9.py",
                        Path(__file__).resolve().parents[6] / "api" / "tests" / "test_smart_participation_phase3_9.py",
                        *[Path(p).resolve() for p in extra_sources]]
        backend_root = Path(__file__).resolve().parents[6]
        report["aggregates"] = _metric_aggregates(results)
        report_path.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
        hashes[report_path.name] = _iso_hash(report_path)
        manifest = {**report, "runtime": {"python": platform.python_version(), "numpy": np.__version__,
                                             "scikit_learn": sklearn.__version__, "joblib": joblib.__version__},
                    "source_sha256": {p.relative_to(backend_root).as_posix(): _iso_hash(p)
                                      for p in source_paths if p.is_file() and p.is_relative_to(backend_root)},
                    "file_sha256": hashes,
                    "split_contract": "chronological event/group disjoint 60/20/20; cold-start Attendance also disjoins citizen cohorts",
                    "candidate_policy": "report every candidate; no single-metric automatic production selection",
                    "artifact_evaluation_contract": "scored test metrics use serialized and reloaded artifacts",
                    "baseline_definitions": {"attendance": "constant train prevalence Brier; thresholds selected on validation F1",
                                              "capacity": "train-mean target baseline on exact test partition",
                                              "qr_security": "robust median/MAD score and no-alert baselines; threshold from validation",
                                              "organizer_insights": "KMeans k=3 fixed, same train/test partitions"}}
        manifest_path = output / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
        digest = _iso_hash(manifest_path)
        (output / "manifest.sha256").write_text(f"{digest}  manifest.json\n", encoding="ascii")
        return output, manifest
    except Exception:
        # Keep partial outputs for forensic review; never remove earlier or partial runs.
        raise

