"""Read-only, role-scoped API for the synthetic demonstration dashboard."""

from collections import Counter
from datetime import date

from django.db.models import Q
from django.utils import timezone
from rest_framework import permissions
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from api.components.evenement.models import Evenement
from api.components.participation_evenement.models import DemandeParticipationEvenement as Participation
from api.components.provenance import DataProvenance
from .demo_models import (
    artifact_status,
    assign_organizer_cluster,
    predict_attendance,
    predict_capacity,
    score_qr,
)
from .models import AttendanceDecision, EventRegistrationClosure, QRObservationGroup, QRObservationGroupReview
from .models import AttendanceFeatureSnapshot

CATEGORY_LABELS = {
    "accessibility": "Accessibilité",
    "culture": "Culture",
    "education": "Éducation",
    "environment": "Environnement",
    "health": "Santé",
    "solidarity": "Solidarité",
}


def _date_filter(value, field_name):
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise ValidationError({field_name: "Utilisez une date ISO AAAA-MM-JJ."}) from error
    return parsed


class SyntheticDemoOverviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        if not user.is_demo:
            raise PermissionDenied("Cette page est réservée aux comptes de démonstration.")
        role = getattr(user, "role", "")
        if role not in {"citoyen", "organisateur", "admin"} and not user.is_staff:
            raise PermissionDenied("Le rôle du compte ne permet pas d'ouvrir la démonstration.")

        events = Evenement.objects.filter(data_provenance=DataProvenance.DEMO)
        if role == "organisateur" and not user.is_staff:
            events = events.filter(organisateur=user)
        elif role == "citoyen":
            participant_event_ids = Participation.objects.filter(
                utilisateur=user, data_provenance=DataProvenance.DEMO,
            ).values_list("evenement_id", flat=True)
            events = events.filter(pk__in=participant_event_ids)

        event_id = request.query_params.get("event")
        start = _date_filter(request.query_params.get("from"), "from")
        end = _date_filter(request.query_params.get("to"), "to")
        if start and end and start > end:
            raise ValidationError({"to": "La date de fin doit être postérieure à la date de début."})
        if start:
            events = events.filter(date_evenement__date__gte=start)
        if end:
            events = events.filter(date_evenement__date__lte=end)
        if event_id:
            if not event_id.isdigit():
                raise ValidationError({"event": "L'identifiant de l'événement doit être numérique."})
            events = events.filter(pk=int(event_id))
            if not events.exists():
                raise NotFound("Événement démo introuvable dans votre périmètre.")

        event_rows = list(events.select_related("campagne", "organisateur").order_by("date_evenement", "pk")[:500])
        event_ids = [event.pk for event in event_rows]
        participations = list(Participation.objects.filter(
            evenement_id__in=event_ids,
            statut=Participation.Statut.ACCEPTEE,
            data_provenance=DataProvenance.DEMO,
            utilisateur__data_provenance=DataProvenance.DEMO,
        ).select_related("utilisateur", "evenement", "attendance_feature_snapshot").order_by("evenement_id", "pk"))
        latest_decisions = {}
        for decision in AttendanceDecision.objects.filter(
            participation_id__in=[row.pk for row in participations],
            data_provenance=DataProvenance.DEMO,
        ).order_by("participation_id", "decided_at", "pk"):
            latest_decisions[decision.participation_id] = decision

        outcome_counts = Counter()
        attendance_rows = []
        for participation in participations:
            decision = latest_decisions.get(participation.pk)
            outcome = ("verified_present" if participation.date_arrivee else
                       "explicitly_absent" if decision and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED else
                       "unknown")
            outcome_counts[outcome] += 1
            try:
                snapshot = participation.attendance_feature_snapshot
            except AttendanceFeatureSnapshot.DoesNotExist:
                snapshot = None
            probability, reason = (None, "Snapshot pré-événement incomplet.") if snapshot is None else predict_attendance({
                "event_weekday": snapshot.event_weekday,
                "event_month": snapshot.event_month,
                "event_hour": snapshot.event_hour,
                "event_capacity": snapshot.event_capacity,
                "event_city": snapshot.event_city,
                "campaign_category": snapshot.campaign_category,
                "has_campaign": int(snapshot.has_campaign),
                "days_from_request_to_event": float(snapshot.days_from_request_to_event),
                "prior_verified_attendances": snapshot.prior_verified_attendances,
            })
            is_citizen = role == "citoyen"
            attendance_rows.append({
                "participation_id": participation.pk,
                "event_id": participation.evenement_id,
                "event_title": participation.evenement.titre,
                "participant": participation.utilisateur.nom_complet if not is_citizen else "Vous",
                "probability_present": round(probability, 4) if probability is not None else None,
                "estimated_absence_risk": round(1 - probability, 4) if probability is not None else None,
                "model_status": "synthetic_experiment" if probability is not None else "not_available",
                "outcome": outcome,
                "synthetic": True,
                "reason": reason,
            })

        accepted_by_event = Counter(row.evenement_id for row in participations)
        present_by_event = Counter(row.evenement_id for row in participations if row.date_arrivee)
        attendance_by_event = [{
            "event_id": event.pk, "event_title": event.titre,
            "event_date": event.date_evenement,
            "accepted": accepted_by_event[event.pk],
            "verified_presences": present_by_event[event.pk],
            "unknown": sum(1 for row in participations if row.evenement_id == event.pk
                            and row.date_arrivee is None
                            and not (latest_decisions.get(row.pk) and latest_decisions[row.pk].action == AttendanceDecision.Action.ABSENCE_CONFIRMED)),
            "capacity": event.capacite,
        } for event in event_rows]

        capacity_rows = []
        for event in event_rows:
            closure = EventRegistrationClosure.objects.filter(
                event=event, data_provenance=DataProvenance.DEMO,
            ).first()
            if closure is None:
                continue
            rate = present_by_event[event.pk] / closure.capacity_at_close if closure.capacity_at_close else 0
            features = {
                "weekday": closure.event_date_at_close.weekday(),
                "month": closure.event_date_at_close.month,
                "hour": closure.event_date_at_close.hour,
                "capacity": closure.capacity_at_close,
                "accepted_at_close": closure.accepted_demo_count_at_close,
                "city": closure.city_at_close,
                "has_campaign": int(closure.has_campaign_at_close),
            }
            forecast, reason = predict_capacity(features)
            capacity_rows.append({
                "event_id": event.pk, "event_title": event.titre,
                "capacity": closure.capacity_at_close,
                "accepted_at_close": closure.accepted_demo_count_at_close,
                "forecast_verified_presences": round(forecast, 2) if forecast is not None else None,
                "verified_presences": present_by_event[event.pk],
                "fill_rate": round(rate, 4),
                "status": "experimental_demo" if forecast is not None else "not_available",
                "reason": reason,
            })

        groups = QRObservationGroup.objects.filter(
            evenement_id__in=event_ids,
            data_provenance=DataProvenance.DEMO,
        ).select_related("evenement").prefetch_related("reviews").order_by("-window_start")[:300]
        qr_rows = []
        for group in groups:
            review = group.reviews.filter(data_provenance=DataProvenance.DEMO).order_by("-reviewed_at", "-pk").first()
            score, alert, reason = score_qr({
                "attempts": group.attempt_count,
                "failed_attempts": group.failed_attempts,
                "successes": group.successful_attempts,
                "distinct_qr_fingerprints": group.distinct_qr_fingerprints,
                "repeated_fingerprint_attempts": group.repeated_fingerprint_attempts,
                "distinct_targets": 1,
                "active_minutes": group.active_minutes,
                "has_event_target": 1,
            })
            qr_rows.append({
                "group_key": group.group_key,
                "event_id": group.evenement_id,
                "event_title": group.evenement.titre,
                "window_start": group.window_start,
                "window_end": group.window_end,
                "attempts": group.attempt_count,
                "successes": group.successful_attempts,
                "failures": group.failed_attempts,
                "repeat_count": group.repeated_fingerprint_attempts,
                "anomaly_score": round(score, 5) if score is not None else None,
                "experimental_alert": bool(alert) if alert is not None else None,
                "review": review.decision if review else None,
                "review_reason": review.reason if review else None,
                "review_simulated": True,
                "reason": reason,
            })

        insights = []
        category_counts = Counter()
        for event in event_rows:
            category_key = event.campagne.categorie if event.campagne_id else ""
            category = CATEGORY_LABELS.get(category_key, "Sans campagne" if not category_key else category_key)
            category_counts[category] += 1
            pre_features = {
                "weekday": event.date_evenement.weekday(), "month": event.date_evenement.month,
                "hour": event.date_evenement.hour, "capacity": event.capacite,
                "has_campaign": int(bool(event.campagne_id)),
                "city": event.ville or "", "category": category_key,
            }
            pre_cluster, pre_reason = assign_organizer_cluster(pre_features)
            accepted = accepted_by_event[event.pk]
            verified = present_by_event[event.pk]
            retro_features = {
                **pre_features,
                "accepted_real": accepted,  # numerical demo count for a legacy synthetic artifact only
                "participation_rate": verified / accepted if accepted else 0.0,
            }
            retro_cluster, retro_reason = assign_organizer_cluster(retro_features, retrospective=True)
            insights.append({
                "event_id": event.pk, "event_title": event.titre, "category": category,
                "capacity": event.capacite, "pre_event_cluster": pre_cluster,
                "retrospective_cluster": retro_cluster,
                "accepted_demo": accepted, "verified_presences": verified,
                "unknown": sum(1 for row in participations if row.evenement_id == event.pk and row.date_arrivee is None
                                and not (latest_decisions.get(row.pk) and latest_decisions[row.pk].action == AttendanceDecision.Action.ABSENCE_CONFIRMED)),
                "pre_event_reason": pre_reason, "retrospective_reason": retro_reason,
            })

        artifact_states = artifact_status()
        modules = {
            "attendance": {"status": "experimental_demo" if artifact_states["attendance"]["available"] else "not_available",
                           "production_active": False, "artifact": artifact_states["attendance"]["artifact"],
                           "accepted": len(participations), "verified_presences": outcome_counts["verified_present"],
                           "explicit_simulated_absences": outcome_counts["explicitly_absent"],
                           "unknown": outcome_counts["unknown"], "predictions": attendance_rows,
                           "trend_by_event": attendance_by_event},
            "capacity": {"status": "experimental_demo" if artifact_states["capacity"]["available"] else "not_available",
                         "production_active": False, "artifact": artifact_states["capacity"]["artifact"],
                         "forecasts": capacity_rows},
            "qr_security": {"status": "experimental_demo" if artifact_states["qr_security"]["available"] else "not_available",
                            "production_active": False, "artifact": artifact_states["qr_security"]["artifact"],
                            "groups": qr_rows, "alerts_require_human_review": True,
                            "fraud_conclusions": False},
            "organizer_insights": {"status": "experimental_demo" if artifact_states["organizer_pre_event"]["available"] else "descriptive_demo",
                                   "production_active": False,
                                   "pre_event_clusters": sum(row["pre_event_cluster"] is not None for row in insights),
                                   "retrospective_clusters": sum(row["retrospective_cluster"] is not None for row in insights),
                                   "category_counts": dict(category_counts), "events": insights},
        }
        return Response({
            "demo": True,
            "synthetic": True,
            "notice": "Démonstration — données synthétiques. Ces sorties expérimentales ne sont pas validées pour de vrais citoyens et ne sont jamais actives en production.",
            "scope": "citizen_own_demo_participations" if role == "citoyen" else "organizer_owned_demo_events" if role == "organisateur" else "all_demo_data",
            "filters": {"event": event_id, "from": start, "to": end},
            "event_options": [{"id": event.pk, "title": event.titre, "date": event.date_evenement} for event in event_rows],
            "modules": modules,
            "artifact_status": artifact_states,
        })
