"""Run the isolated five-seed Phase 2.1 synthetic experiment."""

from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.components.participation_intelligente.ml.synthetic.phase2_1 import (
    SEEDS,
    run_phase21,
)


class Command(BaseCommand):
    help = "Evaluate Phase 2.1 candidate models on isolated synthetic datasets."

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / "var" / "smart_participation"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"run-{stamp}-phase2_1-seeds-{SEEDS[0]}-{SEEDS[-1]}"
        try:
            output, manifest = run_phase21(root, run_id)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise CommandError(str(error)) from error

        self.stdout.write(self.style.SUCCESS(f"Phase 2.1 terminée : {output}"))
        self.stdout.write(f"Manifeste : {output / 'manifest.json'}")
        self.stdout.write(f"Rapport agrégé : {output / 'aggregate_report.json'}")
        for model_name, result in manifest["results"].items():
            self.stdout.write(f"{model_name}: {len(result['runs'])} graines évaluées")
            for metric, values in result["aggregate"].items():
                self.stdout.write(
                    f"  {metric}: moyenne={values['mean']:.6f}; "
                    f"écart-type={values['std_population']:.6f}"
                )
