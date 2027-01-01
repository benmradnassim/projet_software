"""Unsupervised QR behavior candidate; alerts always require human review."""

from collections import defaultdict
from datetime import datetime, time, timedelta, timezone as datetime_timezone
from hashlib import sha256

from django.db.models import F, Q

from api.components.campagne.models import Campagne
from api.components.evenement.models import Evenement
from ..models import QRBehaviorReview, QRObservationGroup, QRObservationGroupReview, QRValidationAttempt
from api.components.provenance import DataProvenance, combine_provenance
from .common import load_signed_artifact, ready_status

MIN_ATTEMPTS = 500
MIN_GROUPS = 50


def extract_dataset(*, now=None, organizer=None):
    from django.utils import timezone
    now = now or timezone.now()
    rows = QRValidationAttempt.objects.filter(
        scanner_is_demo=False, participant_is_demo=False, scanner__isnull=False, attempted_at__lte=now,
        data_provenance=DataProvenance.REAL,
        scanner__is_demo=False,
        scanner__data_provenance=DataProvenance.REAL,
    ).filter(
        (
            Q(
                evenement__isnull=False, campagne__isnull=True,
                participation_evenement__isnull=False,
                participation_evenement__data_provenance=DataProvenance.REAL,
                participation_evenement__utilisateur__is_demo=False,
                participation_evenement__utilisateur__data_provenance=DataProvenance.REAL,
                participation_evenement__evenement_id=F("evenement_id"),
                evenement__data_provenance=DataProvenance.REAL,
                evenement__organisateur__is_demo=False,
                evenement__organisateur__data_provenance=DataProvenance.REAL,
            )
            & (
                Q(evenement__campagne__isnull=True)
                | Q(
                    evenement__campagne__data_provenance=DataProvenance.REAL,
                    evenement__campagne__organisateur__is_demo=False,
                    evenement__campagne__organisateur__data_provenance=DataProvenance.REAL,
                )
            )
        )
        | Q(
            evenement__isnull=True, campagne__isnull=False,
            participation_campagne__isnull=False,
            participation_campagne__data_provenance=DataProvenance.REAL,
            participation_campagne__utilisateur__is_demo=False,
            participation_campagne__utilisateur__data_provenance=DataProvenance.REAL,
            participation_campagne__campagne_id=F("campagne_id"),
            campagne__data_provenance=DataProvenance.REAL,
            campagne__organisateur__is_demo=False,
            campagne__organisateur__data_provenance=DataProvenance.REAL,
        )
    )
    if organizer is not None and getattr(organizer, "role", None) != "admin" and not organizer.is_staff:
        rows = rows.filter(Q(evenement__organisateur=organizer) | Q(campagne__organisateur=organizer))
    rows = list(rows.only("pk", "evenement_id", "campagne_id", "attempted_at", "qr_fingerprint", "succeeded", "reason"))
    reviewed = dict(QRBehaviorReview.objects.filter(
        attempt_id__in=[row.pk for row in rows],
        data_provenance=DataProvenance.REAL,
        reviewed_by__is_demo=False,
        reviewed_by__data_provenance=DataProvenance.REAL,
    ).values_list("attempt_id", "decision"))
    groups = defaultdict(list)
    for attempt in rows:
        target = ("event", attempt.evenement_id) if attempt.evenement_id else ("campaign", attempt.campagne_id)
        bucket = (target, attempt.attempted_at.date())
        groups[bucket].append(attempt)

    group_keys = {}
    for (target, day), attempts in groups.items():
        group_keys[(target, day)] = _group_key(target, day, max(row.pk for row in attempts))
    latest_group_reviews = {}
    for review in QRObservationGroupReview.objects.filter(
        group__group_key__in=list(group_keys.values()), data_provenance=DataProvenance.REAL,
        reviewed_by__is_demo=False, reviewed_by__data_provenance=DataProvenance.REAL,
    ).select_related("group").order_by("group_id", "reviewed_at", "pk"):
        latest_group_reviews[review.group.group_key] = review.decision

    samples = []
    conflicting_review_groups = 0
    for (target, day), attempts in groups.items():
        fingerprints = [row.qr_fingerprint for row in attempts]
        decisions = {reviewed[row.pk] for row in attempts if row.pk in reviewed
                     and reviewed[row.pk] != QRBehaviorReview.Decision.INCONCLUSIVE}
        if len(decisions) > 1:
            conflicting_review_groups += 1
        key = group_keys[(target, day)]
        group_decision = latest_group_reviews.get(key)
        if group_decision is not None:
            label = 1 if group_decision == QRObservationGroupReview.Decision.UNUSUAL else (
                0 if group_decision == QRObservationGroupReview.Decision.EXPECTED else None
            )
        else:
            label = (1 if QRBehaviorReview.Decision.UNUSUAL in decisions else 0) if len(decisions) == 1 else None
        ordered_attempts = sorted(attempts, key=lambda row: (row.attempted_at, row.pk))
        first_at, last_at = ordered_attempts[0].attempted_at, ordered_attempts[-1].attempted_at
        window_start = timezone.make_aware(datetime.combine(day, time.min), datetime_timezone.utc)
        window_end = window_start + timedelta(days=1)
        samples.append({
            "group_key": key,
            "group_date": day,
            "window_start": window_start,
            "window_end": window_end,
            "snapshot_at": now,
            "target_type": target[0],
            "target_id": target[1],
            "last_attempt_id": max(row.pk for row in attempts),
            "label": label,
            "features": {
                "attempts": len(attempts),
                "failed_attempts": sum(not row.succeeded for row in attempts),
                "successes": sum(row.succeeded for row in attempts),
                "distinct_qr_fingerprints": len(set(fingerprints)),
                "repeated_fingerprint_attempts": len(fingerprints) - len(set(fingerprints)),
                "distinct_targets": 1,
                "active_minutes": max(0, int((last_at - first_at).total_seconds() / 60)),
                "has_event_target": int(target[0] == "event"),
            },
        })
    return {"samples": samples, "attempts": len(rows), "groups": len(samples),
            "reviewed_groups": sum(sample["label"] is not None for sample in samples),
            "conflicting_review_groups": conflicting_review_groups}


