"""Adaptateur en lecture seule entre les modèles Django et le recommandeur."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from django.db.models import Count, F, Q, QuerySet
from django.utils import timezone

from api.components.provenance import DataProvenance

from api.models import (
    Campagne,
    DemandeParticipationCampagne,
    DemandeParticipationEvenement,
    Evenement,
)

from .algorithm import HybridRecommender
from .model_persistence import load_model_artifact
from .models import RecommendationImpression, RecommendationInterest


@dataclass(frozen=True)
class HistoricalCatalogResult:
    items: tuple[dict[str, str], ...]
    cutoff: datetime
    excluded_unverifiable: int
    exclusion_reason: str


def has_validated_django_provenance(recommender: HybridRecommender) -> bool:
    """Only a signed, explicitly validated Django artifact is deployable."""
    provenance = recommender.artifact_provenance_
    return (
        recommender.artifact_signature_valid_
        and provenance.get("origin") == "django"
        and provenance.get("stage") == "validated"
        and all(
            isinstance(provenance.get(key), str)
            and provenance[key].strip()
            for key in (
                "dataset_fingerprint",
                "training_cutoff",
                "training_run_id",
            )
        )
    )


def _normaliser_cle(value: str | None) -> str:
    if not value:
        return ""
    texte = unicodedata.normalize("NFKD", value.strip().casefold())
    sans_accents = "".join(
        caractere
        for caractere in texte
        if not unicodedata.combining(caractere)
    )
    return re.sub(r"\s+", " ", sans_accents)


def _periode_pour_date(jour: date) -> str:
    if jour.month in (12, 1, 2):
        return "hiver"
    if jour.month in (3, 4, 5):
        return "printemps"
    if jour.month in (6, 7, 8):
        return "ete"
    return "automne"


def _date_aware(value: datetime | date | None) -> datetime:
    if value is None:
        resultat = timezone.now()
    elif isinstance(value, datetime):
        resultat = value
    elif isinstance(value, date):
        resultat = datetime.combine(value, time.min)
    else:
        raise ValueError("La date de référence doit être une date ou un datetime.")
    if timezone.is_naive(resultat):
        resultat = timezone.make_aware(resultat, timezone.get_current_timezone())
    return resultat


def campagne_vers_objet(campagne: Campagne) -> dict[str, str]:
    """Convertit une campagne vers la liste blanche du HybridFeatureBuilder."""
    return {
        "id": f"campagne:{campagne.pk}",
        "type_objet": "campagne",
        "titre": campagne.titre,
        "description": campagne.description,
        "theme": _normaliser_cle(campagne.categorie),
        "ville": _normaliser_cle(campagne.ville),
        "periode": _periode_pour_date(campagne.date_debut),
    }


def evenement_vers_objet(evenement: Evenement) -> dict[str, str]:
    """Convertit un événement; sa catégorie vient de la campagne liée si présente."""
    date_locale = timezone.localtime(evenement.date_evenement).date()
    campagne = evenement.campagne
    theme = campagne.categorie if campagne is not None else ""
    return {
        "id": f"evenement:{evenement.pk}",
        "type_objet": "evenement",
        "titre": evenement.titre,
        "description": evenement.description,
        "theme": _normaliser_cle(theme),
        "ville": _normaliser_cle(evenement.ville),
        "periode": _periode_pour_date(date_locale),
    }


class DjangoRecommendationAdapter:
    """Charge uniquement les champs nécessaires au moteur, sans écrire en base."""

    def load_feature_catalog(self) -> list[dict[str, str]]:
        """Alias conservé pour le catalogue courant utilisé à l'inférence."""
        return self.load_current_feature_catalog()

    def load_current_feature_catalog(
        self, data_provenance: str | None = None
    ) -> list[dict[str, str]]:
        """Charge les objets courants admissibles ou nécessaires aux profils."""
        campagnes_historique = (
            DemandeParticipationCampagne.objects.order_by()
            .values_list("campagne_id", flat=True)
            .distinct()
        )
        evenements_historique = (
            DemandeParticipationEvenement.objects.order_by()
            .values_list("evenement_id", flat=True)
            .distinct()
        )
        campagnes = Campagne.objects.filter(
            Q(statut=Campagne.Statut.EN_COURS)
            | Q(pk__in=campagnes_historique)
        ).order_by("pk")
        evenements = (
            Evenement.objects.filter(
                Q(statut=Evenement.Statut.PLANIFIE)
                | Q(pk__in=evenements_historique)
            )
            .select_related("campagne")
            .order_by("pk")
        )
        if data_provenance in DataProvenance.values:
            campagnes = campagnes.filter(data_provenance=data_provenance)
            evenements = evenements.filter(data_provenance=data_provenance)
        return [
            *(campagne_vers_objet(campagne) for campagne in campagnes),
            *(evenement_vers_objet(evenement) for evenement in evenements),
        ]

    def load_user_interests(self, utilisateur_id: Any) -> list[str]:
        return list(
            RecommendationInterest.objects.filter(user_id=utilisateur_id)
            .order_by("key")
            .values_list("key", flat=True)
        )

    def load_historical_feature_catalog(
        self,
        cutoff: datetime | date,
    ) -> HistoricalCatalogResult:
        """N'inclut que les objets dont la disponibilité au cutoff est démontrable."""
        reference = _date_aware(cutoff)
        cutoff_date = timezone.localtime(reference).date()
        campagnes = list(
            Campagne.objects.filter(
                date_publication__isnull=False,
                date_publication__lte=reference,
                modifie_le__lte=reference,
                statut=Campagne.Statut.EN_COURS,
                date_debut__lte=cutoff_date,
                date_fin__gte=cutoff_date,
            ).order_by("pk")
        )
        evenements = list(
            Evenement.objects.filter(
                date_publication__isnull=False,
                date_publication__lte=reference,
                modifie_le__lte=reference,
                statut=Evenement.Statut.PLANIFIE,
                date_evenement__gt=reference,
            )
            .exclude(
                pk__in=DemandeParticipationEvenement.objects.filter(
                    date_demande__lte=reference,
                ).values("evenement_id")
            )
            .select_related("campagne")
            .order_by("pk")
        )
        nombre_objets = Campagne.objects.count() + Evenement.objects.count()
        items = (
            *(campagne_vers_objet(campagne) for campagne in campagnes),
            *(evenement_vers_objet(evenement) for evenement in evenements),
        )
        exclus = nombre_objets - len(items)
        return HistoricalCatalogResult(
            items=items,
            cutoff=reference,
            excluded_unverifiable=exclus,
            exclusion_reason=(
                "L'historique de disponibilité manque pour les objets sans date "
                "de publication, modifiés après le cutoff, ou dont la disponibilité "
                "ne peut pas être établie. "
                "Les événements avec des demandes antérieures au cutoff sont "
                "exclus car l'historique des décisions de participation manque."
            ),
        )

    def load_positive_interactions(
        self,
        as_of: datetime | date | None = None,
    ) -> list[dict[str, Any]]:
        """Transforme les demandes explicites et présences vérifiées en signaux positifs."""
        cutoff = _date_aware(as_of)
        lignes: list[dict[str, Any]] = []

        impressions = list(
            RecommendationImpression.objects.filter(
                user__is_demo=False,
                user__data_provenance=DataProvenance.REAL,
                shown_at__lte=cutoff,
                shown_at__gte=cutoff - timezone.timedelta(days=30),
            ).filter(
                Q(campaign__data_provenance=DataProvenance.REAL)
                | Q(event__data_provenance=DataProvenance.REAL)
            ).only("id", "user_id", "campaign_id", "event_id", "shown_at")
        )

        def associer_impressions(
            utilisateur_id: str,
            objet_id: str,
            date_interaction: datetime,
        ) -> list[int]:
            type_objet, raw_id = objet_id.split(":", 1)
            object_id = int(raw_id)
            return [
                impression.pk
                for impression in impressions
                if str(impression.user_id) == utilisateur_id
                and impression.shown_at <= date_interaction
                and impression.shown_at >= date_interaction - timezone.timedelta(days=30)
                and (
                    impression.campaign_id == object_id
                    if type_objet == "campagne"
                    else impression.event_id == object_id
                )
            ]

        def ajouter_signal(
            utilisateur_id: str,
            objet_id: str,
            date_interaction: datetime,
            force_signal: str,
        ) -> None:
            lignes.append(
                {
                    "utilisateur_id": utilisateur_id,
                    "objet_id": objet_id,
                    "date_interaction": date_interaction,
                    "label": 1,
                    "force_signal": force_signal,
                    "impression_ids": associer_impressions(
                        utilisateur_id, objet_id, date_interaction
                    ),
                }
            )

        demandes_campagnes = (
            DemandeParticipationCampagne.objects.filter(
                utilisateur__is_demo=False,
                utilisateur__data_provenance=DataProvenance.REAL,
                campagne__data_provenance=DataProvenance.REAL,
                data_provenance=DataProvenance.REAL,
                date_demande__lte=cutoff,
                statut__in=[
                    DemandeParticipationCampagne.Statut.EN_ATTENTE,
                    DemandeParticipationCampagne.Statut.ACCEPTEE,
                ],
            )
            .order_by()
            .values(
                "utilisateur_id",
                "campagne_id",
                "date_demande",
                "date_arrivee",
                "date_traitement",
                "statut",
            )
        )
        for demande in demandes_campagnes:
            utilisateur_id = str(demande["utilisateur_id"])
            objet_id = f"campagne:{demande['campagne_id']}"
            ajouter_signal(utilisateur_id, objet_id, demande["date_demande"], "demande_positive")
            date_traitement = demande.get("date_traitement")
            if date_traitement is not None and date_traitement <= cutoff:
                ajouter_signal(utilisateur_id, objet_id, date_traitement, "participation_acceptee")
            arrivee = demande["date_arrivee"]
            if demande["statut"] == DemandeParticipationCampagne.Statut.ACCEPTEE and arrivee is not None and arrivee <= cutoff:
                ajouter_signal(utilisateur_id, objet_id, arrivee, "presence_verifiee")

        demandes_evenements = (
            DemandeParticipationEvenement.objects.filter(
                utilisateur__is_demo=False,
                utilisateur__data_provenance=DataProvenance.REAL,
                evenement__data_provenance=DataProvenance.REAL,
                data_provenance=DataProvenance.REAL,
                date_demande__lte=cutoff,
                statut__in=[
                    DemandeParticipationEvenement.Statut.EN_ATTENTE,
                    DemandeParticipationEvenement.Statut.ACCEPTEE,
                ],
            )
            .order_by()
            .values(
                "utilisateur_id",
                "evenement_id",
                "date_demande",
                "date_arrivee",
                "date_traitement",
                "statut",
            )
        )
        for demande in demandes_evenements:
            utilisateur_id = str(demande["utilisateur_id"])
            objet_id = f"evenement:{demande['evenement_id']}"
            ajouter_signal(utilisateur_id, objet_id, demande["date_demande"], "demande_positive")
            date_traitement = demande["date_traitement"]
            if date_traitement is not None and date_traitement <= cutoff:
                ajouter_signal(utilisateur_id, objet_id, date_traitement, "participation_acceptee")
            arrivee = demande["date_arrivee"]
            if demande["statut"] == DemandeParticipationEvenement.Statut.ACCEPTEE and arrivee is not None and arrivee <= cutoff:
                ajouter_signal(utilisateur_id, objet_id, arrivee, "presence_verifiee")

        lignes.sort(
            key=lambda ligne: (
                ligne["date_interaction"],
                ligne["utilisateur_id"],
                ligne["objet_id"],
                ligne["force_signal"],
            )
        )
        return lignes

    def load_candidate_items(
        self,
        utilisateur_id: Any,
        as_of: datetime | date | None = None,
        data_provenance: str | None = None,
    ) -> list[dict[str, str]]:
        """Retourne les candidats ouverts que cet utilisateur peut encore rejoindre."""
        maintenant = _date_aware(as_of)
        aujourd_hui = timezone.localdate(maintenant)

        campagnes: QuerySet[Campagne] = Campagne.objects.filter(
            statut=Campagne.Statut.EN_COURS,
            date_debut__lte=aujourd_hui,
            date_fin__gte=aujourd_hui,
        ).exclude(organisateur_id=utilisateur_id)
        if data_provenance in DataProvenance.values:
            campagnes = campagnes.filter(data_provenance=data_provenance)
        demandes_campagne_actives = (
            DemandeParticipationCampagne.objects.filter(
                utilisateur_id=utilisateur_id,
            )
            .exclude(statut=DemandeParticipationCampagne.Statut.ANNULEE)
            .order_by()
            .values("campagne_id")
        )
        campagnes = campagnes.exclude(pk__in=demandes_campagne_actives).order_by("pk")

        evenements: QuerySet[Evenement] = (
            Evenement.objects.filter(
                statut=Evenement.Statut.PLANIFIE,
                date_evenement__gte=maintenant,
            )
            .exclude(organisateur_id=utilisateur_id)
            .annotate(
                _nombre_acceptes=Count(
                    "demandes_participation",
                    filter=Q(
                        demandes_participation__statut=(
                            DemandeParticipationEvenement.Statut.ACCEPTEE
                        )
                    ),
                    distinct=True,
                )
            )
            .filter(_nombre_acceptes__lt=F("capacite"))
        )
        if data_provenance in DataProvenance.values:
            evenements = evenements.filter(data_provenance=data_provenance)
        demandes_evenement = (
            DemandeParticipationEvenement.objects.filter(
                utilisateur_id=utilisateur_id,
            )
            .order_by()
            .values("evenement_id")
        )
        evenements = (
            evenements.exclude(pk__in=demandes_evenement)
            .select_related("campagne")
            .order_by("date_evenement", "pk")
        )
        return [
            *(campagne_vers_objet(campagne) for campagne in campagnes),
            *(evenement_vers_objet(evenement) for evenement in evenements),
        ]

    def load_recommender(
        self,
        artifact_path: str | Path,
        as_of: datetime | date | None = None,
        data_provenance: str | None = None,
    ) -> HybridRecommender:
        """Restaure le modèle avec le TF-IDF appris et l'historique Django courant."""
        reference = _date_aware(as_of)
        interactions = (
            self.load_positive_interactions(reference)
            if data_provenance == DataProvenance.REAL
            else []
        )
        return load_model_artifact(
            artifact_path,
            items=self.load_current_feature_catalog(data_provenance),
            positive_interactions=interactions,
            as_of=reference,
        )

    def recommend_for_user(
        self,
        artifact_path: str | Path,
        utilisateur_id: Any,
        top_n: int = 10,
        as_of: datetime | date | None = None,
        allow_synthetic_model: bool = False,
        allow_experimental_model: bool = False,
        data_provenance: str | None = None,
    ) -> list[dict[str, Any]]:
        """Classe les candidats sans exposer l'historique ni les données utilisateur."""
        reference = _date_aware(as_of)
        recommender = self.load_recommender(artifact_path, reference, data_provenance)
        recommender.feature_builder.set_user_interests(
            utilisateur_id, self.load_user_interests(utilisateur_id)
        )
        provenance = recommender.artifact_provenance_
        origin = provenance.get("origin")
        deployable = has_validated_django_provenance(recommender)
        autorise_experimental = (
            origin == "synthetic" and allow_synthetic_model
        ) or (
            origin in {"experimental", "django"} and allow_experimental_model
        )
        if not deployable and not autorise_experimental:
            raise ValueError(
                "Un modèle de production doit avoir une provenance Django validée "
                "et une signature vérifiée. Les modèles synthétiques ou "
                "expérimentaux nécessitent une autorisation explicite."
            )
        candidates = self.load_candidate_items(utilisateur_id, reference, data_provenance)
        identifiants = [item["id"] for item in candidates]
        absents = [
            item
            for item in candidates
            if item["id"] not in recommender.feature_builder.items_
        ]
        if absents:
            recommender.feature_builder.add_items(absents)
        return recommender.rank_items(
            utilisateur_id,
            identifiants,
            top_n=top_n,
            as_of=reference,
            exclude_seen=False,
        )
