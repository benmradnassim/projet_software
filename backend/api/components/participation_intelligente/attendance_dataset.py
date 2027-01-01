"""Extraction privacy-minimale des résultats de présence explicitement connus.

Ce module prépare des observations, mais n'entraîne ni ne charge un modèle.
"""

from datetime import date, datetime, time, timedelta, timezone as datetime_timezone
import math
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from api.components.participation_evenement.models import DemandeParticipationEvenement
from api.components.provenance import DataProvenance
from .models import AttendanceDecision, AttendanceFeatureSnapshot, EventAttendanceClosure, QRValidationAttempt


def _aware(value):
    if value is None:
        return timezone.now()
    if isinstance(value, date) and not isinstance(value, datetime):
        value = datetime.combine(value, time.max)
    if timezone.is_naive(value):
        value = timezone.make_aware(value, datetime_timezone.utc)
    return value


def capture_attendance_feature_snapshot(participation, *, captured_at=None):
    """Capture uniquement du contexte non sensible au moment de l'acceptation."""
    if participation.statut != DemandeParticipationEvenement.Statut.ACCEPTEE:
        raise ValueError("Un snapshot ne peut être capturé que pour une participation acceptée.")
    if participation.utilisateur.is_demo:
        return None
    captured_at = _aware(captured_at)
    event = participation.evenement
    event_date = event.date_evenement
    previous_attendances = QRValidationAttempt.objects.filter(
        participation_evenement__utilisateur_id=participation.utilisateur_id,
        participation_evenement__statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
        participation_evenement__date_arrivee__lt=captured_at,
        participation_evenement__data_provenance=DataProvenance.REAL,
        participation_evenement__utilisateur__is_demo=False,
        participation_evenement__utilisateur__data_provenance=DataProvenance.REAL,
        participation_evenement__evenement__data_provenance=DataProvenance.REAL,
        participation_evenement__evenement__organisateur__is_demo=False,
        participation_evenement__evenement__organisateur__data_provenance=DataProvenance.REAL,
        data_provenance=DataProvenance.REAL,
        reason=QRValidationAttempt.Reason.SUCCESS,
        succeeded=True,
        scanner__is_demo=False,
        scanner__data_provenance=DataProvenance.REAL,
        scanner_is_demo=False,
        participant_is_demo=False,
        attempted_at__lt=captured_at,
    ).values("participation_evenement_id").distinct().count()
    days = Decimal(str((event_date - participation.date_demande).total_seconds() / 86400)).quantize(Decimal("0.001"))
    snapshot, _ = AttendanceFeatureSnapshot.objects.get_or_create(
        participation=participation,
        defaults={
            "captured_at": captured_at,
            "event_date_at_acceptance": event_date,
            "event_weekday": event_date.weekday(),
            "event_month": event_date.month,
            "event_hour": event_date.hour,
            "event_capacity": event.capacite,
            "event_city": event.ville or "",
            "campaign_category": event.campagne.categorie if event.campagne_id else "",
            "has_campaign": event.campagne_id is not None,
            "days_from_request_to_event": days,
            "prior_verified_attendances": previous_attendances,
        },
    )
    return snapshot


