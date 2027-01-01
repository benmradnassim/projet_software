"""Phase 3.10: validation-only calibration/threshold experiments.

Reuses the Phase 3.9 data and persisted models. It does not regenerate data,
touch Django models, or make production decisions. Test partitions are used
only for final reporting after all candidate protocols are fixed.
"""

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import platform
import statistics

import joblib
import numpy as np
import sklearn
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score, brier_score_loss, f1_score, log_loss,
    precision_score, recall_score, roc_auc_score,
)

from api.components.participation_intelligente.ml.synthetic.experiment import _feature_frame
from api.components.participation_intelligente.ml.synthetic.phase2_2 import (
    ATT_CATEGORICAL, ATT_NUMERIC, QR_FEATURES, _attendance_cold_split,
    _chronological_split,
)

SEEDS = (20270201, 20270202, 20270203, 20270204, 20270205)
THRESHOLDS = (0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70)
QR_QUANTILES = (0.90, 0.95, 0.98)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _ece(probabilities, labels, bins=10):
    p, y = np.asarray(probabilities, dtype=float), np.asarray(labels, dtype=int)
    value, entries = 0.0, []
    for index in range(bins):
        mask = (p >= index / bins) & ((p < (index + 1) / bins) | ((index == bins - 1) & (p <= 1)))
        if mask.any():
            confidence, observed = float(p[mask].mean()), float(y[mask].mean())
            value += float(mask.mean()) * abs(confidence - observed)
            entries.append({"bin": index + 1, "count": int(mask.sum()),
                            "mean_probability": confidence, "observed_rate": observed})
    return {"expected_calibration_error": float(value), "bins": entries}


def _calibrated_probabilities(model, calibrator, kind, rows):
    raw = model.predict_proba(_feature_frame(rows, ATT_NUMERIC, ATT_CATEGORICAL))[:, 1]
    if kind == "raw":
        return raw
    if kind == "sigmoid":
        clipped = np.clip(raw, 1e-6, 1 - 1e-6)
        logits = np.log(clipped / (1 - clipped)).reshape(-1, 1)
        return calibrator.predict_proba(logits)[:, 1]
    return np.clip(calibrator.predict(raw), 0, 1)


def _metrics(probabilities, labels, threshold):
    y, p = np.asarray(labels, dtype=int), np.asarray(probabilities, dtype=float)
    pred = p >= threshold
    result = {"rows": int(len(y)), "brier": float(brier_score_loss(y, p)),
              "log_loss": float(log_loss(y, p, labels=[0, 1])),
              "precision": float(precision_score(y, pred, zero_division=0)),
              "recall": float(recall_score(y, pred, zero_division=0)),
              "f1": float(f1_score(y, pred, zero_division=0)),
              "threshold": float(threshold), "calibration": _ece(p, y)}
    result["roc_auc"] = float(roc_auc_score(y, p)) if len(set(y)) == 2 else None
    result["pr_auc"] = float(average_precision_score(y, p)) if len(set(y)) == 2 else None
    return result


def _fit_calibration_candidate(model, train, validation, method, output, protocol, seed):
    y_val = np.asarray([row["label"] for row in validation], dtype=int)
    raw_val = model.predict_proba(_feature_frame(validation, ATT_NUMERIC, ATT_CATEGORICAL))[:, 1]
    if method == "sigmoid":
        clipped = np.clip(raw_val, 1e-6, 1 - 1e-6)
        logits = np.log(clipped / (1 - clipped)).reshape(-1, 1)
        calibrator = LogisticRegression(C=1.0, solver="lbfgs", max_iter=500, random_state=seed)
        calibrator.fit(logits, y_val)
    elif method == "isotonic":
        calibrator = IsotonicRegression(out_of_bounds="clip").fit(raw_val, y_val)
    else:
        calibrator = None
    if method == "sigmoid":
        val_p = _calibrated_probabilities(model, calibrator, method, validation)
    elif method == "isotonic":
        val_p = np.clip(calibrator.predict(raw_val), 0, 1)
    else:
        val_p = raw_val
    threshold = max(THRESHOLDS, key=lambda candidate: f1_score(
        y_val, val_p >= candidate, zero_division=0))
    artifact = {"model": model, "calibrator": calibrator, "calibration": method,
                "threshold": float(threshold), "threshold_selected_on_validation_f1": True,
                "calibrator_fit_partition": "validation", "synthetic_only": True}
    path = output / f"attendance-{protocol}-{method}-seed-{seed}.joblib"
    joblib.dump(artifact, path, compress=3)
    loaded = joblib.load(path)
    test_metrics = _metrics(
        _calibrated_probabilities(loaded["model"], loaded["calibrator"], method, train["test"]),
        [row["label"] for row in train["test"]], loaded["threshold"])
    test_metrics["artifact_reloaded_before_scoring"] = True
    return {"validation": _metrics(val_p, y_val, threshold), "test": test_metrics}, {
        "file": path.name, "sha256": _sha(path), "method": method, "protocol": protocol, "seed": seed}


