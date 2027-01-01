import uuid

from django.db import models
from django.db.models import Q
from django.core.validators import RegexValidator
from api.components.provenance import ProvenanceTrackedModel

class DemandeParticipationCampagne(ProvenanceTrackedModel):
    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        ACCEPTEE = "acceptee", "Acceptée"
        REFUSEE = "refusee", "Refusée"
        ANNULEE = "annulee", "Annulée"

    utilisateur = models.ForeignKey("api.Utilisateur", on_delete=models.CASCADE, related_name="participations_campagnes")
    campagne = models.ForeignKey("api.Campagne", on_delete=models.CASCADE, related_name="demandes_participation")
    date_demande = models.DateTimeField(auto_now_add=True)
    type = models.CharField(max_length=50, default="benevole")
    motif = models.TextField(blank=True)
    nom = models.CharField(max_length=100, blank=True, default="")
    prenom = models.CharField(max_length=100, blank=True, default="")
    telephone = models.CharField(
        max_length=30,
        validators=[RegexValidator(r"^(?:\+216\s*)?(?:\d{2}\s?\d{3}\s?\d{3})$", "Numéro tunisien invalide.")],
        blank=True,
        default="",
    )
    cin = models.CharField(
        max_length=8,
        validators=[RegexValidator(r"^\d{8}$", "Le CIN doit contenir exactement 8 chiffres.")],
        blank=True,
        default="",
    )
    adresse = models.CharField(max_length=255, blank=True, default="")
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)
    date_traitement = models.DateTimeField(null=True, blank=True, editable=False, db_index=True)
    code_qr = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    date_arrivee = models.DateTimeField(null=True, blank=True)
    points_attribues = models.BooleanField(default=False, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["utilisateur", "campagne"],
                condition=~Q(statut="annulee"),
                name="unique_participation_campagne",
            )
        ]

    def provenance_sources(self):
        return (self.utilisateur, self.campagne)
