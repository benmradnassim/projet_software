"""Descriptive organizer metrics and cautiously gated event clustering."""

from collections import Counter
from django.utils import timezone

from api.components.evenement.models import Evenement
from ..models import EventRegistrationClosure
from api.components.provenance import DataProvenance
from .capacity import extract_dataset as extract_capacity_dataset
from .common import load_signed_artifact, ready_status

MIN_EVENTS = 20


def extract_pre_event_dataset(*, organizer=None, as_of=None):
    """Current pre-event view; no registration, attendance or other future outcomes."""
    reference_at = as_of or timezone.now()
    events = Evenement.objects.filter(
        data_provenance=DataProvenance.REAL,
        organisateur__is_demo=False,
        organisateur__data_provenance=DataProvenance.REAL,
        date_evenement__gt=reference_at,
    )
    if organizer is not None and getattr(organizer, "role", None) != "admin" and not organizer.is_staff:
        events = events.filter(organisateur=organizer)
    events = events.select_related("campagne", "campagne__organisateur", "organisateur")
    samples = []
    for event in events.order_by("date_evenement", "pk"):
        if event.campagne_id and (
            event.campagne.data_provenance != DataProvenance.REAL
            or event.campagne.organisateur.is_demo
            or event.campagne.organisateur.data_provenance != DataProvenance.REAL
        ):
            continue
        date = event.date_evenement
        samples.append({"event_id": event.pk, "event_at": date,
                        "reference_at": reference_at,
                        "features": {"weekday": date.weekday(), "month": date.month, "hour": date.hour,
                                     "capacity": event.capacite,
                                     "has_campaign": int(event.campagne_id is not None),
                                     "city": event.ville or "",
                                     "campaign_category": event.campagne.categorie if event.campagne_id else ""},
                        "feature_provenance": {
                            "calendar": event.data_provenance,
                            "city": event.data_provenance,
                            "capacity": event.data_provenance,
                            "campaign_category": event.campagne.data_provenance if event.campagne_id else DataProvenance.REAL,
                            "has_campaign": event.data_provenance,
                        },
                        "availability": "pre_event",
                        "outcome_fields_present": False})
    return samples


def extract_retrospective_dataset(*, organizer=None, as_of=None):
    """Closed-event outcome view, kept separate from pre-event feature rows."""
    rows = extract_capacity_dataset(as_of=as_of)
    if organizer is not None and getattr(organizer, "role", None) != "admin" and not organizer.is_staff:
        allowed_ids = set(Evenement.objects.filter(organisateur=organizer).values_list("pk", flat=True))
        rows = [row for row in rows if row["event_group"] in allowed_ids]
    result = []
    for row in rows:
        snapshot = EventRegistrationClosure.objects.select_related("event", "closed_by").get(event_id=row["event_group"])
        result.append({
            "event_id": row["event_group"],
            "event_at": row["event_at"],
            "registration_closed_at": row["registration_closed_at"],
            "attendance_closed_at": row["attendance_closed_at"],
            "availability": "retrospective_after_attendance_closure",
            "features": row["features"],
            "outcomes": {
                "accepted_count_at_close": row["accepted_count_at_close"],
                "accepted_real_count_at_close": row["accepted_real_count_at_close"],
                "accepted_demo_count_at_close": row["accepted_demo_count_at_close"],
                "accepted_unknown_count_at_close": row["accepted_unknown_count_at_close"],
                "verified_presence_count": row["verified_presence_count"],
                "explicit_absence_count": row["explicit_absence_count"],
                "unknown_result_count": row["unknown_result_count"],
            },
            "provenance": {
                "event": snapshot.event.data_provenance,
                "registration_snapshot": snapshot.data_provenance,
                "attendance_closure": snapshot.event.attendance_closure.data_provenance,
                "counts_partitioned_by_provenance": True,
            },
        })
    return result


def extract_dataset(*, organizer=None, as_of=None):
    """Compatibility alias for the ML-safe pre-event dataset."""
    return extract_pre_event_dataset(organizer=organizer, as_of=as_of)


def descriptive_report(samples):
    capacities = [row["features"]["capacity"] for row in samples]
    cities = Counter(row["features"]["city"] for row in samples)
    categories = Counter(row["features"]["campaign_category"] for row in samples)
    return {"events": len(samples), "availability": "pre_event", "outcomes_included": False,
            "mean_capacity": round(sum(capacities) / len(capacities), 2) if capacities else None,
            "cities": dict(cities), "campaign_categories": dict(categories),
            "kind": "descriptive_only", "predictions_available": False}


def evaluate_and_train(samples):
    from sklearn.cluster import KMeans
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.metrics import adjusted_rand_score, silhouette_score
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    if len(samples) < MIN_EVENTS:
        return None, {"validated": False, "reason": f"Il faut au moins {MIN_EVENTS} événements réels pour explorer des groupes."}
    numeric = ["weekday", "month", "hour", "capacity", "has_campaign"]
    transformer = ColumnTransformer([
        ("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), numeric),
        ("city", make_pipeline(SimpleImputer(strategy="most_frequent"), OneHotEncoder(handle_unknown="ignore")), ["city", "campaign_category"]),
    ])
    rows = [sample["features"] for sample in samples]
    matrix = transformer.fit_transform(rows)
    best = None
    for clusters in range(2, min(6, len(samples) // 3 + 1)):
        candidate = KMeans(n_clusters=clusters, n_init=20, random_state=42).fit(matrix)
        if len(set(candidate.labels_)) < 2:
            continue
        silhouette = float(silhouette_score(matrix, candidate.labels_))
        repeat = KMeans(n_clusters=clusters, n_init=20, random_state=43).fit(matrix)
        stability = float(adjusted_rand_score(candidate.labels_, repeat.labels_))
        if best is None or silhouette > best[1]:
            best = (candidate, silhouette, stability, clusters)
    if best is None:
        return None, {"validated": False, "reason": "Aucune partition non dégénérée n'a pu être évaluée."}
    estimator, silhouette, stability, clusters = best
    validated = silhouette >= 0.30 and stability >= 0.80
    return {"transformer": transformer, "clusterer": estimator}, {
        "validated": validated, "metrics": {"silhouette": silhouette, "stability_ari": stability,
                                                 "clusters": clusters, "events": len(samples)},
        "reason": "Groupes exploratoires stables." if validated else "Silhouette minimale 0,30 et stabilité ARI 0,80 requises."}


def status(samples=None):
    samples = samples if samples is not None else extract_dataset()
    result = ready_status(observations=len(samples), minimum=MIN_EVENTS,
                          reason="Le clustering est exploratoire et exige silhouette ≥ 0,30 et ARI ≥ 0,80.",
                          model_name="KMeans")
    result["descriptive"] = descriptive_report(samples)
    model, artifact = load_signed_artifact("organizer_insights")
    result["active"] = bool(model is not None and artifact.get("active"))
    return result


def assign_groups(samples):
    model, artifact = load_signed_artifact("organizer_insights")
    if model is None or not artifact.get("active") or not samples:
        return None
    rows = [sample["features"] for sample in samples]
    labels = model["clusterer"].predict(model["transformer"].transform(rows))
    return [{"event_id": sample["event_id"], "group": int(label)} for sample, label in zip(samples, labels)]

