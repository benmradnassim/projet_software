"""Generate a large synthetic-only dataset run inside the existing lab."""

from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.components.participation_intelligente.ml.synthetic.phase4_dataset import (
    SEEDS,
    run_phase4_dataset,
)


class Command(BaseCommand):
    help = "Create linked, multi-seed synthetic datasets for the four AI Smart Participation modules."

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / "var" / "smart_participation"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        run_id = f"run-{stamp}-phase4-data-seeds-{SEEDS[0]}-{SEEDS[-1]}"
        try:
            output, manifest = run_phase4_dataset(root, run_id, extra_sources=(Path(__file__),))
        except (OSError, ValueError, KeyError, TypeError, AssertionError) as error:
            raise CommandError(str(error)) from error

        self.stdout.write(self.style.SUCCESS(f"Données synthétiques Phase 4 créées : {output}"))
        self.stdout.write(f"Manifeste : {output / 'manifest.json'}")
        self.stdout.write(f"Rapport agrégé : {output / 'aggregate_report.json'}")
        self.stdout.write(f"Empreinte détachée : {output / 'manifest.sha256'}")
        for filename, details in manifest["file_sha256"].items():
            self.stdout.write(f"{filename}: {details['records']} lignes, sha256={details['sha256']}")
        self.stdout.write("Entraînement : non effectué ; activation : non effectuée.")