def fit_candidate(dataset):
    """Fit unsupervised features and validate alerts against human-reviewed groups."""
    from sklearn.ensemble import IsolationForest
    from sklearn.metrics import precision_score, recall_score
    samples = sorted(dataset["samples"], key=lambda sample: (sample["group_date"], str(sample.get("target_id"))))
    labeled = [sample for sample in samples if sample["label"] is not None]
    labels = [sample["label"] for sample in labeled]
    if (dataset["attempts"] < MIN_ATTEMPTS or len(samples) < MIN_GROUPS
            or len(labeled) < 200 or min(labels.count(0), labels.count(1)) < 50):
        return None, {"validated": False, "reason": f"Seuil requis: {MIN_ATTEMPTS} tentatives, {MIN_GROUPS} groupes et 200 groupes revus (50 par classe)."}
    split_at = max(1, int(len(samples) * 0.8))
    train, test = samples[:split_at], samples[split_at:]
    test_labeled = [sample for sample in test if sample["label"] is not None]
    if len(test_labeled) < 30 or len({sample["label"] for sample in test_labeled}) < 2:
        return None, {"validated": False, "reason": "La partition temporelle test doit avoir 30 groupes revus et les deux classes."}
    keys = list(samples[0]["features"])
    matrix = [[sample["features"][key] for key in keys] for sample in train]
    estimator = IsolationForest(n_estimators=200, contamination="auto", random_state=42)
    estimator.fit(matrix)
    test_x = [[sample["features"][key] for key in keys] for sample in test_labeled]
    predicted = (estimator.predict(test_x) == -1).astype(int)
    truth = [sample["label"] for sample in test_labeled]
    precision = float(precision_score(truth, predicted, zero_division=0))
    recall = float(recall_score(truth, predicted, zero_division=0))
    metrics = {"test_reviewed_groups": len(test_labeled), "precision": precision, "recall": recall}
    validated = precision >= 0.70 and recall >= 0.50
    return estimator, {"validated": validated, "candidate_fitted": True, "human_review_evaluation": True,
                       "metrics": metrics,
                       "reason": "Seuils precision/recall atteints." if validated else "Validation requise: précision ≥0,70 et rappel ≥0,50 sur la partition temporelle."}


