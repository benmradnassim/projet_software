import unicodedata
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from api.models import Campagne, Don, DonMateriel


def _normaliser(value):
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in normalized if not unicodedata.combining(char)).casefold().strip()


def _besoins(campagne):
    result = {}
    for row in campagne.besoins or []:
        if isinstance(row, dict):
            article = row.get("libelle", row.get("article", ""))
            objectif = row.get("objectif", row.get("quantite", 0))
            recu = row.get("recu", 0)
        elif isinstance(row, (list, tuple)) and len(row) >= 2:
            article, objectif = row[0], row[1]
            recu = 0
        else:
            continue
        try:
            remaining = max(0, int(objectif) - int(recu or 0))
        except (TypeError, ValueError):
            continue
        key = _normaliser(article)
        if key and remaining:
            result[key] = result.get(key, 0) + remaining
    return result


def _lignes(don):
    result = defaultdict(int)
    for row in don.articles or []:
        key = _normaliser(row.get("article", row.get("libelle", "")))
        try:
            quantity = int(row.get("quantite", 0))
        except (TypeError, ValueError):
            continue
        if key and quantity > 0:
            result[key] += quantity
    return result


@transaction.atomic
def affecter_dons_financiers_en_attente():
    aujourd_hui = timezone.localdate()
    campagnes = list(
        Campagne.objects.select_for_update()
        .filter(statut=Campagne.Statut.EN_COURS, date_fin__gte=aujourd_hui)
        .order_by("date_fin", "pk")
    )
    if not campagnes:
        return

    reserves = {
        row["campagne_id"]: row["montant"] or Decimal("0")
        for row in Don.objects.filter(
            campagne__in=campagnes,
            statut=Don.Statut.EN_ATTENTE,
        )
        .values("campagne_id")
        .annotate(montant=Sum("montant"))
    }
    dons = Don.objects.select_for_update().filter(
        campagne__isnull=True,
        affectation_automatique=True,
        statut=Don.Statut.EN_ATTENTE,
    ).order_by("date_don", "pk")

    for don in dons:
        for campagne in campagnes:
            restant = campagne.objectif_montant - campagne.montant_collecte - reserves.get(campagne.pk, Decimal("0"))
            if restant >= don.montant:
                don.campagne = campagne
                don.save(update_fields=["campagne"])
                reserves[campagne.pk] = reserves.get(campagne.pk, Decimal("0")) + don.montant
                break


@transaction.atomic
def affecter_dons_materiels_en_attente():
    aujourd_hui = timezone.localdate()
    campagnes = list(
        Campagne.objects.select_for_update()
        .filter(statut=Campagne.Statut.EN_COURS, date_fin__gte=aujourd_hui)
        .order_by("date_fin", "pk")
    )
    if not campagnes:
        return

    restant_par_campagne = {campagne.pk: _besoins(campagne) for campagne in campagnes}
    deja_affectes = DonMateriel.objects.filter(
        campagne__in=campagnes,
        statut__in=[DonMateriel.Statut.EN_ATTENTE, DonMateriel.Statut.CONFIRME],
    ).order_by("date_don", "pk")
    for don in deja_affectes:
        restants = restant_par_campagne[don.campagne_id]
        for article, quantity in _lignes(don).items():
            restants[article] = max(0, restants.get(article, 0) - quantity)

    dons = DonMateriel.objects.select_for_update().filter(
        campagne__isnull=True,
        affectation_automatique=True,
        statut=DonMateriel.Statut.EN_ATTENTE,
    ).order_by("date_don", "pk")
    for don in dons:
        lignes = _lignes(don)
        if not lignes:
            continue
        for campagne in campagnes:
            restants = restant_par_campagne[campagne.pk]
            if all(restants.get(article, 0) >= quantity for article, quantity in lignes.items()):
                don.campagne = campagne
                don.save(update_fields=["campagne"])
                for article, quantity in lignes.items():
                    restants[article] -= quantity
                break


def affecter_dons_en_attente():
    affecter_dons_financiers_en_attente()
    affecter_dons_materiels_en_attente()
