import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models


class StockagePrive(FileSystemStorage):
    """
    Les justificatifs (récépissé, JORT…) sont des documents personnels : ils ne sont PAS rangés dans
    MEDIA_ROOT, servi publiquement sous /media/, mais dans STOCKAGE_PRIVE_ROOT. Ils ne sont lisibles
    que par l'API (`GET /api/demandes-organisateur/<id>/justificatif/`), pour le demandeur et les admins.
    """

    @property
    def base_location(self):
        return self._value_or_setting(self._location, settings.STOCKAGE_PRIVE_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def url(self, name):
        raise NotImplementedError("Les justificatifs n'ont pas d'URL publique.")


def stockage_prive():
    return StockagePrive()


class DemandeOrganisateur(models.Model):
    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        INFOS = "infos", "Infos demandées"
        ACCEPTEE = "acceptee", "Acceptée"
        REFUSEE = "refusee", "Refusée"

    STATUTS_ACTIFS = (Statut.EN_ATTENTE, Statut.INFOS)

    utilisateur = models.ForeignKey("api.Utilisateur", on_delete=models.CASCADE, related_name="demandes_organisateur")
    nom_structure = models.CharField(max_length=200, blank=True)
    motif = models.TextField()
    justificatif = models.FileField(upload_to="justificatifs/%Y/%m/", storage=stockage_prive, null=True, blank=True)
    date_demande = models.DateTimeField(auto_now_add=True)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)
    date_traitement = models.DateTimeField(null=True, blank=True)
    traite_par = models.ForeignKey("api.Utilisateur", on_delete=models.SET_NULL, null=True, blank=True, related_name="demandes_organisateur_traitees")
    message_admin = models.TextField(blank=True)

    # Résultat de l'aide à la décision (analyse.py) : None tant que l'analyse n'est pas terminée.
    score_ia = models.PositiveSmallIntegerField(null=True, blank=True)
    analyse = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["-date_demande"]

    @property
    def est_active(self):
        return self.statut in self.STATUTS_ACTIFS

    def __str__(self):
        return f"{self.nom_structure or self.utilisateur} ({self.get_statut_display()})"
