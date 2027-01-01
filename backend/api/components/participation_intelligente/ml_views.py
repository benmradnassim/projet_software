"""Authenticated organizer endpoints for the four independent ML modules."""

from rest_framework import permissions, status
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from api.components.evenement.models import Evenement
from api.components.participation_evenement.models import DemandeParticipationEvenement as Participation
from api.components.provenance import DataProvenance
from .models import (
    AttendanceFeatureSnapshot,
    EventRegistrationClosure,
    QRBehaviorReview,
    QRObservationGroup,
    QRObservationGroupReview,
    QRValidationAttempt,
)
from .ml import attendance, capacity, organizer_insights, qr_security


def _is_admin(user):
    return user.is_staff or getattr(user, "role", None) == "admin"


def _require_organizer(user):
    if not _is_admin(user) and getattr(user, "role", None) != "organisateur":
        raise PermissionDenied("Cette fonctionnalité est réservée aux organisateurs et administrateurs.")


def _require_real_account(user):
    if user.is_demo or user.data_provenance != DataProvenance.REAL:
        raise PermissionDenied("Cette API opérationnelle est réservée aux comptes dont la provenance réelle est établie.")


def _owned_event(user, event_id):
    queryset = Evenement.objects.filter(
        data_provenance=DataProvenance.REAL,
        organisateur__is_demo=False,
        organisateur__data_provenance=DataProvenance.REAL,
    ).filter(
        Q(campagne__isnull=True) | Q(
            campagne__data_provenance=DataProvenance.REAL,
            campagne__organisateur__is_demo=False,
            campagne__organisateur__data_provenance=DataProvenance.REAL,
        )
    ).select_related("campagne", "organisateur")
    if not _is_admin(user):
        queryset = queryset.filter(organisateur=user)
    try:
        return queryset.get(pk=event_id)
    except Evenement.DoesNotExist as error:
        raise NotFound("Événement introuvable.") from error


def _module_readiness(*, available, counts, missing, conditions):
    """Build a non-predictive, owner-scoped real-data readiness summary."""
    ready_for_evaluation = all(item["met"] for item in conditions)
    return {
        "state": "real_model_not_validated" if ready_for_evaluation else "awaiting_real_data",
        "active": False,
        "training_performed": False,
        "available_records": available,
        "counts": counts,
        "missing_data": missing,
        "conditions": conditions,
        "reason": (
            "Le volume minimal est atteint, mais aucun modèle réel validé n'est disponible."
            if ready_for_evaluation else "Les données réelles admissibles ne satisfont pas encore les conditions minimales."
        ),
    }


class SmartParticipationOverviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        _require_organizer(request.user)
        _require_real_account(request.user)
        if _is_admin(request.user):
            attendance_data = attendance.extract_dataset()
            capacity_data = capacity.extract_dataset()
            qr_data = qr_security.extract_dataset()
            insight_data = organizer_insights.extract_dataset()
            modules = {
                "attendance": attendance.status(attendance_data),
                "capacity": capacity.status(capacity_data),
                "qr_security": qr_security.status(qr_data),
                "organizer_insights": organizer_insights.status(insight_data),
            }
            return Response({"scope": "platform_aggregate", "modules": modules,
                             "notice": "Les agrégats excluent les données de démonstration. Aucun entraînement n'est lancé par cette API."})
        # Scope to events with a fully established real provenance chain.
        owned_events = Evenement.objects.filter(
            organisateur=request.user,
            organisateur__is_demo=False,
            organisateur__data_provenance=DataProvenance.REAL,
            data_provenance=DataProvenance.REAL,
        ).filter(
            Q(campagne__isnull=True) | Q(
                campagne__data_provenance=DataProvenance.REAL,
                campagne__organisateur__is_demo=False,
                campagne__organisateur__data_provenance=DataProvenance.REAL,
            )
        )
        owned_event_ids = set(owned_events.values_list("pk", flat=True))

        accepted = Participation.objects.filter(
            evenement_id__in=owned_event_ids,
            statut=Participation.Statut.ACCEPTEE,
            data_provenance=DataProvenance.REAL,
            utilisateur__is_demo=False,
            utilisateur__data_provenance=DataProvenance.REAL,
            evenement__data_provenance=DataProvenance.REAL,
            evenement__organisateur=request.user,
        )
        attendance_data = attendance.extract_dataset()
        attendance_samples = [row for row in attendance_data["samples"] if row["event_group"] in owned_event_ids]
        attendance_counts = {
            "accepted_real_participations": accepted.count(),
            "verified_presences": sum(row["label"] == 1 for row in attendance_samples),
            "explicit_absences": sum(row["label"] == 0 for row in attendance_samples),
        }
        attendance_counts["unknown_results"] = max(
            0, attendance_counts["accepted_real_participations"]
            - attendance_counts["verified_presences"] - attendance_counts["explicit_absences"],
        )
        attendance_event_count = len({row["event_group"] for row in attendance_samples})
        attendance_conditions = [
            {"label": "Résultats admissibles", "required": 100, "available": len(attendance_samples), "met": len(attendance_samples) >= 100},
            {"label": "Présences vérifiées", "required": 20, "available": attendance_counts["verified_presences"], "met": attendance_counts["verified_presences"] >= 20},
            {"label": "Absences explicitement confirmées", "required": 20, "available": attendance_counts["explicit_absences"], "met": attendance_counts["explicit_absences"] >= 20},
            {"label": "Événements clôturés", "required": 10, "available": attendance_event_count, "met": attendance_event_count >= 10},
        ]

        capacity_samples = [row for row in capacity.extract_dataset() if row["event_group"] in owned_event_ids]
        capacity_conditions = [
            {"label": "Événements avec clôtures réelles et pointage terminé", "required": 30,
             "available": len(capacity_samples), "met": len(capacity_samples) >= 30},
        ]

        qr_dataset = qr_security.extract_dataset(organizer=request.user)
        qr_samples = [
            row for row in qr_dataset["samples"]
            if row["target_type"] == "event" and row["target_id"] in owned_event_ids
        ]
        qr_attempt_count = sum(row["features"]["attempts"] for row in qr_samples)
        qr_expected = sum(row["label"] == 0 for row in qr_samples)
        qr_unusual = sum(row["label"] == 1 for row in qr_samples)
        qr_reviewed = qr_expected + qr_unusual
        qr_conditions = [
            {"label": "Tentatives QR réelles admissibles", "required": 500, "available": qr_attempt_count, "met": qr_attempt_count >= 500},
            {"label": "Groupes d'observation", "required": 50, "available": len(qr_samples), "met": len(qr_samples) >= 50},
            {"label": "Groupes revus explicitement par un humain", "required": 200, "available": qr_reviewed, "met": qr_reviewed >= 200},
            {"label": "Revues expected", "required": 50, "available": qr_expected, "met": qr_expected >= 50},
            {"label": "Revues unusual", "required": 50, "available": qr_unusual, "met": qr_unusual >= 50},
        ]

        insight_samples = [
            row for row in organizer_insights.extract_pre_event_dataset(organizer=request.user)
            if row["event_id"] in owned_event_ids
        ]
        retrospective = [
            row for row in organizer_insights.extract_retrospective_dataset(organizer=request.user)
            if row["event_id"] in owned_event_ids
        ]
        insights_conditions = [
            {"label": "Événements réels descriptifs", "required": 20, "available": len(insight_samples), "met": len(insight_samples) >= 20},
        ]

        accepted_by_event = {
            row["evenement_id"]: row["total"]
            for row in accepted.values("evenement_id").annotate(total=Count("pk"))
        }
        event_rows = list(owned_events.order_by("date_evenement", "pk").values(
            "pk", "titre", "date_evenement", "capacite",
        ))
        modules = {
            "attendance": _module_readiness(
                available=len(attendance_samples), counts={**attendance_counts, "events": attendance_event_count},
                missing=[row["label"] for row in attendance_conditions if not row["met"]], conditions=attendance_conditions,
            ),
            "capacity": _module_readiness(
                available=len(capacity_samples),
                counts={"events_with_verified_presence_outcomes": len(capacity_samples),
                        "verified_presence_labels": sum(row["target"] for row in capacity_samples)},
                missing=[row["label"] for row in capacity_conditions if not row["met"]], conditions=capacity_conditions,
            ),
            "qr_security": _module_readiness(
                available=qr_attempt_count,
                counts={"attempts": qr_attempt_count, "groups": len(qr_samples), "human_reviewed_groups": qr_reviewed,
                        "expected_reviews": qr_expected, "unusual_reviews": qr_unusual,
                        "inconclusive_reviews": sum(row["label"] is None for row in qr_samples)},
                missing=[row["label"] for row in qr_conditions if not row["met"]], conditions=qr_conditions,
            ),
            "organizer_insights": _module_readiness(
                available=len(insight_samples),
                counts={"pre_event_descriptive_events": len(insight_samples), "retrospective_events": len(retrospective)},
                missing=[row["label"] for row in insights_conditions if not row["met"]], conditions=insights_conditions,
            ),
        }
        return Response({
            "scope": "organizer_owned_events",
            "modules": modules,
            "events": [
                {"id": event["pk"], "title": event["titre"], "date": event["date_evenement"],
                 "capacity": event["capacite"], "accepted_real_participations": accepted_by_event.get(event["pk"], 0)}
                for event in event_rows
            ],
            "organizer_metrics": {
                "events": len(owned_event_ids),
                "accepted_real_participations": attendance_counts["accepted_real_participations"],
                "verified_real_presences": attendance_counts["verified_presences"],
                "explicit_real_absences": attendance_counts["explicit_absences"],
                "unknown_results": attendance_counts["unknown_results"],
                "predictions_available": False,
            },
            "notice": "Seules vos données dont toute la chaîne de provenance est réelle sont comptées. Aucun résultat synthétique, inconnu ou prédictif n'est affiché; l'absence de scan reste un résultat inconnu.",
        })

class AttendancePredictionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, event_id):
        _require_organizer(request.user)
        _require_real_account(request.user)
        event = _owned_event(request.user, event_id)
        from .ml.attendance import predict_presence
        from .ml.common import load_signed_artifact

        loaded, artifact = load_signed_artifact("attendance")
        if loaded is None:
            return Response({"active": False, "predictions": [], "reason": artifact["reason"]},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)

        rows = Participation.objects.filter(
            evenement=event,
            statut=Participation.Statut.ACCEPTEE,
            data_provenance=DataProvenance.REAL,
            utilisateur__data_provenance=DataProvenance.REAL,
            attendance_feature_snapshot__data_provenance=DataProvenance.REAL,
            evenement__data_provenance=DataProvenance.REAL,
            evenement__organisateur__data_provenance=DataProvenance.REAL,
        ).select_related("attendance_feature_snapshot")
        predictions = []
        for row in rows:
            try:
                snapshot = row.attendance_feature_snapshot
            except AttendanceFeatureSnapshot.DoesNotExist:
                continue
            features = {
                "event_weekday": snapshot.event_weekday, "event_month": snapshot.event_month,
                "event_hour": snapshot.event_hour, "event_capacity": snapshot.event_capacity,
                "event_city": snapshot.event_city, "campaign_category": snapshot.campaign_category,
                "has_campaign": int(snapshot.has_campaign),
                "days_from_request_to_event": float(snapshot.days_from_request_to_event),
                "prior_verified_attendances": snapshot.prior_verified_attendances,
            }
            probability, artifact = predict_presence(features)
            if probability is None:
                return Response({"active": False, "predictions": [], "reason": artifact["reason"]},
                                status=status.HTTP_503_SERVICE_UNAVAILABLE)
            predictions.append({"participation_id": row.pk, "probability": round(probability, 5)})
        return Response({"active": True, "event_id": event.pk, "predictions": predictions,
                         "model": "LogisticRegression", "notice": "Probabilités indicatives, pas une décision sur une personne."})


