"""Train independent candidates; persist only modules that pass their gates."""

import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn
import sys

from django.core.management.base import BaseCommand
from django.conf import settings

from api.components.participation_intelligente.ml import attendance, capacity, organizer_insights, qr_security

EXPERIMENTAL_ROOT = Path(settings.BASE_DIR) / "var" / "smart_participation" / "experimental" / "real"


class Command(BaseCommand):
    help = "Evaluate Smart Participation ML candidates from real, non-demo Django data."

    def handle(self, *args, **options):
        run_id = "run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        run_dir = EXPERIMENTAL_ROOT / run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        reports = {}
        datasets = {}
        candidates = {}

        attendance_data = attendance.extract_dataset()
        model, evaluation = attendance.evaluate_and_train(attendance_data)
        reports["attendance"] = {"dataset": attendance_data["summary"], "evaluation": evaluation}
        datasets["attendance"] = attendance_data["samples"]
        candidates["attendance"] = model

        capacity_data = capacity.extract_dataset()
        model, evaluation = capacity.evaluate_and_train(capacity_data)
        reports["capacity"] = {"events": len(capacity_data), "evaluation": evaluation}
        datasets["capacity"] = capacity_data
        candidates["capacity"] = model

        qr_data = qr_security.extract_dataset()
        model, evaluation = qr_security.fit_candidate(qr_data)
        reports["qr_security"] = {"attempts": qr_data["attempts"], "groups": qr_data["groups"],
                                  "evaluation": evaluation,
                                  "candidate_returned": model is not None,
                                  "application_activated": False}
        datasets["qr_security"] = qr_data["samples"]
        candidates["qr_security"] = model

        insight_data = organizer_insights.extract_dataset()
        model, evaluation = organizer_insights.evaluate_and_train(insight_data)
        reports["organizer_insights"] = {"events": len(insight_data), "evaluation": evaluation}
        datasets["organizer_insights_pre_event"] = insight_data
        datasets["organizer_insights_retrospective"] = organizer_insights.extract_retrospective_dataset()
        candidates["organizer_insights"] = model

        dataset_manifest = {}
        for name, rows in datasets.items():
            path = run_dir / f"{name}.jsonl"
            payload = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + "\n" for row in rows).encode("utf-8")
            path.write_bytes(payload)
            dataset_manifest[name] = {
                "path": path.name,
                "rows": len(rows),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "personal_identifiers_exported": False,
            }

        source_paths = {
            "training_command": Path(__file__),
            "attendance": Path(attendance.__file__),
            "capacity": Path(capacity.__file__),
            "qr_security": Path(qr_security.__file__),
            "organizer_insights": Path(organizer_insights.__file__),
        }
        source_hashes = {
            name: hashlib.sha256(path.read_bytes()).hexdigest()
            for name, path in source_paths.items()
        }
        candidate_artifacts = {}
        for name, candidate in candidates.items():
            if candidate is None:
                continue
            artifact_path = run_dir / f"{name}.joblib"
            joblib.dump(candidate, artifact_path, compress=3)
            candidate_artifacts[name] = {
                "path": artifact_path.name,
                "sha256": hashlib.sha256(artifact_path.read_bytes()).hexdigest(),
                "validated": bool(reports[name]["evaluation"].get("validated")),
                "application_activated": False,
            }

        manifest = {
            "run_id": run_id,
            "origin": "real_django_extractors",
            "synthetic_data_used": False,
            "training_performed": any(candidate is not None for candidate in candidates.values()),
            "activation_performed": False,
            "artifacts_installed_in_application": False,
            "python_version": sys.version,
            "numpy_version": np.__version__,
            "scikit_learn_version": sklearn.__version__,
            "random_state": 42,
            "source_sha256": source_hashes,
            "datasets": dataset_manifest,
            "candidate_artifacts": candidate_artifacts,
            "reports": reports,
            "decision": "experimental_only; no application activation",
        }
        manifest_path = run_dir / "manifest.json"
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, sort_keys=True, default=str, indent=2).encode("utf-8")
        manifest_path.write_bytes(manifest_bytes)
        (run_dir / "manifest.sha256").write_text(hashlib.sha256(manifest_bytes).hexdigest() + "\n", encoding="ascii")

        self.stdout.write(json.dumps({"run_dir": str(run_dir), "manifest": manifest}, ensure_ascii=False, default=str, indent=2))

    @staticmethod
    def _metadata(name, data_summary, evaluation):
        return {
            "module": name,
            "version": "1.0.0",
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "validated": True,
            "data_summary": data_summary,
            "evaluation": evaluation,
            "random_state": 42,
        }

