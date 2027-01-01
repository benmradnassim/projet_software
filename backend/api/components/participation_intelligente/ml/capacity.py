"""Capacity forecast from finalized verified attendance counts only."""

from django.db.models import Q
from django.conf import settings
from django.utils import timezone
from datetime import timedelta

from api.components.evenement.models import Evenement
from api.components.participation_evenement.models import DemandeParticipationEvenement as Participation
from ..models import AttendanceDecision, EventAttendanceClosure, EventRegistrationClosure, QRValidationAttempt
from api.components.provenance import DataProvenance
from .common import load_signed_artifact, ready_status

MIN_EVENTS = 30
FEATURES = ("weekday", "month", "hour", "capacity", "accepted_at_close", "city", "has_campaign")


def extract_dataset(*, as_of=None):
    cutoff = as_of or timezone.now()
    events = Evenement.objects.filter(
        registration_closure__isnull=False,
        registration_closure__data_provenance=DataProvenance.REAL,
        registration_closure__closed_by__is_demo=False,
        registration_closure__closed_by__data_provenance=DataProvenance.REAL,
        registration_closure__closed_at__lte=cutoff,
        attendance_closure__isnull=False,
        attendance_closure__data_provenance=DataProvenance.REAL,
        attendance_closure__closed_by__is_demo=False,
        attendance_closure__closed_by__data_provenance=DataProvenance.REAL,
        attendance_closure__closed_at__lte=cutoff,
        attendance_closure__event_date_at_close__lte=cutoff,
        date_evenement__lte=cutoff,
        data_provenance=DataProvenance.REAL,
        organisateur__is_demo=False,
        organisateur__data_provenance=DataProvenance.REAL,
    ).filter(
        Q(campagne__isnull=True) | Q(
            campagne__data_provenance=DataProvenance.REAL,
            campagne__organisateur__is_demo=False,
            campagne__organisateur__data_provenance=DataProvenance.REAL,
        )
    ).select_related(
        "campagne", "attendance_closure", "attendance_closure__closed_by",
        "registration_closure", "registration_closure__closed_by", "organisateur",
    )
    samples = []
    for event in events.order_by("attendance_closure__event_date_at_close", "pk"):
        accepted = list(Participation.objects.filter(
            evenement=event,
            statut=Participation.Statut.ACCEPTEE,
            data_provenance=DataProvenance.REAL,
            utilisateur__is_demo=False,
            utilisateur__data_provenance=DataProvenance.REAL,
        ).values_list("pk", "date_arrivee"))
        accepted_ids = [pk for pk, _ in accepted]
        registration = event.registration_closure
        if registration.accepted_real_count_at_close != len(accepted):
            continue
        reliable = set(QRValidationAttempt.objects.filter(
            participation_evenement_id__in=accepted_ids, succeeded=True,
            reason=QRValidationAttempt.Reason.SUCCESS, scanner_is_demo=False,
            participant_is_demo=False, attempted_at__lte=event.attendance_closure.closed_at,
            data_provenance=DataProvenance.REAL,
            scanner__is_demo=False, scanner__data_provenance=DataProvenance.REAL,
            participation_evenement__data_provenance=DataProvenance.REAL,
            participation_evenement__utilisateur__is_demo=False,
            participation_evenement__utilisateur__data_provenance=DataProvenance.REAL,
            evenement=event,
            attempted_at__gte=event.date_evenement - timedelta(minutes=max(0, int(getattr(settings, "QR_CHECKIN_EARLY_MINUTES", 0)))),
        ).values_list("participation_evenement_id", flat=True))
        present = sum(arrival is not None and pk in reliable for pk, arrival in accepted)
        decisions = AttendanceDecision.objects.filter(
            participation_id__in=accepted_ids,
            decided_at__lte=cutoff,
            data_provenance=DataProvenance.REAL,
            decided_by__is_demo=False,
            decided_by__data_provenance=DataProvenance.REAL,
        ).select_related("decided_by").order_by("participation_id", "decided_at", "pk")
        latest = {}
        for decision in decisions:
            latest[decision.participation_id] = decision
        explicitly_absent = sum(
            arrival is None
            and (decision := latest.get(pk)) is not None
            and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED
            and decision.decided_at >= event.attendance_closure.closed_at
            for pk, arrival in accepted
        )
        unknown = max(0, len(accepted) - present - explicitly_absent)
        date = event.attendance_closure.event_date_at_close
        samples.append({
            "event_group": event.pk,
            "event_at": date,
            "registration_closed_at": registration.closed_at,
            "attendance_closed_at": event.attendance_closure.closed_at,
            "features": {
                "weekday": registration.event_date_at_close.weekday(),
                "month": registration.event_date_at_close.month,
                "hour": registration.event_date_at_close.hour,
                "capacity": registration.capacity_at_close,
                "accepted_at_close": registration.accepted_real_count_at_close,
                "city": registration.city_at_close,
                "has_campaign": int(registration.has_campaign_at_close),
            },
            "accepted_count_at_close": registration.accepted_count_at_close,
            "accepted_real_count_at_close": registration.accepted_real_count_at_close,
            "accepted_demo_count_at_close": registration.accepted_demo_count_at_close,
            "accepted_unknown_count_at_close": registration.accepted_unknown_count_at_close,
            "verified_presence_count": present,
            "explicit_absence_count": explicitly_absent,
            "unknown_result_count": unknown,
            "target": present,
        })
    return samples


