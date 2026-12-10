import uuid

from django.db import models


def code_depot():
    return f"MAT-{uuid.uuid4().hex[:12].upper()}"

class Don(models.Model):
    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        CONFIRME = "confirme", "Confirmé"
        REFUSE = "refuse", "Refusé"
        REMBOURSE = "rembourse", "Remboursé"

    class ModePaiement(models.TextChoices):
        CARTE = "carte", "Carte bancaire"
        VIREMENT = "virement", "Virement"
        D17 = "d17", "D17"
        ESPECES = "especes", "Espèces"

    donateur = models.ForeignKey("api.Utilisateur", on_delete=models.PROTECT, related_name="dons")
    campagne = models.ForeignKey("api.Campagne", on_delete=models.PROTECT, null=True, blank=True, related_name="dons")
    montant = models.DecimalField(max_digits=12, decimal_places=3)
    date_don = models.DateTimeField(auto_now_add=True)
    mode_paiement = models.CharField(max_length=12, choices=ModePaiement.choices)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)
    reference_paiement = models.CharField(max_length=100, blank=True)
    affectation_automatique = models.BooleanField(default=False)
    verifie_le = models.DateTimeField(null=True, blank=True)
    verifie_par = models.ForeignKey(
        "api.Utilisateur",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dons_verifies",
    )
    commentaire_verification = models.TextField(blank=True, default="")


class DonMateriel(models.Model):
    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        CONFIRME = "confirme", "Réceptionné"
        REFUSE = "refuse", "Refusé"

    class Remise(models.TextChoices):
        POINT = "point", "Point de collecte"
        EVENEMENT = "event", "Événement"
        POSTE = "post", "Envoi postal"

    donateur = models.ForeignKey("api.Utilisateur", on_delete=models.PROTECT, related_name="dons_materiels")
    campagne = models.ForeignKey(
        "api.Campagne",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="dons_materiels",
    )
    articles = models.JSONField(default=list)
    quantite_total = models.PositiveIntegerField(default=0)
    etat = models.CharField(max_length=30)
    remise = models.CharField(max_length=12, choices=Remise.choices)
    creneau = models.CharField(max_length=100, blank=True)
    code = models.CharField(max_length=16, unique=True, default=code_depot)
    date_don = models.DateTimeField(auto_now_add=True)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)
    affectation_automatique = models.BooleanField(default=False)
    verifie_le = models.DateTimeField(null=True, blank=True)
    verifie_par = models.ForeignKey(
        "api.Utilisateur",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dons_materiels_verifies",
    )
    commentaire_verification = models.TextField(blank=True, default="")
