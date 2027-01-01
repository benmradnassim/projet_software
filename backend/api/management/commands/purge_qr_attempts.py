from django.core.management.base import BaseCommand

from api.components.participation_intelligente.services import purge_expired_qr_attempts


class Command(BaseCommand):
    help = "Supprime les journaux de tentatives QR au-delà de la durée de conservation configurée."

    def handle(self, *args, **options):
        deleted = purge_expired_qr_attempts()
        self.stdout.write(self.style.SUCCESS(f"{deleted} tentative(s) QR expirée(s) supprimée(s)."))