def status(dataset=None):
    dataset = dataset or extract_dataset()
    result = ready_status(observations=dataset["attempts"], minimum=MIN_ATTEMPTS,
                          reason=f"Il faut au moins {MIN_GROUPS} groupes, puis des revues humaines pour évaluer les alertes.",
                          model_name="IsolationForest")
    result.update({"groups": dataset["groups"], "validated": False,
                   "reviewed_groups": dataset["reviewed_groups"],
                   "review_labels_available": dataset["reviewed_groups"] > 0,
                   "reason": (f"{dataset['attempts']}/{MIN_ATTEMPTS} tentatives QR réelles et fiables; aucune alerte ne peut être interprétée automatiquement comme fraude." if dataset["attempts"] < MIN_ATTEMPTS else "Les groupes doivent aussi avoir 200 revues humaines, 50 par classe, puis atteindre les seuils de précision/rappel.")})
    model, artifact = load_signed_artifact("qr_security")
    result["active"] = bool(model is not None and artifact.get("active")
                            and artifact["metadata"].get("evaluation", {}).get("human_review_evaluation"))
    result["validated"] = result["active"]
    return result


def score_alerts(dataset):
    """Return candidate anomaly groups for human review; caller must scope ownership."""
    model, artifact = load_signed_artifact("qr_security")
    if model is None or not artifact.get("metadata", {}).get("human_review_evaluation"):
        return None
    samples = dataset["samples"]
    if not samples:
        return []
    keys = list(samples[0]["features"])
    matrix = [[sample["features"][key] for key in keys] for sample in samples]
    scores = model.decision_function(matrix)
    predictions = model.predict(matrix)
    return [{"group_key": sample["group_key"], "target_type": sample["target_type"], "target_id": sample["target_id"],
             "group_date": sample["group_date"], "attempt_count": sample["features"]["attempts"],
             "anomaly_score": float(score)}
            for sample, prediction, score in zip(samples, predictions, scores) if prediction == -1]


def _group_key(target, day, last_attempt_id):
    return sha256(f"qr-observation-v1|{target[0]}|{target[1]}|{day.isoformat()}|{last_attempt_id}".encode()).hexdigest()


def materialize_observation_group(sample):
    """Persist the immutable aggregate a human is about to review."""
    target_type, target_id = sample["target_type"], sample["target_id"]
    target_filter = {"evenement_id" if target_type == "event" else "campagne_id": target_id}
    target = (QRValidationAttempt.objects.filter(**target_filter).select_related("evenement", "campagne").first())
    if target is None:
        raise ValueError("La cible du groupe QR n'existe plus.")
    features = sample["features"]
    defaults = {
        "target_type": QRValidationAttempt.TargetType.EVENEMENT if target_type == "event" else QRValidationAttempt.TargetType.CAMPAGNE,
        "evenement": target.evenement if target_type == "event" else None,
        "campagne": target.campagne if target_type == "campaign" else None,
        "window_start": sample["window_start"],
        "window_end": sample["window_end"],
        "snapshot_at": sample["snapshot_at"],
        "last_attempt_id": sample["last_attempt_id"],
        "attempt_count": features["attempts"],
        "successful_attempts": features["successes"],
        "failed_attempts": features["failed_attempts"],
        "distinct_qr_fingerprints": features["distinct_qr_fingerprints"],
        "repeated_fingerprint_attempts": features["repeated_fingerprint_attempts"],
        "active_minutes": features["active_minutes"],
    }
    group, _ = QRObservationGroup.objects.get_or_create(group_key=sample["group_key"], defaults=defaults)
    return group


def review_group(*, group, reviewer, decision, reason):
    if decision not in QRObservationGroupReview.Decision.values:
        raise ValueError("Décision de revue invalide.")
    if reason not in QRObservationGroupReview.Reason.values:
        raise ValueError("Motif de revue invalide.")
    latest = group.reviews.order_by("-reviewed_at", "-pk").first()
    return QRObservationGroupReview.objects.create(
        group=group, reviewed_by=reviewer, decision=decision, reason=reason,
        supersedes=latest,
    )