def _attendance_protocol(rows, output, protocol, seed, raw_artifact_path):
    known = [row for row in rows if row["label"] in (0, 1)]
    if protocol == "temporal_future_events":
        train, validation, test = _chronological_split(known, "event_group", "event_at")
    else:
        train, validation, test = _attendance_cold_split(known)
    raw_artifact = joblib.load(raw_artifact_path)
    raw_val = _metrics(raw_artifact["model"].predict_proba(
        _feature_frame(validation, ATT_NUMERIC, ATT_CATEGORICAL))[:, 1],
        [row["label"] for row in validation], raw_artifact["threshold"])
    raw_test_p = raw_artifact["model"].predict_proba(_feature_frame(test, ATT_NUMERIC, ATT_CATEGORICAL))[:, 1]
    raw_test = _metrics(raw_test_p, [row["label"] for row in test], raw_artifact["threshold"])
    raw_test["artifact_reloaded_before_scoring"] = True
    # Reuse the already persisted Phase 3.9 uncalibrated artifact exactly.
    calibrated_model = raw_artifact["model"]
    methods = {"raw": {"validation": raw_val, "test": raw_test}}
    artifacts = [{"source_file": Path(raw_artifact_path).name, "source_run_artifact": True,
                  "sha256": _sha(raw_artifact_path), "method": "raw_reference",
                  "protocol": protocol, "seed": seed}]
    for method in ("sigmoid", "isotonic"):
        metrics, item = _fit_calibration_candidate(
            calibrated_model, {"test": test}, validation, method, output, protocol, seed)
        methods[method] = metrics
        artifacts.append(item)
    baseline_rate = float(np.mean([row["label"] for row in train]))
    baseline = float(brier_score_loss([row["label"] for row in test],
                                      np.full(len(test), baseline_rate)))
    for method in methods:
        methods[method]["test"]["constant_train_prevalence_brier_baseline"] = baseline
        methods[method]["test"]["unknown_labels_excluded"] = len(rows) - len(known)
    return methods, artifacts


def _qr(seed, rows, source_artifact_path, output):
    train = [row for row in rows if row["cohort"] == "train"]
    validation = [row for row in rows if row["cohort"] == "validation"]
    test = [row for row in rows if row["cohort"] == "test"]
    artifact = joblib.load(source_artifact_path)
    model = artifact["model"]
    expected_validation = [r for r in validation if r["synthetic_behavior_class"] == "expected_or_technical"]
    validation_scores = -model.decision_function(np.asarray(
        [[r["features"][key] for key in QR_FEATURES] for r in expected_validation], dtype=float))
    test_scores = -model.decision_function(np.asarray(
        [[r["features"][key] for key in QR_FEATURES] for r in test], dtype=float))
    truth = np.asarray([r["synthetic_behavior_class"] == "unusual_pattern" for r in test], dtype=int)
    expected = truth == 0
    results, artifacts = {}, []
    for quantile in QR_QUANTILES:
        threshold = float(np.quantile(validation_scores, quantile))
        path = output / f"qr-isolationforest-q{int(quantile*100)}-seed-{seed}.joblib"
        joblib.dump({"model": model, "threshold": threshold, "threshold_quantile": quantile,
                     "threshold_source": "validation expected_or_technical scores",
                     "label_semantics": "synthetic behavior scenario, never fraud", "synthetic_only": True},
                    path, compress=3)
        loaded = joblib.load(path)
        scores = -loaded["model"].decision_function(np.asarray(
            [[r["features"][key] for key in QR_FEATURES] for r in test], dtype=float))
        alert = scores >= loaded["threshold"]
        results[str(quantile)] = {
            "threshold": loaded["threshold"], "threshold_selected_from_validation_only": True,
            "precision": float(precision_score(truth, alert, zero_division=0)),
            "recall": float(recall_score(truth, alert, zero_division=0)),
            "f1": float(f1_score(truth, alert, zero_division=0)),
            "false_positive_rate": float(np.mean(alert[expected])) if expected.any() else None,
            "alert_rate": float(np.mean(alert)), "artifact_reloaded_before_scoring": True,
            "test_scenario_alert_rate": {scenario: float(np.mean(alert[[r["scenario"] == scenario for r in test]]))
                                         for scenario in sorted({r["scenario"] for r in test})},
        }
        artifacts.append({"file": path.name, "sha256": _sha(path), "quantile": quantile, "seed": seed})
    return results, artifacts


def _aggregate(values):
    values = [float(value) for value in values if isinstance(value, (int, float)) and math.isfinite(float(value))]
    if not values:
        return {"per_seed": [], "mean": None, "std_population": None, "std_sample": None}
    return {"per_seed": values, "mean": statistics.fmean(values),
            "std_population": statistics.pstdev(values),
            "std_sample": statistics.stdev(values) if len(values) > 1 else 0.0}


