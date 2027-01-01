"""Generate (or accept) a synthetic run, then train/evaluate isolated artifacts."""

from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.components.participation_intelligente.ml.synthetic.experiment import run_experiment
from api.components.participation_intelligente.ml.synthetic.generator import (
    generate_attendance, generate_capacity, generate_organizer_insights, generate_qr_security,
)
from api.components.participation_intelligente.ml.synthetic.storage import write_experiment


class Command(BaseCommand):
    help = "Run isolated synthetic-only model training and evaluation; never activates real predictors."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=20261231)
        parser.add_argument("--source-run", type=Path)
        parser.add_argument("--output-root", type=Path)

    def handle(self, *args, **options):
        root = (Path(settings.BASE_DIR) / "var" / "smart_participation").resolve()
        synthetic_root = root / "synthetic"
        experimental_root = root / "experimental" / "synthetic"
        if options["output_root"]:
            experimental_root = options["output_root"].resolve()
        if options["source_run"]:
            source = options["source_run"].resolve()
            if source.parent != synthetic_root:
                raise CommandError("Le run source doit se trouver directement sous var/smart_participation/synthetic.")
        else:
            seed = options["seed"]
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            source = synthetic_root / f"run-{stamp}-full-seed-{seed}"
            datasets = {
                "attendance": generate_attendance(seed=seed, events=100, participants_per_event=20, unknown_rate=0.12),
                "capacity": generate_capacity(seed=seed + 1, events=400),
                "qr_security": generate_qr_security(seed=seed + 2, groups=600, attempts_target=10000),
                "organizer_insights": generate_organizer_insights(seed=seed + 3, events=300),
            }
            try:
                write_experiment(source, datasets, seed=seed, parameters={"attendance_events": 100,
                    "participants_per_event": 20, "capacity_events": 400, "qr_groups": 600,
                    "qr_attempts_target": 10000, "insight_events": 300, "unknown_rate": 0.12})
            except (OSError, ValueError, FileExistsError) as error:
                raise CommandError(str(error)) from error
        output = experimental_root / f"run-{source.name.removeprefix('run-')}"
        try:
            report = run_experiment(source, output)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Expérience synthétique terminée: {output}"))
        self.stdout.write(f"Résultats et empreintes: {output / 'manifest.json'}")
        for name, result in report["results"].items():
            self.stdout.write(f"{name}: {result['input_rows']} lignes; train={result['partition']['train']['rows']}, "
                              f"validation={result['partition']['validation']['rows']}, test={result['partition']['test']['rows']}")

