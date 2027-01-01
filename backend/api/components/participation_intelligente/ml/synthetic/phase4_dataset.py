"""Large coherent Phase 4 synthetic dataset extension to the existing lab.

This generator is self-contained and deterministic, but deliberately reuses the
existing synthetic lab's JSONL/atomic-write conventions. It has no Django ORM
imports and cannot write to SQLite or production artefact paths.
"""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import random
import statistics

import numpy as np
import sklearn

from .storage import _atomic_write

GENERATOR_VERSION = "4.0.0"
SEEDS = (20270401, 20270402, 20270403, 20270404, 20270405)
CITIES = ("Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul", "Gabes", "Kairouan")
CATEGORIES = ("education", "environment", "solidarity", "health", "culture", "accessibility")
DATASET_FILES = (
    "attendance", "capacity", "qr_security",
    "organizer_insights_pre_event", "organizer_insights_retrospective",
)


def _iso(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _partition_ranges(count):
    train_end = max(1, int(count * 0.60))
    validation_end = max(train_end + 1, int(count * 0.80))
    validation_end = min(validation_end, count - 1)
    if count < 3 or train_end < 1 or validation_end <= train_end or validation_end >= count:
        raise ValueError("Each entity collection needs at least three non-empty partitions.")
    return {"train": (0, train_end), "validation": (train_end, validation_end),
            "test": (validation_end, count)}


def _allocate(total, proportions=(0.60, 0.20, 0.20)):
    first = int(total * proportions[0])
    second = int(total * proportions[1])
    third = total - first - second
    if min(first, second, third) < 1:
        raise ValueError("Each partition must receive at least one generated entity.")
    return {"train": first, "validation": second, "test": third}


def _evenly_select(values, count):
    if count < 1 or count > len(values):
        raise ValueError("Requested event selection cannot be represented by the source partition.")
    if count == len(values):
        return list(values)
    if count == 1:
        return [values[len(values) // 2]]
    return [values[round(index * (len(values) - 1) / (count - 1))] for index in range(count)]


def _event_template(seed, index, partition, organizer_id, rng, *, attended=False, attendees_per_event=100):
    event_at = datetime(2021, 1, 1, 10, tzinfo=timezone.utc) + timedelta(
        days=index * 0.92, hours=rng.randrange(0, 6))
    category = rng.choice(CATEGORIES)
    city = "" if rng.random() < 0.015 else rng.choice(CITIES)
    has_campaign = rng.random() < 0.58
    campaign_category = category if has_campaign else ""
    capacity = rng.choice((30, 50, 80, 120, 180, 250, 400, 600))
    if attended:
        capacity = max(capacity, attendees_per_event + 20)
    registration_closed_at = event_at - timedelta(days=rng.randint(5, 21))
    return {
        "event_id": f"syn-{seed}-event-{index:06d}",
        "event_order": index,
        "partition": partition,
        "organizer_id": organizer_id,
        "event_at": event_at,
        "registration_closed_at": registration_closed_at,
        "capacity": capacity,
        "city": city,
        "category": category,
        "campaign_category": campaign_category,
        "campaign_id": f"syn-{seed}-campaign-{index // 3:06d}" if has_campaign else None,
        "has_campaign": has_campaign,
    }


def _event_feature_row(event):
    date = event["event_at"]
    return {
        "weekday": date.weekday(), "month": date.month, "hour": date.hour,
        "capacity": event["capacity"], "has_campaign": int(event["has_campaign"]),
        "city": event["city"], "campaign_category": event["campaign_category"],
    }


def _scenario_rate(event, prior, request_days, rng):
    category_center = {
        "education": 0.62, "environment": 0.49, "solidarity": 0.55,
        "health": 0.59, "culture": 0.51, "accessibility": 0.57,
    }[event["category"]]
    city_effect = {"Tunis": .035, "Sfax": .015, "Sousse": .025,
                   "Bizerte": -.005, "Nabeul": .005, "Gabes": -.025,
                   "Kairouan": -.015, "": 0.0}[event["city"]]
    quarter_effect = (0.025 if event["event_at"].month in (3, 4, 5, 9, 10) else -0.015)
    rate = category_center + city_effect + quarter_effect + 0.022 * min(prior, 6)
    rate += 0.0014 * (request_days - 25) + rng.gauss(0, 0.075)
    return min(0.93, max(0.07, rate))


def _generate_attendance(seed, events, selected_events, participants_per_event, rng,
                         *, unknown_rate=0.08, missing_history_rate=0.10):
    row_counts = {part: len(selected_events[part]) * participants_per_event for part in selected_events}
    citizen_counts = {part: max(40, math.ceil(row_counts[part] / 4)) for part in row_counts}
    citizen_pools = {
        part: [f"syn-{seed}-citizen-{part}-{index:06d}" for index in range(count)]
        for part, count in citizen_counts.items()
    }
    histories = {citizen: 0 for values in citizen_pools.values() for citizen in values}
    rows, by_event = [], defaultdict(list)
    for part in ("train", "validation", "test"):
        for event in selected_events[part]:
            citizens = rng.sample(citizen_pools[part], participants_per_event)
            for citizen in citizens:
                prior = histories[citizen]
                # Requests must precede the registration close and acceptance.
                # The registration deadline is 5–21 days before the event.
                request_days = rng.randint(
                    int((event["event_at"] - event["registration_closed_at"]).total_seconds() / 86400) + 2,
                    75,
                )
                request_at = event["event_at"] - timedelta(days=request_days)
                accepted_at = request_at + timedelta(hours=rng.randint(1, 72))
                accepted_at = min(accepted_at, event["registration_closed_at"] - timedelta(minutes=1))
                unknown = rng.random() < unknown_rate
                probability = _scenario_rate(event, prior, request_days, rng)
                label = None if unknown else int(rng.random() < probability)
                if label == 1:
                    label_at = event["event_at"] + timedelta(minutes=rng.randint(0, 30))
                    histories[citizen] += 1
                    outcome = "verified_present"
                    reason = "synthetic_qr_success"
                elif label == 0:
                    label_at = event["event_at"] + timedelta(hours=rng.randint(2, 72))
                    outcome = "explicitly_absent"
                    reason = "synthetic_explicit_absence"
                else:
                    label_at = None
                    outcome = "unknown"
                    reason = "unresolved_synthetic_outcome"
                observed_prior = None if (prior > 0 and rng.random() < missing_history_rate) else prior
                features = {
                    "event_weekday": event["event_at"].weekday(),
                    "event_month": event["event_at"].month,
                    "event_hour": event["event_at"].hour,
                    "event_capacity": event["capacity"],
                    "event_city": event["city"],
                    "campaign_category": event["campaign_category"],
                    "has_campaign": int(event["has_campaign"]),
                    "days_from_request_to_event": round((event["event_at"] - request_at).total_seconds() / 86400, 3),
                    "prior_verified_attendances": observed_prior,
                }
                participation_id = f"syn-{seed}-participation-{event['event_order']:06d}-{citizen.rsplit('-', 1)[-1]}"
                row = {
                    "sample_id": f"syn-{seed}-attendance-{len(rows):07d}",
                    "participation_id": participation_id,
                    "citizen_id": citizen,
                    "event_group": event["event_id"],
                    "event_order": event["event_order"],
                    "citizen_partition": part,
                    "partition": part,
                    "event_at": _iso(event["event_at"]),
                    "request_at": _iso(request_at),
                    "accepted_at": _iso(accepted_at),
                    "prediction_as_of": _iso(accepted_at),
                    "features_captured_at": _iso(accepted_at),
                    "label_at": _iso(label_at) if label_at else None,
                    "label": label,
                    "outcome": outcome,
                    "label_reason": reason,
                    "history_status": ("new_citizen_no_history" if prior == 0 else
                                       "incomplete_history" if observed_prior is None else "history_available"),
                    "attendance_regime": ("low" if probability < .35 else "medium" if probability < .62 else "high"),
                    "features": features,
                    "origin": "synthetic",
                }
                rows.append(row)
                by_event[event["event_id"]].append(row)
    return rows, by_event, citizen_pools


def _capacity_for_event(seed, event, attendance_rows, rng, *, oversubscription_rate=0.02):
    if attendance_rows:
        accepted = len(attendance_rows)
        present = sum(row["label"] == 1 for row in attendance_rows)
        absent = sum(row["label"] == 0 for row in attendance_rows)
        unknown = sum(row["label"] is None for row in attendance_rows)
        scenario = "attendance_linked_event"
    else:
        options = (("underfilled", .10, .40), ("moderate_fill", .40, .78),
                   ("near_saturation", .82, .99), ("low_registration", 0.0, .12))
        scenario, low, high = options[event["event_order"] % len(options)]
        ratio = rng.uniform(low, high)
        accepted = round(event["capacity"] * ratio)
        if event["partition"] == "test" and rng.random() < oversubscription_rate:
            scenario = "oversubscribed_stress_test_only"
            accepted = event["capacity"] + rng.randint(1, max(2, round(event["capacity"] * .12)))
        base = {"education": .59, "environment": .46, "solidarity": .54,
                "health": .57, "culture": .50, "accessibility": .55}[event["category"]]
        period_effect = .07 if event["event_at"].year in (2023, 2024) else -.035
        presence_rate = min(.94, max(.05, base + period_effect + rng.gauss(0, .09)))
        present = min(accepted, event["capacity"], max(0, round(accepted * presence_rate + rng.gauss(0, max(1, accepted * .04)))))
        unknown = min(accepted - present, round(accepted * rng.uniform(.02, .12))) if accepted else 0
        absent = max(0, accepted - present - unknown)
    closure_at = event["event_at"] + timedelta(hours=rng.randint(2, 30))
    return {
        "event_group": event["event_id"],
        "event_at": _iso(event["event_at"]),
        "registration_closed_at": _iso(event["registration_closed_at"]),
        "attendance_closed_at": _iso(closure_at),
        "partition": event["partition"],
        "organizer_id": event["organizer_id"],
        "scenario": scenario,
        "features": {
            "weekday": event["event_at"].weekday(), "month": event["event_at"].month,
            "hour": event["event_at"].hour, "capacity": event["capacity"],
            "accepted_at_close": accepted, "city": event["city"],
            "has_campaign": int(event["has_campaign"]),
        },
        "accepted_count_at_close": accepted,
        "verified_presence_count": present,
        "explicit_absence_count": absent,
        "unknown_result_count": unknown,
        "target": present,
        "target_kind": "verified_presence_count",
        "stress_test_only": scenario == "oversubscribed_stress_test_only",
        "origin": "synthetic",
    }


def _generate_qr(seed, groups, events, attendance_by_event, rng):
    actor_total = max(15, math.ceil(groups / 20))
    actor_counts = _allocate(actor_total)
    actor_pools = {}
    cursor = 0
    for part in ("train", "validation", "test"):
        actor_pools[part] = [f"syn-{seed}-scanner-{cursor + index:05d}" for index in range(actor_counts[part])]
        cursor += actor_counts[part]
    counts = _allocate(groups)
    rows, event_groups_by_partition = [], {part: [] for part in counts}
    for part in ("train", "validation", "test"):
        start, end = _partition_ranges(len(events))[part]
        event_pool = events[start:end]
        part_events = [event for event in event_pool if event["partition"] == part]
        selected_attendance = [event for event in part_events if event["event_id"] in attendance_by_event]
        for event in selected_attendance:
            if len(event_groups_by_partition[part]) >= counts[part]:
                break
            linked = [row for row in attendance_by_event[event["event_id"]] if row["label"] == 1]
            actor = actor_pools[part][len(event_groups_by_partition[part]) % len(actor_pools[part])]
            rows.append(_qr_row(seed, len(rows), part, event, actor, "attendance_linked_successes", linked, rng))
            event_groups_by_partition[part].append(rows[-1])
        while len(event_groups_by_partition[part]) < counts[part]:
            group_index = len(rows)
            event = event_pool[(group_index * 17 + 11) % len(event_pool)]
            actor = actor_pools[part][(len(event_groups_by_partition[part]) * 13) % len(actor_pools[part])]
            scenario = rng.choices(
                ("normal", "technical_retry", "multiple_scans", "unusual_behavior", "ambiguous", "outside_window"),
                weights=(.57, .16, .11, .08, .05, .03), k=1)[0]
            rows.append(_qr_row(seed, group_index, part, event, actor, scenario, [], rng))
            event_groups_by_partition[part].append(rows[-1])
    return rows


def _qr_row(seed, index, partition, event, actor, scenario, linked, rng):
    if scenario == "attendance_linked_successes":
        successes = len(linked)
        attempts = successes + rng.randint(0, max(1, round(successes * .03)))
        failed = attempts - successes
        label, review = 0, "expected"
    elif scenario == "normal":
        attempts, failed, label, review = rng.randint(1, 5), rng.randint(0, 1), 0, "expected"
    elif scenario == "technical_retry":
        attempts, failed, label, review = rng.randint(4, 14), rng.randint(1, 5), 0, "expected"
    elif scenario == "multiple_scans":
        attempts, failed, label, review = rng.randint(6, 22), rng.randint(0, 5), 0, "expected"
    elif scenario == "unusual_behavior":
        attempts, failed, label, review = rng.randint(12, 45), rng.randint(5, 30), 1, "unusual"
    else:
        attempts, failed, label, review = rng.randint(1, 10), rng.randint(0, 5), None, "inconclusive"
    failed = min(failed, attempts)
    repeated = min(attempts, max(0, round(rng.gauss(failed * .7, 1.2))))
    outside = rng.randint(1, 8) if scenario == "outside_window" else (rng.randint(0, 3) if rng.random() < .08 else 0)
    in_window_attempts = 0 if scenario == "outside_window" else attempts
    # Scan counts outside [window_start, window_end] are stored only as excluded
    # audit metadata and never enter the model feature vector.
    event_at = event["event_at"]
    window_end = event_at + timedelta(minutes=30)
    window_start = window_end - timedelta(minutes=30)
    target = event["event_id"]
    return {
        "group_key": f"syn-{seed}-qr-group-{index:07d}",
        "sample_id": f"syn-{seed}-qr-sample-{index:07d}",
        "last_attempt_id": f"syn-{seed}-qr-attempt-{index:07d}",
        "synthetic_actor_group": actor,
        "target_type": "event",
        "target_id": target,
        "event_group": target,
        "group_date": event_at.date().isoformat(),
        "window_start": _iso(window_start), "window_end": _iso(window_end),
        "snapshot_at": _iso(window_end), "as_of": _iso(window_end),
        "partition": partition,
        "scenario": scenario,
        "label": label,
        "human_review_label": review,
        "review_simulated": True,
        "linked_participation_ids": [row["participation_id"] for row in linked],
        "attempt_count_in_window": in_window_attempts,
        "excluded_out_of_window_attempts": outside,
        "features": {
            "attempts": in_window_attempts,
            "failed_attempts": min(failed, in_window_attempts),
            "successes": max(0, in_window_attempts - min(failed, in_window_attempts)),
            "distinct_qr_fingerprints": max(0, in_window_attempts - min(repeated, in_window_attempts)),
            "repeated_fingerprint_attempts": min(repeated, in_window_attempts),
            "distinct_targets": 1,
            "active_minutes": 0 if in_window_attempts <= 1 else rng.randint(1, 28),
            "has_event_target": 1,
        },
        "origin": "synthetic",
        "label_semantics": "reviewed expected/unusual behavior or inconclusive; not fraud truth",
    }


def generate_seed(seed, *, event_count=2000, attendance_event_count=250,
                  participants_per_event=100, qr_group_count=10000,
                  organizer_count=500, unknown_rate=.08, missing_history_rate=.10):
    """Generate one linked, partition-safe seed as five independent JSONL schemas."""
    if event_count < 20 or attendance_event_count < 12 or attendance_event_count >= event_count:
        raise ValueError("Event volumes are too small or attendance events exceed the shared event catalog.")
    if participants_per_event < 2 or qr_group_count < 30 or organizer_count < 6:
        raise ValueError("Participant, QR and organizer counts must support three non-empty partitions.")
    if not 0 <= unknown_rate < .5 or not 0 <= missing_history_rate < .5:
        raise ValueError("Missingness rates must be in [0, 0.5).")
    rng = random.Random(seed)
    ranges = _partition_ranges(event_count)
    attendance_counts = _allocate(attendance_event_count)
    organizer_counts = _allocate(organizer_count)
    organizer_pools = {}
    cursor = 0
    for part in ("train", "validation", "test"):
        organizer_pools[part] = [f"syn-{seed}-organizer-{cursor + index:05d}" for index in range(organizer_counts[part])]
        cursor += organizer_counts[part]
    events = []
    for part in ("train", "validation", "test"):
        start, end = ranges[part]
        event_indices = list(range(start, end))
        attended_indices = set(_evenly_select(event_indices, attendance_counts[part]))
        for index in event_indices:
            # Each organizer belongs to exactly one temporal partition.
            local_index = index - start
            organizer = organizer_pools[part][(local_index // 4) % len(organizer_pools[part])]
            events.append(_event_template(seed, index, part, organizer, rng,
                                          attended=index in attended_indices,
                                          attendees_per_event=participants_per_event))

    selected_events = {}
    for part in ("train", "validation", "test"):
        start, end = ranges[part]
        candidates = events[start:end]
        selected_events[part] = _evenly_select(candidates, attendance_counts[part])

    attendance_rows, attendance_by_event, citizen_pools = _generate_attendance(
        seed, events, selected_events, participants_per_event, rng,
        unknown_rate=unknown_rate, missing_history_rate=missing_history_rate)
    attendance_event_ids = set(attendance_by_event)

    capacity_rows = []
    for event in events:
        capacity_rows.append(_capacity_for_event(seed, event, attendance_by_event.get(event["event_id"], []), rng))

    qr_rows = _generate_qr(seed, qr_group_count, events, attendance_by_event, rng)

    organizer_pre, organizer_retro = [], []
    capacity_by_event = {row["event_group"]: row for row in capacity_rows}
    for event in events:
        cap = capacity_by_event[event["event_id"]]
        pre_features = _event_feature_row(event)
        pre_features.pop("category", None)
        organizer_pre.append({
            "event_id": event["event_id"], "event_group": event["event_id"],
            "organizer_id": event["organizer_id"], "event_order": event["event_order"],
            "partition": event["partition"], "event_at": _iso(event["event_at"]),
            "reference_at": _iso(event["registration_closed_at"] - timedelta(seconds=1)),
            "availability": "pre_event", "features": pre_features,
            "outcome_fields_present": False, "origin": "synthetic",
        })
        organizer_retro.append({
            "event_id": event["event_id"], "event_group": event["event_id"],
            "organizer_id": event["organizer_id"], "event_order": event["event_order"],
            "partition": event["partition"], "event_at": cap["event_at"],
            "registration_closed_at": cap["registration_closed_at"],
            "attendance_closed_at": cap["attendance_closed_at"],
            "availability": "retrospective_after_attendance_closure",
            "features": {
                "weekday": event["event_at"].weekday(), "month": event["event_at"].month,
                "hour": event["event_at"].hour, "capacity": event["capacity"],
                "accepted_at_close": cap["accepted_count_at_close"],
                "city": event["city"], "has_campaign": int(event["has_campaign"]),
            },
            "outcomes": {
                "accepted_count_at_close": cap["accepted_count_at_close"],
                "verified_presence_count": cap["verified_presence_count"],
                "explicit_absence_count": cap["explicit_absence_count"],
                "unknown_result_count": cap["unknown_result_count"],
            },
            "origin": "synthetic",
        })

    datasets = {
        "attendance": attendance_rows,
        "capacity": capacity_rows,
        "qr_security": qr_rows,
        "organizer_insights_pre_event": organizer_pre,
        "organizer_insights_retrospective": organizer_retro,
    }
    split_summary = _partition_summary(datasets, attendance_by_event, citizen_pools,
                                       organizer_pre, qr_rows)
    scenario_summary = {
        "attendance_regimes": dict(Counter(row["attendance_regime"] for row in attendance_rows)),
        "attendance_labels": dict(Counter(str(row["label"]) for row in attendance_rows)),
        "attendance_history_status": dict(Counter(row["history_status"] for row in attendance_rows)),
        "capacity_scenarios": dict(Counter(row["scenario"] for row in capacity_rows)),
        "qr_scenarios": dict(Counter(row["scenario"] for row in qr_rows)),
        "qr_review_labels": dict(Counter(str(row["label"]) for row in qr_rows)),
        "organizer_categories": dict(Counter(row["features"]["campaign_category"] for row in organizer_pre)),
        "organizer_capacity_bands": dict(Counter(
            "small" if row["features"]["capacity"] < 80 else
            "medium" if row["features"]["capacity"] < 250 else "large" for row in organizer_pre)),
    }
    return datasets, {
        "seed": seed,
        "volumes": {name: len(rows) for name, rows in datasets.items()},
        "partitions": split_summary,
        "scenarios": scenario_summary,
        "relationships": {
            "shared_event_catalog": event_count,
            "attendance_capacity_shared_events": len(attendance_event_ids),
            "attendance_qr_linked_presence_rows": sum(len(row["linked_participation_ids"]) for row in qr_rows),
            "organizer_tracks_share_event_ids_but_not_feature_schemas": len(organizer_pre),
            "personally_identifying_fields_generated": [],
        },
    }


def _partition_summary(datasets, attendance_by_event, citizen_pools, organizer_pre, qr_rows):
    output = {}
    for name, rows in datasets.items():
        summary = {}
        for part in ("train", "validation", "test"):
            part_rows = [row for row in rows if row["partition"] == part]
            group_key = "event_group" if name != "qr_security" else "group_key"
            summary[part] = {"rows": len(part_rows), "groups": len({row[group_key] for row in part_rows})}
            if name == "attendance":
                summary[part]["citizens"] = len({row["citizen_id"] for row in part_rows})
            if name == "qr_security":
                summary[part]["actors"] = len({row["synthetic_actor_group"] for row in part_rows})
            if name.startswith("organizer_insights"):
                summary[part]["organizers"] = len({row["organizer_id"] for row in part_rows})
        output[name] = summary
    for name in ("attendance", "capacity", "qr_security", "organizer_insights_pre_event", "organizer_insights_retrospective"):
        groups = [{row["event_group"] for row in datasets[name] if row["partition"] == part}
                  for part in ("train", "validation", "test")]
        output[name]["event_overlap"] = any(groups[i] & groups[j] for i in range(3) for j in range(i + 1, 3))
    citizens = [{row["citizen_id"] for row in datasets["attendance"] if row["partition"] == part}
                for part in ("train", "validation", "test")]
    actors = [{row["synthetic_actor_group"] for row in qr_rows if row["partition"] == part}
              for part in ("train", "validation", "test")]
    organizers = [{row["organizer_id"] for row in organizer_pre if row["partition"] == part}
                  for part in ("train", "validation", "test")]
    output["entity_disjointness"] = {
        "attendance_citizens_disjoint": not any(citizens[i] & citizens[j] for i in range(3) for j in range(i + 1, 3)),
        "qr_actors_disjoint": not any(actors[i] & actors[j] for i in range(3) for j in range(i + 1, 3)),
        "organizers_disjoint": not any(organizers[i] & organizers[j] for i in range(3) for j in range(i + 1, 3)),
        "event_groups_disjoint_within_each_dataset": all(not output[name]["event_overlap"] for name in (
            "attendance", "capacity", "qr_security", "organizer_insights_pre_event", "organizer_insights_retrospective")),
    }
    return output


def _rows_bytes(rows):
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                   for row in rows).encode("utf-8")


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_phase4_dataset(root, run_id, *, seeds=SEEDS, event_count=2000,
                       attendance_event_count=250, participants_per_event=100,
                       qr_group_count=10000, organizer_count=500,
                       unknown_rate=.08, missing_history_rate=.10, extra_sources=()):
    root = Path(root).resolve()
    if not run_id.startswith("run-") or Path(run_id).name != run_id:
        raise ValueError("run_id must be a simple run-* directory name.")
    if len(set(seeds)) != len(seeds) or not seeds:
        raise ValueError("Seeds must be non-empty and unique.")
    output = root / "experimental" / "synthetic" / "phase4_data" / run_id
    output.mkdir(parents=True, exist_ok=False)
    hashes, volumes, summaries = {}, {}, []
    params = {"event_count_per_seed": event_count, "attendance_event_count_per_seed": attendance_event_count,
              "participants_per_event": participants_per_event, "qr_group_count_per_seed": qr_group_count,
              "organizer_count_per_seed": organizer_count, "unknown_rate": unknown_rate,
              "missing_history_rate": missing_history_rate, "partition_fractions": {"train": .60, "validation": .20, "test": .20},
              "capacity_oversubscription_stress_rate_in_test_only": .02}
    try:
        for seed in seeds:
            datasets, summary = generate_seed(seed, event_count=event_count,
                attendance_event_count=attendance_event_count,
                participants_per_event=participants_per_event, qr_group_count=qr_group_count,
                organizer_count=organizer_count, unknown_rate=unknown_rate,
                missing_history_rate=missing_history_rate)
            summaries.append(summary)
            for name, rows in datasets.items():
                filename = f"{name}-seed-{seed}.jsonl"
                payload = _rows_bytes(rows)
                _atomic_write(output / filename, payload)
                hashes[filename] = {"sha256": hashlib.sha256(payload).hexdigest(),
                                    "bytes": len(payload), "records": len(rows)}
                volumes[filename] = len(rows)

        source_paths = [Path(__file__).resolve(), Path(__file__).with_name("storage.py").resolve(),
                        *[Path(source).resolve() for source in extra_sources]]
        backend_root = Path(__file__).resolve().parents[5]
        manifest = {
            "run_id": run_id, "origin": "synthetic", "generator_version": GENERATOR_VERSION,
            "synthetic_only": True, "sqlite_accessed": False, "training_performed": False,
            "application_activation_performed": False, "seeds": list(seeds),
            "parameters": params, "schema_contract": {
                "attendance": ["event_group", "citizen_id", "participation_id", "event_at", "label", "features"],
                "capacity": ["event_group", "registration_closed_at", "attendance_closed_at", "features", "target"],
                "qr_security": ["group_key", "synthetic_actor_group", "window_start", "window_end", "features", "label"],
                "organizer_pre_event": ["event_id", "event_at", "reference_at", "features"],
                "organizer_retrospective": ["event_id", "registration_closed_at", "attendance_closed_at", "features", "outcomes"],
            },
            "modules": summaries, "volumes": volumes, "file_sha256": hashes,
            "source_sha256": {path.relative_to(backend_root).as_posix(): _sha(path)
                              for path in source_paths if path.is_file() and path.is_relative_to(backend_root)},
            "runtime": {"python": platform.python_version(), "numpy": np.__version__, "scikit_learn": sklearn.__version__},
            "privacy": {"personal_identifiers": False, "synthetic_ids_only": True,
                        "raw_qr_codes_or_fingerprints": False, "sensitive_fields": False},
            "label_semantics": {
                "attendance": "1 verified synthetic presence; 0 explicitly simulated absence; null unknown, never recoded",
                "capacity": "count of simulated QR-verified presences, not physical attendance",
                "qr_security": "simulated human review of expected/unusual behavior or inconclusive; never fraud truth",
                "organizer": "pre-event features and retrospective outcomes are stored in separate files",
            },
            "limitations": [
                "All IDs, events, participation outcomes and QR reviews are synthetic.",
                "Over-capacity scenarios are explicitly marked stress_test_only and placed in test partitions.",
                "No synthetic experiment result may be presented as real-world model validation.",
                "Organizer pre-event and retrospective files share event IDs by design but have distinct schemas and availability times.",
            ],
        }
        report_path = output / "aggregate_report.json"
        _atomic_write(report_path, (json.dumps({"run_id": run_id, "origin": "synthetic", "seeds": list(seeds),
            "parameters": params, "modules": summaries, "volumes": volumes,
            "training_performed": False, "application_activation_performed": False},
            ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        hashes[report_path.name] = {"sha256": _sha(report_path), "bytes": report_path.stat().st_size, "records": 1}
        manifest["file_sha256"] = hashes
        manifest_path = output / "manifest.json"
        _atomic_write(manifest_path, (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        _atomic_write(output / "manifest.sha256", (_sha(manifest_path) + "  manifest.json\n").encode("ascii"))
        return output, manifest
    except Exception:
        # Preserve this new partial run for diagnosis. No prior run is touched.
        raise

