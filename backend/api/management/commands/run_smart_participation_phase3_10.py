"""Run validation-only Phase 3.10 calibration and QR threshold comparisons."""

from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.components.participation_intelligente.ml.synthetic.phase3_10.phase3_10 import (
    SEEDS, run_phase310,
)


class Command(BaseCommand):
    help = "Run Phase 3.10 synthetic-only calibration and QR threshold experiments."

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / "var" / "smart_participation"
        source_root = root / "experimental" / "synthetic" / "phase3_9"
        source_runs = sorted(p for p in source_root.glob("run-*") if (p / "manifest.json").is_file())
        if not source_runs:
            raise CommandError("No Phase 3.9 synthetic source run with a manifest was found.")
        source = source_runs[-1]
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"run-{stamp}-phase3_10-seeds-{SEEDS[0]}-{SEEDS[-1]}"
        try:
            output, manifest = run_phase310(root, run_id, source.name, extra_sources=(Path(__file__),))
        except (OSError, ValueError, KeyError, TypeError, AssertionError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Phase 3.10 terminée : {output}"))
        self.stdout.write(f"Référence Phase 3.9 : {source}")
        self.stdout.write(f"Manifeste : {output / 'manifest.json'}")
        self.stdout.write(f"Rapport : {output / 'aggregate_report.json'}")
        self.stdout.write(f"Empreinte détachée : {output / 'manifest.sha256'}")
        for key, value in manifest["aggregates"].items():
            self.stdout.write(f"{key}: moyenne={value['mean']}; écart-type={value['std_population']}")

