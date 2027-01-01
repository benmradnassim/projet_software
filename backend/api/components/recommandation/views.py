"""Read-only recommendations endpoint for authenticated citizens."""

import logging
from datetime import datetime, time
from pathlib import Path
from typing import Any

from django.conf import settings
from django.db.models import Count, Q
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from rest_framework.throttling import UserRateThrottle

from api.models import (
    Campagne,
    DemandeParticipationEvenement,
    Evenement,
)

from .algorithm import HybridFeatureBuilder, HybridRecommender
from .django_adapter import (
    DjangoRecommendationAdapter,
    has_validated_django_provenance,
)
from .models import (
    RecommendationFeedback,
    RecommendationImpression,
    RecommendationInterest,
    RecommendationSession,
)


logger = logging.getLogger(__name__)
_MAX_RESULTS = 30
INTEREST_CATEGORIES = (
    {"key": "environnement", "name": "Environnement et écologie", "description": "Nature, climat et développement durable.", "icon": "Leaf", "terms": ("environnement", "ecologie", "nature", "climat", "durable", "agriculture")},
    {"key": "technologie", "name": "Technologie et innovation", "description": "Innovation, numérique et intelligence artificielle.", "icon": "Cpu", "terms": ("technologie", "innovation", "numerique", "intelligence artificielle", "ia", "digital")},
    {"key": "education", "name": "Éducation et formation", "description": "Apprentissage, formation et partage des savoirs.", "icon": "GraduationCap", "terms": ("education", "formation", "apprentissage", "jeunesse", "etudiant")},
    {"key": "sport", "name": "Sport et activités physiques", "description": "Activité physique et sport pour tous.", "icon": "Dumbbell", "terms": ("sport", "activite physique", "activites physiques")},
    {"key": "sante", "name": "Santé et bien-être", "description": "Prévention, santé communautaire et mieux-être.", "icon": "HeartPulse", "terms": ("sante", "bien etre", "prevention", "soins")},
    {"key": "culture", "name": "Culture et arts", "description": "Culture, patrimoine et expression artistique.", "icon": "Palette", "terms": ("culture", "art", "patrimoine", "musique", "theatre")},
    {"key": "solidarite", "name": "Solidarité et bénévolat", "description": "Entraide, bénévolat et actions solidaires.", "icon": "HeartHandshake", "terms": ("solidarite", "benevolat", "entraide", "social", "inclusion")},
    {"key": "entrepreneuriat", "name": "Entrepreneuriat et emploi", "description": "Initiative économique, emploi et compétences.", "icon": "BriefcaseBusiness", "terms": ("entrepreneuriat", "emploi", "commerce", "economie", "entreprise")},
    {"key": "citoyennete", "name": "Citoyenneté et engagement", "description": "Participation citoyenne et développement local.", "icon": "Landmark", "terms": ("citoyennete", "engagement", "developpement local", "communaute")},
    {"key": "agriculture", "name": "Agriculture durable", "description": "Agriculture locale, alimentation et pratiques durables.", "icon": "Sprout", "terms": ("agriculture", "agricole", "alimentation", "agroecologie")},
    {"key": "developpement-local", "name": "Développement local", "description": "Projets de proximité et initiatives territoriales.", "icon": "MapPinned", "terms": ("developpement local", "territoire", "quartier", "village")},
    {"key": "inclusion", "name": "Inclusion et égalité", "description": "Accès équitable, inclusion et lutte contre les discriminations.", "icon": "UsersRound", "terms": ("inclusion", "egalite", "accessibilite", "diversite")},
)
_INTEREST_BY_KEY = {category["key"]: category for category in INTEREST_CATEGORIES}


def _terms_for_interests(keys: list[str]) -> set[str]:
    return {
        term
        for key in keys
        for term in _INTEREST_BY_KEY.get(key, {}).get("terms", ())
    }


