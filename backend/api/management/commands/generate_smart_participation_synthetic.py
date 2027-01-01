"""Create isolated, reproducible synthetic datasets without touching Django data."""

from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.components.participation_intelligente.ml.synthetic.generator import (
    generate_attendance,
    generate_capacity,
    generate_organizer_insights,
    generate_qr_security,
)
from api.components.participation_intelligente.ml.synthetic.storage import write_experiment


class Command(BaseCommand):
    help = "Generate isolated synthetic Smart Participation datasets (no DB writes, no training)."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=20261231)
        parser.add_argument("--events", type=int, default=100)
        parser.add_argument("--participants-per-event", type=int, default=20)
        parser.add_argument("--qr-groups", type=int, default=600)
        parser.add_argument("--unknown-rate", type=float, default=0.12)
        parser.add_argument("--output", type=Path)

    def handle(self, *args, **options):
        seed = options["seed"]
        events = options["events"]
        participants = options["participants_per_event"]
        qr_groups = options["qr_groups"]
        unknown_rate = options["unknown_rate"]
        if events < 1 or participants < 1 or qr_groups < 1:
            raise CommandError("Les volumes doivent être strictement positifs.")
        if not 0 <= unknown_rate < 1:
            raise CommandError("--unknown-rate doit être compris entre 0 inclus et 1 exclu.")

        root = (Path(settings.BASE_DIR) / "var" / "smart_participation" / "synthetic").resolve()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output = options["output"] or root / f"run-{stamp}-seed-{seed}"
        output = output.resolve()
        if output.parent != root:
            raise CommandError(f"La sortie doit être directement sous le répertoire synthétique isolé: {root}")
        params = {"events": events, "participants_per_event": participants,
                  "qr_groups": qr_groups, "unknown_rate": unknown_rate}
        common_seed = seed
        datasets = {
            "attendance": generate_attendance(seed=common_seed, events=events,
                                               participants_per_event=participants, unknown_rate=unknown_rate),
            "capacity": generate_capacity(seed=common_seed + 1, events=max(30, events * 4)),
            "qr_security": generate_qr_security(seed=common_seed + 2, groups=qr_groups),
            "organizer_insights": generate_organizer_insights(seed=common_seed + 3, events=max(20, events * 3)),
        }
        try:
            manifest = write_experiment(output, datasets, seed=seed, parameters=params)
        except (OSError, ValueError, FileExistsError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Jeux synthétiques créés: {output}"))
        for name, details in manifest["datasets"].items():
            self.stdout.write(f"{name}: {details['records']} lignes")
        self.stdout.write(f"Manifeste: {output / 'manifest.json'}")

