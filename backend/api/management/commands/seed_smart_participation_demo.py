"""Safely import a bounded sample of the Phase 4 synthetic lab into SQLite."""

from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.components.participation_intelligente.demo import (
    DEMO_PASSWORD,
    PRIMARY_CITIZEN_EMAIL,
    PRIMARY_ORGANIZER_EMAIL,
    import_synthetic_demo_run,
)


def _make_verified_backup():
    database = settings.DATABASES["default"]
    source = Path(database["NAME"]).resolve()
    expected = (Path(settings.BASE_DIR) / "db.sqlite3").resolve()
    if database.get("ENGINE") != "django.db.backends.sqlite3" or source != expected:
        raise CommandError(f"La base configurée n'est pas backend/db.sqlite3 : {source}")
    if not source.is_file():
        raise CommandError(f"Base SQLite introuvable : {source}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = source.with_name(f"db.sqlite3.pre-smart-participation-demo-{stamp}.bak")
    try:
        with backup.open("xb"):
            pass
        source_uri = f"file:{source.as_posix()}?mode=ro"
        source_db = sqlite3.connect(source_uri, uri=True, timeout=30)
        backup_db = sqlite3.connect(backup, timeout=30)
        try:
            source_db.backup(backup_db)
            check = backup_db.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise CommandError(f"La sauvegarde SQLite n'est pas intègre : {check}")
            source_pages = source_db.execute("PRAGMA page_count").fetchone()[0]
            backup_pages = backup_db.execute("PRAGMA page_count").fetchone()[0]
            if source_pages != backup_pages:
                raise CommandError(f"Nombre de pages incohérent : source={source_pages}, sauvegarde={backup_pages}")
            backup_db.commit()
        finally:
            source_db.close()
            backup_db.close()
        if backup.stat().st_size == 0:
            raise CommandError("La sauvegarde SQLite est vide.")
        digest = hashlib.sha256(backup.read_bytes()).hexdigest()
        return backup, digest, source_pages, backup_pages
    except Exception:
        # Keep any partial backup for inspection; never replace an existing file.
        raise


class Command(BaseCommand):
    help = "Importe des données synthétiques AI Smart Participation en provenance demo, sans toucher aux données réelles."

    def add_arguments(self, parser):
        parser.add_argument("--run", dest="source_run", default=None,
                            help="Dossier run Phase 4 sous var/smart_participation/experimental/synthetic/phase4_data.")
        parser.add_argument("--events-per-seed", type=int, default=20)
        parser.add_argument("--clean", action="store_true",
                            help="Supprime d'abord uniquement les événements/campagnes marqués par cet importeur.")

    def handle(self, *args, **options):
        base = Path(settings.BASE_DIR).resolve()
        allowed_root = (base / "var" / "smart_participation" / "experimental" / "synthetic" / "phase4_data").resolve()
        if options["source_run"]:
            source = Path(options["source_run"])
            if not source.is_absolute():
                source = base / source
            source = source.resolve()
        else:
            runs = sorted((path for path in allowed_root.glob("run-*") if path.is_dir()),
                          key=lambda path: path.name, reverse=True)
            if not runs:
                raise CommandError("Aucun run Phase 4 n'est disponible. Générez d'abord les JSONL synthétiques.")
            source = runs[0].resolve()
        if not source.is_relative_to(allowed_root):
            raise CommandError("Le run source doit rester sous le laboratoire synthétique Phase 4.")
        try:
            backup, backup_hash, source_pages, backup_pages = _make_verified_backup()
            result = import_synthetic_demo_run(
                source,
                events_per_seed=options["events_per_seed"],
                clean=options["clean"],
            )
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS("Import synthétique terminé; provenance=demo uniquement."))
        self.stdout.write(f"Sauvegarde vérifiée : {backup} · {backup.stat().st_size} octets · SHA-256 {backup_hash} · pages {source_pages}/{backup_pages}")
        self.stdout.write(f"Run source : {source}")
        self.stdout.write(f"Objets : {result['objects']}")
        self.stdout.write(f"Comptes créés : {result['created_users']}; nettoyage : {result['cleaned']}")
        self.stdout.write(f"Noms et prénoms démo actualisés : {result.get('display_names_updated', 0)}")
        self.stdout.write("Aucune donnée réelle/unknown n'a été modifiée; aucun modèle réel n'a été activé.")
        self.stdout.write(f"Organisateur démo : {PRIMARY_ORGANIZER_EMAIL} · mot de passe initial : {DEMO_PASSWORD}")
        self.stdout.write(f"Citoyen démo : {PRIMARY_CITIZEN_EMAIL} · mot de passe initial : {DEMO_PASSWORD}")