def _charger_details(
    candidate_ids: list[str],
) -> dict[str, tuple[dict[str, Any], datetime]]:
    campagne_ids = [
        int(item_id.split(":", 1)[1])
        for item_id in candidate_ids
        if item_id.startswith("campagne:")
    ]
    evenement_ids = [
        int(item_id.split(":", 1)[1])
        for item_id in candidate_ids
        if item_id.startswith("evenement:")
    ]
    result: dict[str, tuple[dict[str, Any], datetime]] = {}

    campagnes = Campagne.objects.filter(pk__in=campagne_ids).order_by("pk")
    for campagne in campagnes:
        sort_date = timezone.make_aware(
            datetime.combine(campagne.date_debut, time.min),
            timezone.get_current_timezone(),
        )
        item_id = f"campagne:{campagne.pk}"
        result[item_id] = (
            {
                "id": campagne.pk,
                "type": "campagne",
                "title": campagne.titre,
                "description": campagne.description,
                "city": campagne.ville,
                "category": campagne.categorie,
                "date_start": campagne.date_debut.isoformat(),
                "date_end": campagne.date_fin.isoformat(),
                "image": campagne.image,
                "url": f"/campagnes/{campagne.pk}",
            },
            sort_date,
        )

    evenements = (
        Evenement.objects.filter(pk__in=evenement_ids)
        .select_related("campagne")
        .annotate(
            _accepted_count=Count(
                "demandes_participation",
                filter=Q(
                    demandes_participation__statut=(
                        DemandeParticipationEvenement.Statut.ACCEPTEE
                    )
                ),
                distinct=True,
            )
        )
        .order_by("pk")
    )
    for evenement in evenements:
        item_id = f"evenement:{evenement.pk}"
        result[item_id] = (
            {
                "id": evenement.pk,
                "type": "evenement",
                "title": evenement.titre,
                "description": evenement.description,
                "city": evenement.ville,
                "category": evenement.campagne.categorie if evenement.campagne_id else "",
                "date": evenement.date_evenement.isoformat(),
                "remaining_places": max(
                    evenement.capacite - evenement._accepted_count,
                    0,
                ),
                "campaign_title": (
                    evenement.campagne.titre if evenement.campagne_id else None
                ),
                "url": f"/evenements/{evenement.pk}",
            },
            evenement.date_evenement,
        )
    return result


def _general_item_order(
    candidate_ids: list[str],
    details: dict[str, tuple[dict[str, Any], datetime]],
) -> list[str]:
    return sorted(
        candidate_ids,
        key=lambda item_id: (details[item_id][1], item_id),
    )


def _rank_with_profile(candidates, catalog, interactions, user_id, interest_terms, as_of):
    """Explainable fallback using the existing HybridFeatureBuilder, not an ML model."""
    if not candidates or not catalog:
        return [], {}
    builder = HybridFeatureBuilder(as_of=as_of).fit(catalog, interactions)
    builder.set_user_interests(user_id, sorted(interest_terms))
    for item in candidates:
        if item["id"] not in builder.items_:
            builder.add_items([item])
    matches = {}
    ranked = []
    for item in candidates:
        features = builder.feature_vector(user_id, item["id"], as_of=as_of)
        # Explicit theme and text affinity lead; context and collaborative signals
        # remain available through the same six-feature builder.
        score = float(3 * features[1] + 2 * features[0] + sum(features[2:]))
        matched = item.get("theme", "") in interest_terms
        explanation = (
            "Ce thème correspond à vos centres d’intérêt."
            if matched
            else "Le contenu rejoint vos centres d’intérêt."
            if features[0] > 0.05 and interest_terms
            else "Proche des thèmes de vos participations précédentes."
            if interactions
            else "À découvrir selon les caractéristiques de cet objet."
        )
        matches[item["id"]] = explanation
        ranked.append({"objet_id": item["id"], "score": score})
    ranked.sort(key=lambda row: (-row["score"], row["objet_id"]))
    return ranked, matches


class RecommendationInterestsView(APIView):
    permission_classes = [IsAuthenticated]

    def _citizen(self, request):
        if getattr(request.user, "role", None) != "citoyen":
            raise PermissionDenied("Les centres d’intérêt sont réservés aux citoyens.")

    def get(self, request):
        self._citizen(request)
        selected = list(RecommendationInterest.objects.filter(user=request.user).values_list("key", flat=True))
        return Response({"categories": list(INTEREST_CATEGORIES), "selected": selected})

    def put(self, request):
        self._citizen(request)
        submitted = request.data.get("interests")
        if not isinstance(submitted, list) or any(not isinstance(value, str) for value in submitted):
            raise ValidationError({"interests": "Envoyez une liste de catégories."})
        keys = list(dict.fromkeys(value.strip() for value in submitted))
        if len(keys) > len(INTEREST_CATEGORIES) or any(key not in _INTEREST_BY_KEY for key in keys):
            raise ValidationError({"interests": "Une catégorie est inconnue ou la sélection est trop longue."})
        with transaction.atomic():
            RecommendationInterest.objects.filter(user=request.user).exclude(key__in=keys).delete()
            for key in keys:
                RecommendationInterest.objects.get_or_create(user=request.user, key=key)
        return Response({"selected": keys})