def observation_group_listing(*, organizer=None, now=None):
    # Synthetic demonstration groups are exposed only to the owning demo
    # organizer. The real extractor and real-only listing below stay unchanged.
    if organizer is not None and getattr(organizer, "is_demo", False):
        demo_groups = QRObservationGroup.objects.filter(
            data_provenance=DataProvenance.DEMO,
            evenement__organisateur=organizer,
        ).select_related("evenement").prefetch_related("reviews")
        result = []
        for group in demo_groups.order_by("-window_start", "group_key"):
            latest = group.reviews.filter(
                data_provenance=DataProvenance.DEMO,
                reviewed_by__is_demo=True,
                reviewed_by__data_provenance=DataProvenance.DEMO,
            ).order_by("-reviewed_at", "-pk").first()
            result.append({
                "group_key": group.group_key,
                "window_start": group.window_start,
                "window_end": group.window_end,
                "snapshot_at": group.snapshot_at,
                "target_title": group.evenement.titre if group.evenement_id else "Campagne de démonstration",
                "target_type": "event" if group.evenement_id else "campaign",
                "attempt_count": group.attempt_count,
                "successful_attempts": group.successful_attempts,
                "failed_attempts": group.failed_attempts,
                "repeated_fingerprint_attempts": group.repeated_fingerprint_attempts,
                "decision": latest.decision if latest else None,
                "reason": latest.reason if latest else None,
                "reviewed_at": latest.reviewed_at if latest else None,
                "review_id": latest.pk if latest else None,
                "correction_available": latest is not None,
                "demo": True,
            })
        return result

    dataset = extract_dataset(now=now, organizer=organizer)
    samples_by_key = {sample["group_key"]: sample for sample in dataset["samples"]}
    saved = QRObservationGroup.objects.filter(
        data_provenance=DataProvenance.REAL, group_key__in=samples_by_key,
    )
    if organizer is not None and getattr(organizer, "role", None) != "admin" and not organizer.is_staff:
        saved = saved.filter(Q(evenement__organisateur=organizer) | Q(campagne__organisateur=organizer))
    result = {}
    for group in saved.select_related("evenement", "campagne").prefetch_related("reviews"):
        latest = group.reviews.filter(
            data_provenance=DataProvenance.REAL,
            reviewed_by__is_demo=False,
            reviewed_by__data_provenance=DataProvenance.REAL,
        ).order_by("-reviewed_at", "-pk").first()
        result[group.group_key] = {
            "group_key": group.group_key,
            "window_start": group.window_start,
            "window_end": group.window_end,
            "snapshot_at": group.snapshot_at,
            "target_title": group.evenement.titre if group.evenement_id else group.campagne.titre,
            "target_type": "event" if group.evenement_id else "campaign",
            "attempt_count": group.attempt_count,
            "successful_attempts": group.successful_attempts,
            "failed_attempts": group.failed_attempts,
            "repeated_fingerprint_attempts": group.repeated_fingerprint_attempts,
            "decision": latest.decision if latest else None,
            "reason": latest.reason if latest else None,
            "reviewed_at": latest.reviewed_at if latest else None,
            "review_id": latest.pk if latest else None,
            "correction_available": latest is not None,
        }
    for sample in samples_by_key.values():
        if not (sample["features"]["failed_attempts"] or sample["features"]["repeated_fingerprint_attempts"]):
            continue
        target = (Evenement.objects.filter(pk=sample["target_id"]).values_list("titre", flat=True).first()
                  if sample["target_type"] == "event"
                  else Campagne.objects.filter(pk=sample["target_id"]).values_list("titre", flat=True).first())
        result.setdefault(sample["group_key"], {
            "group_key": sample["group_key"],
            "window_start": sample["window_start"],
            "window_end": sample["window_end"],
            "snapshot_at": sample["snapshot_at"],
            "target_title": target or ("Événement" if sample["target_type"] == "event" else "Campagne"),
            "target_type": sample["target_type"],
            "attempt_count": sample["features"]["attempts"],
            "successful_attempts": sample["features"]["successes"],
            "failed_attempts": sample["features"]["failed_attempts"],
            "repeated_fingerprint_attempts": sample["features"]["repeated_fingerprint_attempts"],
            "decision": None,
            "reason": None,
            "reviewed_at": None,
            "review_id": None,
            "correction_available": False,
        })
    return sorted(result.values(), key=lambda row: (row["window_start"], row["group_key"]), reverse=True)


def review_attempt(*, attempt, reviewer, decision, note=""):
    if decision not in QRBehaviorReview.Decision.values:
        raise ValueError("Décision de revue invalide.")
    existing = QRBehaviorReview.objects.filter(attempt=attempt).first()
    incoming_provenance = combine_provenance(attempt, reviewer)
    if existing is not None:
        if existing.data_provenance != incoming_provenance:
            raise ValueError("Une revue d'une autre provenance ne peut pas remplacer cette revue historique.")
        if existing.decision == decision and existing.reviewed_by_id == reviewer.pk and existing.note == str(note or "")[:240]:
            return existing
        raise ValueError("Cette tentative est déjà revue; utilisez une fenêtre de groupe pour ajouter une correction append-only.")
    return QRBehaviorReview.objects.create(
        attempt=attempt, reviewed_by=reviewer, decision=decision, note=str(note or "")[:240]
    )