def evaluate_and_train(samples):
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import PoissonRegressor
    from sklearn.metrics import mean_absolute_error, mean_squared_error
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    import math

    if len(samples) < MIN_EVENTS:
        return None, {"validated": False, "reason": f"Il faut au moins {MIN_EVENTS} événements clôturés et résolus."}
    ordered = sorted(samples, key=lambda row: (row["event_at"], str(row["event_group"])))
    test_n = max(6, math.ceil(len(ordered) * 0.2))
    train, test = ordered[:-test_n], ordered[-test_n:]
    if len(train) < 12 or not test or any(row["target"] < 0 for row in ordered):
        return None, {"validated": False, "reason": "Partition temporelle insuffisante ou cible invalide."}
    numeric = ["weekday", "month", "hour", "capacity", "accepted_at_close", "has_campaign"]
    preprocessor = ColumnTransformer([
        ("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), numeric),
        ("city", make_pipeline(SimpleImputer(strategy="most_frequent"), OneHotEncoder(handle_unknown="ignore")), ["city"]),
    ])
    estimator = make_pipeline(preprocessor, PoissonRegressor(alpha=1.0, max_iter=1000))
    x_train = [row["features"] for row in train]
    y_train = [row["target"] for row in train]
    x_test = [row["features"] for row in test]
    y_test = [row["target"] for row in test]
    estimator.fit(x_train, y_train)
    predictions = [max(0.0, float(value)) for value in estimator.predict(x_test)]
    baseline = sum(y_train) / len(y_train)
    mae = float(mean_absolute_error(y_test, predictions))
    baseline_mae = float(mean_absolute_error(y_test, [baseline] * len(y_test)))
    rmse = float(mean_squared_error(y_test, predictions) ** 0.5)
    metrics = {"test_events": len(test), "mae": mae, "baseline_mae": baseline_mae, "rmse": rmse}
    validated = mae < baseline_mae
    return estimator, {"validated": validated, "metrics": metrics,
                       "reason": "Critère MAE atteint." if validated else "Le modèle ne dépasse pas le baseline MAE."}


def predict_capacity(features):
    model, status = load_signed_artifact("capacity")
    if model is None:
        return None, status
    return max(0.0, float(model.predict([features])[0])), status


def status(samples=None):
    samples = samples if samples is not None else extract_dataset()
    result = ready_status(observations=len(samples), minimum=MIN_EVENTS,
                          reason="Le jeu test doit contenir au moins six événements et battre le baseline MAE.",
                          model_name="PoissonRegressor")
    result["verified_presence_labels"] = sum(row["target"] for row in samples)
    result["events"] = len(samples)
    model, artifact = load_signed_artifact("capacity")
    result["active"] = bool(model is not None and artifact.get("active"))
    if not result["active"] and len(samples) < MIN_EVENTS:
        result["reason"] = f"Données insuffisantes : {len(samples)}/{MIN_EVENTS} événements clôturés avec présence vérifiée."
    return result