class RecommendationFeedbackView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if getattr(request.user, "role", None) != "citoyen":
            raise PermissionDenied("Les retours sont réservés aux citoyens.")
        item_type = request.data.get("type")
        value = request.data.get("value")
        session_id = request.data.get("session_id")
        try:
            item_id = int(request.data.get("id"))
            session = RecommendationSession.objects.get(pk=session_id, user=request.user)
        except (TypeError, ValueError, RecommendationSession.DoesNotExist):
            raise ValidationError({"session_id": "Session de recommandation invalide."})
        if value not in RecommendationFeedback.Value.values:
            raise ValidationError({"value": "Retour de recommandation invalide."})
        if item_type == "campagne":
            target = Campagne.objects.filter(pk=item_id).first()
            target_filter = {"campaign": target, "event": None}
            key = f"campagne:{item_id}"
        elif item_type == "evenement":
            target = Evenement.objects.filter(pk=item_id).first()
            target_filter = {"campaign": None, "event": target}
            key = f"evenement:{item_id}"
        else:
            raise ValidationError({"type": "Type d’objet invalide."})
        if target is None or key not in session.candidate_ids:
            raise ValidationError({"id": "Objet absent de cette session."})
        if target.data_provenance != request.user.data_provenance:
            raise ValidationError({"id": "La provenance de l’objet ne correspond pas au profil."})
        feedback, created = RecommendationFeedback.objects.get_or_create(
            user=request.user,
            **target_filter,
            defaults={"value": value},
        )
        if not created and feedback.value != value:
            feedback.value = value
            feedback.save(update_fields=["value", "updated_at"])
        return Response({"saved": True, "value": feedback.value})


class RecommendationsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if getattr(request.user, "role", None) != "citoyen":
            raise PermissionDenied("Les recommandations sont réservées aux citoyens.")

        raw_limit = request.query_params.get("limit", "10")
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            return Response(
                {"detail": "Le paramètre limit doit être un entier."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not 1 <= limit <= _MAX_RESULTS:
            return Response(
                {"detail": f"Le paramètre limit doit être compris entre 1 et {_MAX_RESULTS}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reference = timezone.now()
        adapter = DjangoRecommendationAdapter()
        candidates = adapter.load_candidate_items(
            request.user.pk, reference, request.user.data_provenance
        )
        interest_keys = adapter.load_user_interests(request.user.pk)
        interest_terms = _terms_for_interests(interest_keys)
        hidden = set()
        for feedback in RecommendationFeedback.objects.filter(user=request.user):
            target_id = feedback.campaign_id or feedback.event_id
            target_type = "campagne" if feedback.campaign_id else "evenement"
            hidden.add(f"{target_type}:{target_id}")
        candidates = [item for item in candidates if item["id"] not in hidden]
        candidate_ids = [item["id"] for item in candidates]
        details = _charger_details(candidate_ids)
        interactions = (
            adapter.load_positive_interactions(reference)
            if request.user.data_provenance == "real"
            else []
        )
        user_has_history = any(
            str(line["utilisateur_id"]) == str(request.user.pk)
            for line in interactions
        )
        profile_active = bool(interest_keys or user_has_history)

        mode = "general"
        scores: dict[str, float] = {}
        message = (
            "Classement général selon la date de début, non personnalisé : "
            "aucun modèle Django validé n'est disponible."
        )
        artifact_path = Path(
            getattr(
                settings,
                "RECOMMENDATION_MODEL_PATH",
                settings.BASE_DIR / "var" / "recommendation.json",
            )
        )

        ordered_ids = _general_item_order(candidate_ids, details)
        explanations: dict[str, str] = {}
        source = RecommendationSession.Source.GENERAL
        if candidate_ids:
            try:
                recommender: HybridRecommender = adapter.load_recommender(
                    artifact_path,
                    reference,
                    request.user.data_provenance,
                )
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                logger.exception("Unable to load recommendation model artifact.")
                return Response(
                    {"detail": "L'artefact de recommandation est invalide ou illisible."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            else:
                if has_validated_django_provenance(recommender):
                    try:
                        unknown_items = [
                            item
                            for item in candidates
                            if item["id"] not in recommender.feature_builder.items_
                        ]
                        if unknown_items:
                            recommender.feature_builder.add_items(unknown_items)
                        recommender.feature_builder.set_user_interests(
                            request.user.pk, sorted(interest_terms)
                        )
                        ranked = recommender.rank_items(
                            request.user.pk,
                            candidate_ids,
                            top_n=limit,
                            as_of=reference,
                            exclude_seen=False,
                        )
                    except ValueError:
                        logger.exception("Unable to rank recommendation candidates.")
                        return Response(
                            {
                                "detail": (
                                    "Le modèle n'a pas pu classer les objets "
                                    "disponibles."
                                )
                            },
                            status=status.HTTP_503_SERVICE_UNAVAILABLE,
                        )
                    mode = "personalized"
                    source = RecommendationSession.Source.ML
                    message = (
                        "Classement personnalisé à partir des interactions positives."
                    )
                    scores = {
                        result["objet_id"]: float(result["score"])
                        for result in ranked
                    }
                    ordered_ids = [result["objet_id"] for result in ranked]
                    for item in candidates:
                        explanations[item["id"]] = (
                            "Ce thème correspond à vos centres d’intérêt."
                            if item.get("theme") in interest_terms
                            else "Classé avec vos centres d’intérêt et les caractéristiques de l’objet."
                            if interest_keys
                            else "Classé selon vos interactions précédentes."
                            if user_has_history
                            else "Classé selon les caractéristiques disponibles."
                        )
                else:
                    message = (
                        "Classement général, non personnalisé : l'artefact disponible "
                        "n'est pas un modèle Django validé."
                    )

        if mode == "general" and profile_active:
            catalog = adapter.load_current_feature_catalog(request.user.data_provenance)
            ranked, explanations = _rank_with_profile(
                candidates,
                catalog,
                interactions,
                request.user.pk,
                interest_terms,
                reference,
            )
            ordered_ids = [row["objet_id"] for row in ranked]
            scores = {row["objet_id"]: row["score"] for row in ranked}
            mode = "preferences"
            message = (
                "Classement de secours par préférences et signaux disponibles ; "
                "ce classement n’est pas un modèle ML validé."
            )

        results = []
        for item_id in ordered_ids[:limit]:
            item_detail = details.get(item_id)
            if item_detail is None:
                continue
            item = dict(item_detail[0])
            item["explanation"] = explanations.get(
                item_id, "À découvrir selon les dates et disponibilités."
            )
            if mode in {"personalized", "preferences"}:
                item["score"] = scores[item_id]
            results.append(item)

        session = RecommendationSession.objects.create(
            user=request.user,
            source=source,
            candidate_ids=ordered_ids[:limit],
        )
        return Response(
            {
                "session_id": str(session.pk),
                "mode": mode,
                "personalized": mode in {"personalized", "preferences"},
                "message": message,
                "results": results,
            }
        )


class RecommendationImpressionThrottle(UserRateThrottle):
    rate = "120/hour"


class RecommendationImpressionsView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [RecommendationImpressionThrottle]

    def post(self, request):
        if getattr(request.user, "role", None) != "citoyen":
            raise PermissionDenied("Les impressions sont réservées aux citoyens.")
        session_id = request.data.get("session_id")
        items = request.data.get("items")
        if not isinstance(items, list) or not 1 <= len(items) <= 30:
            raise ValidationError({"items": "Envoyez entre 1 et 30 objets affichés."})
        try:
            session = RecommendationSession.objects.get(pk=session_id, user=request.user)
        except (RecommendationSession.DoesNotExist, ValueError, TypeError):
            raise ValidationError({"session_id": "Session de recommandation invalide."})
        admissible_ids = {
            item["id"]
            for item in DjangoRecommendationAdapter().load_candidate_items(
                request.user.pk, timezone.now()
            )
        }
        created = 0
        seen = set()
        for item in items:
            if not isinstance(item, dict) or item.get("type") not in {"campagne", "evenement"}:
                raise ValidationError({"items": "Type d'objet invalide."})
            try:
                object_id = int(item.get("id"))
                position = int(item.get("position"))
            except (TypeError, ValueError):
                raise ValidationError({"items": "Identifiant ou position invalide."})
            key = f"{item['type']}:{object_id}"
            if key in seen or key not in session.candidate_ids or key not in admissible_ids or not 1 <= position <= 30:
                raise ValidationError({"items": "Objet absent de la session ou doublonné."})
            seen.add(key)
            if item["type"] == "campagne":
                campaign = Campagne.objects.filter(pk=object_id, statut=Campagne.Statut.EN_COURS).first()
                if not campaign:
                    raise ValidationError({"items": "Campagne inexistante ou non admissible."})
                recent = RecommendationImpression.objects.filter(
                    user=request.user, campaign=campaign,
                    shown_at__gte=timezone.now() - timedelta(minutes=30),
                ).exists()
                if recent:
                    continue
                _, was_created = RecommendationImpression.objects.get_or_create(
                    session=session, campaign=campaign,
                    defaults={"user": request.user, "position": position},
                )
            else:
                event = Evenement.objects.filter(pk=object_id, statut=Evenement.Statut.PLANIFIE).first()
                if not event:
                    raise ValidationError({"items": "Événement inexistant ou non admissible."})
                recent = RecommendationImpression.objects.filter(
                    user=request.user, event=event,
                    shown_at__gte=timezone.now() - timedelta(minutes=30),
                ).exists()
                if recent:
                    continue
                _, was_created = RecommendationImpression.objects.get_or_create(
                    session=session, event=event,
                    defaults={"user": request.user, "position": position},
                )
            created += int(was_created)
        return Response({"created": created, "source": session.source})