class CapacityForecastView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, event_id):
        _require_organizer(request.user)
        _require_real_account(request.user)
        event = _owned_event(request.user, event_id)
        from .ml.capacity import predict_capacity
        closure = EventRegistrationClosure.objects.filter(
            event=event, data_provenance=DataProvenance.REAL
        ).first()
        if closure is None:
            return Response({"active": False, "forecast": None,
                             "reason": "Une clôture réelle des inscriptions est requise avant toute prévision."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        date = closure.event_date_at_close
        features = {"weekday": date.weekday(), "month": date.month, "hour": date.hour,
                    "capacity": closure.capacity_at_close,
                    "accepted_at_close": closure.accepted_real_count_at_close,
                    "city": closure.city_at_close, "has_campaign": int(closure.has_campaign_at_close)}
        forecast, artifact = predict_capacity(features)
        if forecast is None:
            return Response({"active": False, "forecast": None, "reason": artifact["reason"]},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"active": True, "event_id": event.pk, "forecast": round(forecast, 2),
                         "capacity": event.capacite, "model": "PoissonRegressor"})


class QrMlAlertsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        _require_organizer(request.user)
        _require_real_account(request.user)
        dataset = qr_security.extract_dataset(organizer=None if _is_admin(request.user) else request.user)
        model = qr_security.status(dataset)
        alerts = qr_security.score_alerts(dataset)
        if alerts is None:
            return Response({"active": False, "alerts": [], "state": model["state"],
                             "reason": model["reason"],
                             "notice": "Une tentative échouée ou une alerte ne prouve jamais une fraude."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"active": True, "alerts": alerts,
                         "notice": "Score d'anomalie destiné à une revue humaine; ce n'est pas une conclusion de fraude."})


class QRBehaviorReviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, attempt_id):
        _require_organizer(request.user)
        _require_real_account(request.user)
        try:
            attempt = QRValidationAttempt.objects.select_related("evenement__organisateur", "campagne__organisateur").get(pk=attempt_id)
        except QRValidationAttempt.DoesNotExist as error:
            raise NotFound("Tentative QR introuvable.") from error
        if not _is_admin(request.user) and not (
            attempt.evenement_id and attempt.evenement.organisateur_id == request.user.pk
            or attempt.campagne_id and attempt.campagne.organisateur_id == request.user.pk
        ):
            raise NotFound("Tentative QR introuvable.")
        decision = request.data.get("decision")
        if decision not in QRBehaviorReview.Decision.values:
            raise ValidationError({"decision": "Choisissez expected, unusual ou inconclusive."})
        note = request.data.get("note", "")
        if not isinstance(note, str):
            raise ValidationError({"note": "Le commentaire doit être un texte."})
        try:
            review = qr_security.review_attempt(attempt=attempt, reviewer=request.user, decision=decision, note=note)
        except ValueError as error:
            raise ValidationError({"decision": str(error)}) from error
        return Response({"review_id": review.pk, "decision": review.decision, "reviewed_at": review.reviewed_at}, status=status.HTTP_200_OK)


class QRObservationGroupsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        _require_organizer(request.user)
        if not request.user.is_demo:
            _require_real_account(request.user)
        groups = qr_security.observation_group_listing(
            organizer=None if _is_admin(request.user) else request.user
        )
        return Response({
            "groups": groups,
            "notice": "Les fenêtres agrègent des journaux QR sans code brut ni identité de participant. Une revue décrit le comportement observé; elle ne conclut jamais à une fraude.",
        })


class QRObservationGroupReviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, group_key):
        _require_organizer(request.user)
        is_demo = request.user.is_demo
        if not is_demo:
            _require_real_account(request.user)
        decision = request.data.get("decision")
        reason = request.data.get("reason")
        if decision not in QRObservationGroupReview.Decision.values:
            raise ValidationError({"decision": "Choisissez expected, unusual ou inconclusive."})
        if reason not in QRObservationGroupReview.Reason.values:
            raise ValidationError({"reason": "Choisissez un motif structuré de revue."})

        organizer = None if _is_admin(request.user) else request.user
        dataset = qr_security.extract_dataset(organizer=organizer) if not is_demo else {"samples": []}
        sample = next((row for row in dataset["samples"] if row["group_key"] == group_key), None)
        group = None
        if sample is None:
            groups = QRObservationGroup.objects.filter(
                group_key=group_key,
                data_provenance=DataProvenance.DEMO if is_demo else DataProvenance.REAL,
            )
            if organizer is not None:
                groups = groups.filter(
                    Q(evenement__organisateur=organizer) | Q(campagne__organisateur=organizer)
                )
            group = groups.first()
            if group is None:
                raise NotFound("Fenêtre QR introuvable.")

        try:
            with transaction.atomic():
                if group is None:
                    group = qr_security.materialize_observation_group(sample)
                review = qr_security.review_group(
                    group=group, reviewer=request.user, decision=decision, reason=reason
                )
        except (IntegrityError, ValueError) as error:
            raise ValidationError({"review": str(error)}) from error
        return Response({
            "review_id": review.pk,
            "group_key": group.group_key,
            "decision": review.decision,
            "reason": review.reason,
            "reviewed_at": review.reviewed_at,
            "supersedes_id": review.supersedes_id,
        }, status=status.HTTP_201_CREATED)

