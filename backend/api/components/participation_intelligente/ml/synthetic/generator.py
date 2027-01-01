"""Reproducible, privacy-safe synthetic data matching the four ML contracts."""

from datetime import datetime, timedelta, timezone
import random

from . import GENERATOR_VERSION


ORIGIN = "synthetic"
CITIES = ("Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul")
CATEGORIES = ("education", "environment", "solidarity", "health", "culture")


def _iso(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def generate_attendance(*, seed=20261231, events=100, participants_per_event=20, unknown_rate=0.12):
    """Create explicit presence/absence labels; unknown outcomes have label=None."""
    rng = random.Random(seed)
    start = datetime(2021, 1, 1, tzinfo=timezone.utc)
    rows = []
    for event_index in range(events):
        event_at = start + timedelta(days=event_index * 9, hours=rng.randrange(8, 19))
        city, category = rng.choice(CITIES), rng.choice(CATEGORIES)
        capacity = rng.randint(15, 180)
        has_campaign = rng.random() < 0.65
        for participant_index in range(participants_per_event):
            requested_days_before = rng.randint(1, 55)
            prior = rng.choices([0, 1, 2, 3, 4, 5], weights=[45, 22, 15, 9, 6, 3])[0]
            # A noisy signal, with a substantial random component.
            probability = max(0.12, min(0.88, 0.52 + prior * 0.035 - requested_days_before * 0.002 + rng.gauss(0, 0.08)))
            unknown = rng.random() < unknown_rate
            label = None if unknown else int(rng.random() < probability)
            resolved_at = None if unknown else event_at + timedelta(hours=rng.randint(2, 48))
            rows.append({
                "sample_id": f"att-e{event_index:04d}-p{participant_index:03d}",
                "event_group": f"synthetic-event-{event_index:04d}",
                "event_at": _iso(event_at),
                "label_at": _iso(resolved_at) if resolved_at else None,
                "label": label,
                "outcome": "unknown" if label is None else ("verified_present" if label else "explicitly_absent"),
                "features": {
                    "event_weekday": event_at.weekday(), "event_month": event_at.month,
                    "event_hour": event_at.hour, "event_capacity": capacity,
                    "event_city": city, "campaign_category": category if has_campaign else "",
                    "has_campaign": int(has_campaign),
                    "days_from_request_to_event": float(requested_days_before),
                    "prior_verified_attendances": prior,
                },
                "features_captured_at": _iso(event_at - timedelta(days=requested_days_before)),
                "synthetic": True,
            })
    return _dataset("attendance", seed, {"events": events, "participants_per_event": participants_per_event,
                                          "unknown_rate": unknown_rate}, rows)


def generate_capacity(*, seed=20261232, events=400):
    """Generate closed-event count targets independently from accepted counts."""
    rng = random.Random(seed)
    start = datetime(2020, 1, 1, tzinfo=timezone.utc)
    rows = []
    for index in range(events):
        event_at = start + timedelta(days=index * 3, hours=rng.randrange(8, 20))
        capacity = rng.randint(10, 250)
        accepted = min(capacity, max(0, int(rng.gauss(capacity * rng.uniform(0.22, 0.86), 3))))
        rate = max(0.05, min(0.95, 0.24 + 0.44 * (accepted / capacity) + rng.gauss(0, 0.15)))
        verified = min(accepted, max(0, round(accepted * rate + rng.gauss(0, 1.7))))
        rows.append({
            "event_group": f"synthetic-event-{index:04d}", "event_at": _iso(event_at),
            "closed_at": _iso(event_at + timedelta(hours=rng.randint(2, 12))),
            "features": {"weekday": event_at.weekday(), "month": event_at.month,
                         "hour": event_at.hour, "capacity": capacity,
                         "accepted_at_close": accepted, "city": rng.choice(CITIES),
                         "has_campaign": int(rng.random() < 0.65)},
            "target": verified, "target_kind": "verified_presence_count", "synthetic": True,
        })
    return _dataset("capacity", seed, {"events": events}, rows)


def generate_qr_security(*, seed=20261233, groups=600, attempts_target=10000):
    """Generate aggregate scanner/event/day behavior, never a fraud ground truth."""
    rng = random.Random(seed)
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    rows = []
    base_attempts, remainder = divmod(max(groups, attempts_target), groups)
    for index in range(groups):
        day = start + timedelta(days=index % 600)
        scenario = rng.choices(("ordinary", "technical_retries", "high_repeat", "rapid_mixed"),
                               weights=(0.78, 0.12, 0.06, 0.04))[0]
        attempts = max(1, base_attempts + (index < remainder) + rng.randint(-2, 2))
        if scenario == "ordinary":
            attempts = max(1, round(attempts * 0.55))
        else:
            attempts = max(5, round(attempts * rng.uniform(1.1, 1.9)))
        repeated = (rng.randint(0, attempts // 2) if scenario == "high_repeat" else
                    rng.randint(0, max(1, attempts // 5)) if scenario == "technical_retries" else
                    rng.randint(0, 2))
        failures = rng.randint(0, min(attempts, 2)) if scenario == "ordinary" else rng.randint(1, attempts)
        active_minutes = rng.randint(4, 120) if scenario == "ordinary" else rng.randint(1, 12)
        rows.append({
            "sample_id": f"qr-group-{index:05d}", "group_date": day.date().isoformat(),
            "features": {"attempts": attempts, "failed_attempts": failures,
                         "successes": attempts - failures,
                         "distinct_qr_fingerprints": max(1, attempts - repeated),
                         "repeated_fingerprint_attempts": repeated,
                         "distinct_targets": 1, "active_minutes": active_minutes,
                         "has_event_target": int(rng.random() < 0.75)},
            # Scenario is for synthetic evaluation only; it is not a fraud label.
            "scenario": scenario, "human_review_label": None, "synthetic": True,
        })
    return _dataset("qr_security", seed, {"groups": groups, "attempts_target": attempts_target,
                                          "attempts_generated": sum(row["features"]["attempts"] for row in rows)}, rows)


def generate_organizer_insights(*, seed=20261234, events=300):
    """Generate event profiles with noisy latent profiles for clustering experiments."""
    rng = random.Random(seed)
    start = datetime(2022, 1, 1, tzinfo=timezone.utc)
    profiles = (("local_small", 24, 0.34, 9), ("community_medium", 76, 0.52, 15),
                ("city_large", 170, 0.61, 18))
    rows = []
    for index in range(events):
        profile = rng.randrange(len(profiles))
        name, typical_capacity, typical_fill, hour = profiles[profile]
        event_at = start + timedelta(days=index * 4, hours=max(7, min(21, round(rng.gauss(hour, 2)))))
        capacity = max(8, round(rng.gauss(typical_capacity, typical_capacity * 0.23)))
        accepted = max(0, min(capacity, round(rng.gauss(capacity * typical_fill, max(2, capacity * 0.16)))))
        rows.append({
            "event_id": f"synthetic-insight-event-{index:04d}",
            "event_at": _iso(event_at), "latent_profile": name,
            "features": {"weekday": event_at.weekday(), "month": event_at.month,
                         "hour": event_at.hour, "capacity": capacity,
                         "accepted_real": accepted, "has_campaign": int(rng.random() < 0.62),
                         "city": rng.choice(CITIES)},
            "synthetic": True,
        })
    return _dataset("organizer_insights", seed, {"events": events}, rows)


def _dataset(module, seed, parameters, rows):
    return {"origin": ORIGIN, "generator_version": GENERATOR_VERSION,
            "module": module, "seed": seed, "parameters": parameters,
            "count": len(rows), "rows": rows}