def extract_attendance_outcomes(*, as_of=None):
    """Extract only reliable, pre-event features and finalized attendance outcomes.

    A positive label needs a linked successful QR attempt, a real scanner and
    participant snapshot, and an attempt inside the configured check-in window.
    Old attendance rows without this provenance remain visible to the product but
    are excluded from model samples. No PII is included in returned samples.
    """
    cutoff = _aware(as_of)
    accepted = list(
        DemandeParticipationEvenement.objects.filter(
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            evenement__date_evenement__lte=cutoff,
            evenement__attendance_closure__closed_at__lte=cutoff,
            evenement__attendance_closure__event_date_at_close__lte=cutoff,
        )
        .select_related(
            "utilisateur", "evenement", "evenement__organisateur", "evenement__campagne",
            "evenement__campagne__organisateur",
            "evenement__attendance_closure", "evenement__attendance_closure__closed_by",
            "attendance_feature_snapshot",
        )
        .order_by("evenement__attendance_closure__event_date_at_close", "pk")
    )
    ids = [row.pk for row in accepted]
    decisions = AttendanceDecision.objects.filter(
        participation_id__in=ids,
        decided_at__lte=cutoff,
    ).select_related("decided_by").order_by("participation_id", "decided_at", "pk")
    latest_by_participation = {}
    for decision in decisions:
        latest_by_participation[decision.participation_id] = decision
    qr_attempts = QRValidationAttempt.objects.filter(
        participation_evenement_id__in=ids,
        reason=QRValidationAttempt.Reason.SUCCESS,
        succeeded=True,
        attempted_at__lte=cutoff,
    ).select_related(
        "scanner", "evenement", "campagne", "participation_evenement__utilisateur",
    ).order_by("participation_evenement_id", "attempted_at", "pk")
    successful_attempts = {}
    for attempt in qr_attempts:
        successful_attempts.setdefault(attempt.participation_evenement_id, []).append(attempt)

    samples = []
    unknown_count = 0
    inconsistent_count = 0
    labeled_user_ids = set()
    event_ids = set()
    reliable_presence_count = 0
    usable_absence_count = 0
    presence_exclusions = {}
    absence_exclusions = {}
    demo_participants_excluded = 0
    demo_provenance_excluded = 0
    non_real_provenance_excluded = 0

    def exclude(bucket, reason):
        bucket[reason] = bucket.get(reason, 0) + 1

    for participation in accepted:
        decision = latest_by_participation.get(participation.pk)
        if (
            decision
            and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED
            and (
                decision.decided_by.is_demo
                or decision.decided_by.data_provenance != DataProvenance.REAL
                or decision.data_provenance != DataProvenance.REAL
            )
        ):
            reason = "decideur_demo" if decision.decided_by.is_demo else "provenance_decision_inconnue_ou_non_reelle"
            exclude(absence_exclusions, reason)
            unknown_count += 1
            continue
        if (
            participation.data_provenance != DataProvenance.REAL
            or participation.utilisateur.is_demo
            or participation.utilisateur.data_provenance != DataProvenance.REAL
            or participation.evenement.data_provenance != DataProvenance.REAL
            or participation.evenement.organisateur.is_demo
            or participation.evenement.organisateur.data_provenance != DataProvenance.REAL
            or (
                participation.evenement.campagne_id
                and (
                    participation.evenement.campagne.data_provenance != DataProvenance.REAL
                    or participation.evenement.campagne.organisateur.is_demo
                    or participation.evenement.campagne.organisateur.data_provenance != DataProvenance.REAL
                )
            )
        ):
            if participation.data_provenance == DataProvenance.DEMO:
                demo_participants_excluded += 1
                demo_provenance_excluded += 1
            elif (
                participation.evenement.data_provenance == DataProvenance.DEMO
                or participation.evenement.organisateur.data_provenance == DataProvenance.DEMO
            ):
                demo_provenance_excluded += 1
            else:
                non_real_provenance_excluded += 1
            continue
        closure = participation.evenement.attendance_closure
        if (
            closure.data_provenance != DataProvenance.REAL
            or closure.closed_by.is_demo
            or closure.closed_by.data_provenance != DataProvenance.REAL
        ):
            if closure.data_provenance == DataProvenance.DEMO:
                demo_provenance_excluded += 1
            else:
                non_real_provenance_excluded += 1
            continue
        arrival = participation.date_arrivee
        label = None
        label_at = None
        if arrival is not None and arrival <= cutoff:
            if decision and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED:
                inconsistent_count += 1
            candidates = successful_attempts.get(participation.pk, [])
            if not candidates:
                exclude(presence_exclusions, "provenance_qr_inconnue")
                unknown_count += 1
                continue
            attempt = candidates[0]
            if attempt.participant_is_demo is None:
                exclude(presence_exclusions, "participant_provenance_inconnue")
                unknown_count += 1
                continue
            if attempt.participant_is_demo:
                exclude(presence_exclusions, "participant_demo")
                unknown_count += 1
                continue
            if attempt.scanner_is_demo is None:
                exclude(presence_exclusions, "scanner_provenance_inconnue")
                unknown_count += 1
                continue
            if attempt.scanner_is_demo:
                exclude(presence_exclusions, "scanner_demo")
                unknown_count += 1
                continue
            if attempt.scanner is None:
                exclude(presence_exclusions, "scanner_provenance_inconnue")
                unknown_count += 1
                continue
            if attempt.scanner.is_demo:
                exclude(presence_exclusions, "scanner_demo")
                unknown_count += 1
                continue
            if attempt.scanner.data_provenance != DataProvenance.REAL:
                exclude(presence_exclusions, "scanner_provenance_inconnue")
                unknown_count += 1
                continue
            if (
                attempt.participation_evenement_id != participation.pk
                or attempt.evenement_id != participation.evenement_id
                or attempt.participant_is_demo
                or attempt.participation_evenement.data_provenance != DataProvenance.REAL
                or attempt.participation_evenement.utilisateur.is_demo
                or attempt.participation_evenement.utilisateur.data_provenance != DataProvenance.REAL
            ):
                exclude(presence_exclusions, "participant_provenance_inconnue")
                unknown_count += 1
                continue
            if attempt.data_provenance != DataProvenance.REAL:
                exclude(presence_exclusions, "provenance_qr_inconnue_ou_non_reelle")
                unknown_count += 1
                continue
            opens_at = participation.evenement.date_evenement - timedelta(
                minutes=max(0, int(getattr(settings, "QR_CHECKIN_EARLY_MINUTES", 0)))
            )
            if attempt.attempted_at < opens_at or attempt.attempted_at > closure.closed_at:
                exclude(presence_exclusions, "hors_fenetre_ou_apres_cloture")
                unknown_count += 1
                continue
            label = 1
            label_at = arrival
            reliable_presence_count += 1
        elif decision and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED:
            if (
                decision.decided_by.is_demo
                or decision.decided_by.data_provenance != DataProvenance.REAL
                or decision.data_provenance != DataProvenance.REAL
            ):
                reason = "decideur_demo" if decision.decided_by.is_demo else "provenance_decision_inconnue_ou_non_reelle"
                exclude(absence_exclusions, reason)
                unknown_count += 1
                continue
            if decision.decided_at < closure.closed_at:
                exclude(absence_exclusions, "confirmation_avant_cloture")
                unknown_count += 1
                continue
            label = 0
            label_at = decision.decided_at
        else:
            unknown_count += 1
            continue

        try:
            snapshot = participation.attendance_feature_snapshot
        except AttendanceFeatureSnapshot.DoesNotExist:
            snapshot = None
        if snapshot is None:
            bucket = presence_exclusions if label == 1 else absence_exclusions
            exclude(bucket, "snapshot_manquant")
            continue
        if snapshot.data_provenance != DataProvenance.REAL:
            bucket = presence_exclusions if label == 1 else absence_exclusions
            exclude(bucket, "provenance_snapshot_non_reelle_ou_inconnue")
            continue
        if snapshot.captured_at > participation.evenement.date_evenement or snapshot.captured_at > label_at:
            bucket = presence_exclusions if label == 1 else absence_exclusions
            exclude(bucket, "caracteristiques_capturees_apres_le_resultat_ou_evenement")
            continue
        event = participation.evenement
        features = {
            "event_weekday": snapshot.event_weekday,
            "event_month": snapshot.event_month,
            "event_hour": snapshot.event_hour,
            "event_capacity": snapshot.event_capacity,
            "event_city": snapshot.event_city,
            "campaign_category": snapshot.campaign_category,
            "has_campaign": int(snapshot.has_campaign),
            "days_from_request_to_event": float(snapshot.days_from_request_to_event),
            "prior_verified_attendances": snapshot.prior_verified_attendances,
        }
        samples.append({
            "event_group": event.pk,
            "event_at": event.attendance_closure.event_date_at_close,
            "label_at": label_at,
            "label": label,
            "features": features,
        })
        labeled_user_ids.add(participation.utilisateur_id)
        event_ids.add(event.pk)
        if label == 0:
            usable_absence_count += 1

    minimum_total = int(getattr(settings, "ATTENDANCE_MIN_LABELED_OUTCOMES", 100))
    minimum_each_class = int(getattr(settings, "ATTENDANCE_MIN_PER_CLASS", 20))
    minimum_events = int(getattr(settings, "ATTENDANCE_MIN_COMPLETED_EVENTS", 10))
    training_present = sum(sample["label"] == 1 for sample in samples)
    training_absent = sum(sample["label"] == 0 for sample in samples)
    enough = (
        len(samples) >= minimum_total
        and training_present >= minimum_each_class
        and training_absent >= minimum_each_class
        and len(event_ids) >= minimum_events
    )
    if enough:
        reason = "Le volume minimal de labels et d'événements est atteint; une évaluation reste obligatoire avant toute activation."
    else:
        reason = (
            "Données insuffisantes : seuils requis — "
            f"{minimum_total} résultats étiquetés, {minimum_each_class} de chaque classe et "
            f"{minimum_events} événements clôturés."
        )

    return {
        "samples": samples,
        "summary": {
            "accepted_closed": len(accepted),
            "participations_analyzed": len(accepted),
            "demo_participants_excluded": demo_participants_excluded,
            "demo_provenance_excluded": demo_provenance_excluded,
            "non_real_provenance_excluded": non_real_provenance_excluded,
            "present": sum(sample["label"] == 1 for sample in samples),
            "explicitly_absent": usable_absence_count,
            "reliable_presences": reliable_presence_count,
            "presences_excluded": sum(presence_exclusions.values()),
            "presence_exclusion_reasons": presence_exclusions,
            "usable_explicit_absences": usable_absence_count,
            "absence_exclusions": absence_exclusions,
            "unknown_results": unknown_count,
            "unknown_excluded": unknown_count,
            "inconsistent_excluded": inconsistent_count,
            "snapshot_missing_excluded": presence_exclusions.get("snapshot_manquant", 0) + absence_exclusions.get("snapshot_manquant", 0),
            "labeled": len(samples),
            "training_presences": sum(sample["label"] == 1 for sample in samples),
            "training_absences": sum(sample["label"] == 0 for sample in samples),
            "training_present": training_present,
            "training_absent": training_absent,
            "users": len(labeled_user_ids),
            "events": len(event_ids),
            "minimum_data_gate_passed": enough,
            "reason": reason,
            "as_of": cutoff,
        },
    }


