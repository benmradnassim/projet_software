"""Run the isolated, multi-seed Phase 2.2 synthetic evaluation."""

from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.components.participation_intelligente.ml.synthetic.phase2_2 import (
    SEEDS,
    run_phase22,
)


class Command(BaseCommand):
    help = "Run Phase 2.2 synthetic-only experiments; no production model is activated."

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / "var" / "smart_participation"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"run-{stamp}-phase2_2-seeds-{SEEDS[0]}-{SEEDS[-1]}"
        try:
            output, manifest = run_phase22(root, run_id, extra_sources=(Path(__file__),))
        except (OSError, ValueError, KeyError, TypeError, AssertionError) as error:
            raise CommandError(str(error)) from error

        self.stdout.write(self.style.SUCCESS(f"Phase 2.2 synthétique terminée : {output}"))
        self.stdout.write(f"Manifeste : {output / 'manifest.json'}")
        self.stdout.write(f"Rapport : {output / 'aggregate_report.json'}")
        self.stdout.write(f"Empreinte détachée : {output / 'manifest.sha256'}")
        for model_name, result in manifest["results"].items():
            self.stdout.write(f"{model_name}: {len(result['runs'])} graines évaluées")
            for metric, values in result["aggregate"].items():
                self.stdout.write(
                    f"  {metric}: moyenne={values['mean']:.6f}; "
                    f"écart-type population={values['std_population']:.6f}; "
                    f"échantillon={values['std_sample']:.6f}"
                )