def run_phase310(root, run_id, phase39_run_id, seeds=SEEDS, extra_sources=()):
    root = Path(root).resolve()
    source = root / "experimental" / "synthetic" / "phase3_9" / phase39_run_id
    source_manifest_path = source / "manifest.json"
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    if source_manifest.get("origin") != "synthetic" or source_manifest.get("activation_allowed") is not False:
        raise ValueError("Phase 3.9 source run is not a disabled synthetic experiment.")
    output = root / "experimental" / "synthetic" / "phase3_10" / run_id
    output.mkdir(parents=True, exist_ok=False)
    file_hashes, attendance_runs, qr_runs, artifacts = {}, [], [], {"attendance": [], "qr_security": []}
    try:
        for seed in seeds:
            attendance_rows = _read_jsonl(source / f"attendance-seed-{seed}.jsonl")
            for protocol in ("temporal_future_events", "cold_start_unseen_citizens"):
                raw_path = source / f"attendance-{protocol}-LogisticRegression-seed-{seed}.joblib"
                result, written = _attendance_protocol(attendance_rows, output, protocol, seed, raw_path)
                attendance_runs.append({"seed": seed, "protocol": protocol, "methods": result})
                artifacts["attendance"].extend(written)

            qr_rows = _read_jsonl(source / f"qr_security-seed-{seed}.jsonl")
            qr_source_artifact = source / f"qr-IsolationForest-seed-{seed}.joblib"
            result, written = _qr(seed, qr_rows, qr_source_artifact, output)
            qr_runs.append({"seed": seed, "quantiles": result})
            artifacts["qr_security"].extend(written)
        for entries in artifacts.values():
            for item in entries:
                if item.get("file"):
                    file_hashes[item["file"]] = item["sha256"]

        aggregates = {}
        for protocol in ("temporal_future_events", "cold_start_unseen_citizens"):
            for method in ("raw", "sigmoid", "isotonic"):
                for metric in ("brier", "log_loss", "roc_auc", "pr_auc", "precision", "recall", "f1"):
                    aggregates[f"attendance.{protocol}.{method}.{metric}"] = _aggregate([
                        run["methods"][method]["test"].get(metric) for run in attendance_runs
                        if run["protocol"] == protocol])
                aggregates[f"attendance.{protocol}.{method}.ece"] = _aggregate([
                    run["methods"][method]["test"]["calibration"]["expected_calibration_error"]
                    for run in attendance_runs if run["protocol"] == protocol])
        for quantile in QR_QUANTILES:
            for metric in ("precision", "recall", "f1", "false_positive_rate", "alert_rate", "threshold"):
                aggregates[f"qr.q{int(quantile*100)}.{metric}"] = _aggregate([
                    (run["quantiles"][str(quantile)][metric] if metric != "threshold"
                     else run["quantiles"][str(quantile)]["threshold"]) for run in qr_runs])

        manifest = {
            "experiment_id": run_id, "origin": "synthetic", "generator_version": "3.10.0",
            "activation_allowed": False, "seeds": list(seeds), "phase3_9_reference": phase39_run_id,
            "phase3_9_manifest_sha256": _sha(source_manifest_path),
            "results": {"attendance": attendance_runs, "qr_security": qr_runs},
            "aggregates": aggregates, "artifacts": artifacts,
            "protocols": {
                "attendance": "existing Phase 3.9 temporal and cold-start groups; base classifier trained on train; calibration and threshold use validation; test is scoring only",
                "qr": "existing Phase 3.9 actor-disjoint temporal partitions; model fixed; q90/q95/q98 thresholds computed from validation expected/technical scores only",
                "capacity": "no optimization: validation/test subgroup sizes are inadequate for new segmented models",
                "organizer": "no optimization: k=2..5 metrics conflict and latent profiles are synthetic-only",
            },
            "candidate_policy": "report fixed raw/sigmoid/isotonic calibration methods and QR quantiles; no candidate is selected from test metrics",
            "limitations": [
                "All outcomes and behavior classes are synthetic; no result estimates real-world performance.",
                "Attendance high/low participation regimes are hidden from model features; calibration cannot recover unobserved scenario membership.",
                "QR unusual-behavior labels are not fraud labels; q thresholds do not replace business rules or human review.",
                "Capacity subgroup tests are small and do not justify event-size-specific models.",
            ],
        }
        report_path = output / "aggregate_report.json"
        report_path.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
        file_hashes[report_path.name] = _sha(report_path)
        module_path = Path(__file__).resolve()
        backend_root = module_path.parents[6]
        sources = [module_path, module_path.parents[1] / "phase3_9" / "phase3_9.py",
                   module_path.parents[1] / "phase2_2.py", module_path.parents[1] / "experiment.py",
                   *[Path(p).resolve() for p in extra_sources]]
        manifest["file_sha256"] = file_hashes
        manifest["source_sha256"] = {p.relative_to(backend_root).as_posix(): _sha(p)
                                     for p in sources if p.is_file() and p.is_relative_to(backend_root)}
        manifest["runtime"] = {"python": platform.python_version(), "numpy": np.__version__,
                               "scikit_learn": sklearn.__version__, "joblib": joblib.__version__}
        manifest_path = output / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
        (output / "manifest.sha256").write_text(f"{_sha(manifest_path)}  manifest.json\n", encoding="ascii")
        return output, manifest
    except Exception:
        # Preserve partial experimental outputs; never alter the source Phase 3.9 run.
        raise