def descriptive_attendance_baseline(dataset):
    """Taux brut descriptif des labels connus; ce n'est pas une prédiction ML."""
    summary = dataset["summary"]
    denominator = summary["present"] + summary["explicitly_absent"]
    return {
        "kind": "descriptive_only",
        "observations": denominator,
        "presence_rate": round(summary["present"] / denominator, 4) if denominator else None,
        "minimum_data_gate_passed": summary["minimum_data_gate_passed"],
        "reason": summary["reason"],
    }


def split_attendance_temporally(samples, *, test_fraction=0.2, validation_fraction=0.2):
    """Sépare les événements entiers par date; aucun événement ne traverse un split."""
    if not 0 < test_fraction < 1 or not 0 < validation_fraction < 1 or test_fraction + validation_fraction >= 1:
        raise ValueError("Les fractions de test et validation doivent être positives et leur somme inférieure à 1.")
    events = {}
    for sample in samples:
        events.setdefault(sample["event_group"], sample["event_at"])
    ordered = sorted(events, key=lambda event_id: (events[event_id], str(event_id)))
    if len(ordered) < 3:
        return {"ready": False, "reason": "Il faut au moins trois événements distincts pour un split temporel train/validation/test.", "train": [], "validation": [], "test": []}

    test_count = max(1, math.ceil(len(ordered) * test_fraction))
    validation_count = max(1, math.ceil(len(ordered) * validation_fraction))
    train_count = len(ordered) - test_count - validation_count
    if train_count < 1:
        return {"ready": False, "reason": "Trop peu d'événements distincts pour construire les trois partitions.", "train": [], "validation": [], "test": []}
    train_ids = set(ordered[:train_count])
    validation_ids = set(ordered[train_count:train_count + validation_count])
    test_ids = set(ordered[train_count + validation_count:])
    return {
        "ready": True,
        "reason": "Partitions chronologiques au niveau événement; les observations d'un même événement restent ensemble.",
        "train": [sample for sample in samples if sample["event_group"] in train_ids],
        "validation": [sample for sample in samples if sample["event_group"] in validation_ids],
        "test": [sample for sample in samples if sample["event_group"] in test_ids],
    }
