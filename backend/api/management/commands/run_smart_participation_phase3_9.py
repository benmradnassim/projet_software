"""Run the versioned Phase 3.9 robustness extension of the synthetic lab."""

from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.components.participation_intelligente.ml.synthetic.phase3_9.phase3_9 import (
    SEEDS, run_phase39,
)


class Command(BaseCommand):
    help = "Run Phase 3.9 synthetic-only robustness comparisons; never activates models."

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / "var" / "smart_participation"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"run-{stamp}-phase3_9-seeds-{SEEDS[0]}-{SEEDS[-1]}"
        try:
            output, manifest = run_phase39(root, run_id, extra_sources=(Path(__file__),))
        except (OSError, ValueError, KeyError, TypeError, AssertionError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Phase 3.9 expérimentale terminée : {output}"))
        self.stdout.write(f"Manifeste : {output / 'manifest.json'}")
        self.stdout.write(f"Rapport : {output / 'aggregate_report.json'}")
        self.stdout.write(f"Empreinte détachée : {output / 'manifest.sha256'}")
        for name, runs in manifest["results"].items():
            self.stdout.write(f"{name} : {len(runs)} graines; artefacts={len(manifest['artifacts'][name])}")

