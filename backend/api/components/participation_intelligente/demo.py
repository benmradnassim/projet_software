"""Import and read-only dashboard helpers for the isolated synthetic demo.

This module writes only records in the demo namespace. It does not call the
real-data extractors and does not import production model artifacts.
"""

from collections import Counter, defaultdict
from datetime import timedelta
import hashlib
import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from api.components.campagne.models import Campagne
from api.components.evenement.models import Evenement
from api.components.participation_campagne.models import DemandeParticipationCampagne
from api.components.participation_evenement.models import DemandeParticipationEvenement
from api.components.provenance import DataProvenance
from .models import (
    AttendanceDecision,
    AttendanceFeatureSnapshot,
    EventAttendanceClosure,
    EventRegistrationClosure,
    QRObservationGroup,
    QRObservationGroupReview,
    QRValidationAttempt,
)

DEMO_MARKER = "[AI SMART DEMO]"
DEMO_EMAIL_PREFIX = "phase4.smart.demo."
DEMO_PASSWORD = "AI-Smart-Demo-2026!"
PRIMARY_ORGANIZER_EMAIL = f"{DEMO_EMAIL_PREFIX}organizer@example.test"
PRIMARY_CITIZEN_EMAIL = f"{DEMO_EMAIL_PREFIX}citizen@example.test"
ORGANIZER_EMAILS = (
    PRIMARY_ORGANIZER_EMAIL,
    *(f"{DEMO_EMAIL_PREFIX}organizer-{index:02d}@example.test" for index in range(2, 6)),
)
SYNTHETIC_FIRST_NAMES = (
    "Amel", "Anis", "Aymen", "Basma", "Dorra", "Fares", "Hatem", "Inès", "Lina", "Maha",
    "Marwen", "Meriem", "Nader", "Nour", "Rania", "Rim", "Sami", "Salma", "Yassine", "Yasmine",
)
SYNTHETIC_LAST_NAMES = (
    "Abid", "Ayari", "Ben Amor", "Ben Salem", "Bouzid", "Chaabane", "Cherif", "Gharbi", "Haddad",
    "Hamdi", "Jlassi", "Kammoun", "Kefi", "Khalfallah", "Mansouri", "Mejri", "Saidi", "Trabelsi",
    "Zouari", "Baccouche",
)
EVENT_THEMES = {
    "education": {
        "campaign": "Éducation et réussite pour tous",
        "event": "Un cartable pour chaque rêve",
        "campaign_description": "Collecte de fournitures et actions d’accompagnement scolaire pour les enfants et leurs familles.",
        "event_description": "Préparation et distribution de kits scolaires, avec un atelier d’accompagnement destiné aux enfants du quartier.",
        "venue": "École partenaire",
    },
    "environment": {
        "campaign": "Quartiers plus verts et plus propres",
        "event": "Journée de jardinage partagé",
        "campaign_description": "Mobilisation des habitants autour de la propreté des espaces communs et du développement de jardins partagés.",
        "event_description": "Plantation, entretien d’un jardin partagé et nettoyage d’un espace public avec les habitants. Le matériel est fourni sur place.",
        "venue": "Jardin municipal",
    },
    "solidarity": {
        "campaign": "Paniers solidaires pour les familles",
        "event": "Collecte et distribution solidaire",
        "campaign_description": "Collecte de produits essentiels et préparation de paniers destinés aux familles de la région.",
        "event_description": "Tri des dons, préparation des paniers et accueil des bénéficiaires par l’équipe de bénévoles.",
        "venue": "Maison des associations",
    },
    "health": {
        "campaign": "Prévention santé au cœur des quartiers",
        "event": "Journée de prévention et de dépistage",
        "campaign_description": "Actions de sensibilisation et d’information en santé menées avec des partenaires locaux.",
        "event_description": "Rencontre d’information et ateliers de prévention animés avec des partenaires de santé locaux.",
        "venue": "Centre de santé communautaire",
    },
    "accessibility": {
        "campaign": "Une ville accessible à toutes et tous",
        "event": "Parcours citoyen pour l’accessibilité",
        "campaign_description": "Échanges et actions locales pour rendre les lieux et services de proximité plus accessibles.",
        "event_description": "Parcours d’observation dans le quartier, suivi d’un échange citoyen sur l’accessibilité des espaces publics.",
        "venue": "Centre communautaire",
    },
    "culture": {
        "campaign": "Culture et patrimoine de proximité",
        "event": "Atelier culture et patrimoine local",
        "campaign_description": "Rencontres et activités ouvertes aux habitants autour de la culture et du patrimoine local.",
        "event_description": "Atelier ouvert aux familles avec découverte du patrimoine local, échanges et activités culturelles.",
        "venue": "Maison de la culture",
    },
}
UNCATEGORIZED_THEMES = (
    ("Rencontre citoyenne de quartier", "Échange ouvert entre habitants autour des besoins du quartier et des initiatives locales.", "Salle polyvalente"),
    ("Atelier de bénévolat local", "Présentation des actions associatives locales et préparation d’activités bénévoles accessibles à tous.", "Maison des associations"),
    ("Journée de solidarité entre voisins", "Temps de rencontre et d’entraide entre habitants, avec des activités adaptées aux familles.", "Centre communautaire"),
    ("Forum des initiatives locales", "Découverte des projets portés par les associations du territoire et échanges avec leurs équipes.", "Espace associatif"),
)
FRENCH_MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def _read_jsonl(path):
    with Path(path).open("r", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def validate_synthetic_run(run_dir):
    """Validate source provenance and all declared file hashes before import."""
    run_dir = Path(run_dir).resolve()
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("origin") != "synthetic" or manifest.get("synthetic_only") is not True:
        raise ValueError("Le run source n'est pas explicitement synthétique.")
    if manifest.get("application_activation_performed") is not False:
        raise ValueError("Le manifeste source ne confirme pas l'absence d'activation.")
    for filename, details in manifest.get("file_sha256", {}).items():
        path = (run_dir / filename).resolve()
        if not path.is_relative_to(run_dir) or not path.is_file():
            raise ValueError(f"Fichier du manifeste absent ou hors du run : {filename}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != details.get("sha256"):
            raise ValueError(f"Empreinte incorrecte pour {filename}.")
    declared = {
        f"{name}-seed-{seed}.jsonl"
        for name in ("attendance", "capacity", "qr_security",
                     "organizer_insights_pre_event", "organizer_insights_retrospective")
        for seed in manifest.get("seeds", [])
    }
    if not declared.issubset(manifest.get("file_sha256", {})):
        raise ValueError("Le run n'a pas les cinq schémas attendus pour toutes les graines.")
    return manifest


def _synthetic_display_name(seed):
    digest = hashlib.sha256(str(seed).encode("utf-8")).digest()
    return SYNTHETIC_FIRST_NAMES[digest[0] % len(SYNTHETIC_FIRST_NAMES)], SYNTHETIC_LAST_NAMES[digest[1] % len(SYNTHETIC_LAST_NAMES)]


def _event_copy(category, local_index):
    if category in EVENT_THEMES:
        return EVENT_THEMES[category]
    title, description, venue = UNCATEGORIZED_THEMES[local_index % len(UNCATEGORIZED_THEMES)]
    return {
        "campaign": "Initiatives citoyennes de proximité",
        "event": title,
        "campaign_description": "Actions concrètes conçues avec les habitants et les associations locales.",
        "event_description": description,
        "venue": venue,
    }


def _french_date(value):
    return f"{value.day} {FRENCH_MONTHS[value.month - 1]} {value.year}"


def _apply_synthetic_display_name(user):
    """Replace importer-generated ordinal labels on owned demo accounts only."""
    if user.first_name not in {"Citoyen", "Organisateur"} and not (user.last_name or "").startswith("Démo "):
        return False
    first_name, last_name = _synthetic_display_name(user.email)
    user.first_name = first_name
    user.last_name = last_name
    user.prenom = first_name
    user.save(update_fields=["first_name", "last_name", "prenom"])
    return True


def _demo_user(email, *, role, first_name, last_name, city="Tunis"):
    User = get_user_model()
    current = User.objects.filter(email=email).first()
    if current is not None:
        if not current.is_demo or current.data_provenance != DataProvenance.DEMO:
            raise ValueError(f"L'adresse réservée {email} existe sans provenance démo; aucun changement n'a été fait.")
        return current, False
    display_first, display_last = _synthetic_display_name(email)
    user = User.objects.create_demo_user(
        email=email,
        password=DEMO_PASSWORD,
        first_name=display_first,
        last_name=display_last,
        prenom=display_first,
        role=role,
        ville=city,
        statut=User.Statut.ACTIF,
    )
    if user.data_provenance != DataProvenance.DEMO:
        raise ValueError("Le chemin de création n'a pas marqué le compte comme démo.")
    return user, True


def _email_for_citizen(source_id):
    if source_id == getattr(_email_for_citizen, "primary_source_id", None):
        return PRIMARY_CITIZEN_EMAIL
    digest = hashlib.sha256(source_id.encode("utf-8")).hexdigest()[:20]
    return f"{DEMO_EMAIL_PREFIX}citizen-{digest}@example.test"


def _evenly_sample(rows, count):
    if len(rows) <= count:
        return list(rows)
    return [rows[round(index * (len(rows) - 1) / (count - 1))] for index in range(count)]


def _sample_attendance_rows(rows, count=20):
    """Prefer examples of presence, explicit absence and unknown outcomes."""
    selected = []
    for label in (1, 0, None):
        match = next((row for row in rows if row.get("label") == label), None)
        if match is not None and match not in selected:
            selected.append(match)
    selected.extend(row for row in rows if row not in selected)
    return selected[:count]


def _clean_owned_demo_data():
    """Delete only this importer's namespaced demo objects; retain demo users."""
    event_ids = list(Evenement.objects.filter(
        (Q(titre__startswith=DEMO_MARKER) | Q(description__contains=DEMO_MARKER)),
        data_provenance=DataProvenance.DEMO,
    ).values_list("pk", flat=True))
    campaign_ids = list(Campagne.objects.filter(
        (Q(titre__startswith=DEMO_MARKER) | Q(description__contains=DEMO_MARKER)),
        data_provenance=DataProvenance.DEMO,
    ).values_list("pk", flat=True))
    if not event_ids and not campaign_ids:
        return {"events": 0, "campaigns": 0}

    event_participation_ids = list(DemandeParticipationEvenement.objects.filter(
        evenement_id__in=event_ids, data_provenance=DataProvenance.DEMO,
    ).values_list("pk", flat=True))
    if event_ids:
        # The demo command's explicit --clean is the sole supported maintenance
        # path allowed to clear its own immutable demo snapshots and review log.
        QRObservationGroupReview._base_manager.filter(
            group__evenement_id__in=event_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        QRObservationGroup._base_manager.filter(
            evenement_id__in=event_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        QRValidationAttempt.objects.filter(
            evenement_id__in=event_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        AttendanceDecision._base_manager.filter(
            participation_id__in=event_participation_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        AttendanceFeatureSnapshot._base_manager.filter(
            participation_id__in=event_participation_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        EventRegistrationClosure._base_manager.filter(
            event_id__in=event_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        EventAttendanceClosure._base_manager.filter(
            event_id__in=event_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        DemandeParticipationEvenement.objects.filter(
            evenement_id__in=event_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        Evenement.objects.filter(pk__in=event_ids, data_provenance=DataProvenance.DEMO).delete()
    if campaign_ids:
        DemandeParticipationCampagne.objects.filter(
            campagne_id__in=campaign_ids, data_provenance=DataProvenance.DEMO,
        ).delete()
        Campagne.objects.filter(pk__in=campaign_ids, data_provenance=DataProvenance.DEMO).delete()
    return {"events": len(event_ids), "campaigns": len(campaign_ids)}


@transaction.atomic
def import_synthetic_demo_run(run_dir, *, events_per_seed=20, clean=False):
    """Import a bounded, linked sample from a verified Phase 4 synthetic run."""
    run_dir = Path(run_dir).resolve()
    manifest = validate_synthetic_run(run_dir)
    if events_per_seed < 3:
        raise ValueError("Utilisez au moins trois événements par graine.")
    removed = _clean_owned_demo_data() if clean else {"events": 0, "campaigns": 0}

    organizer_map = {}
    created_users = 0
    for index, email in enumerate(ORGANIZER_EMAILS, start=1):
        user, created = _demo_user(
            email, role="organisateur", first_name="Organisateur",
            last_name=f"Démo {index:02d}", city=("Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul")[index - 1],
        )
        created_users += int(created)
        organizer_map[email] = user
    primary_organizer = organizer_map[PRIMARY_ORGANIZER_EMAIL]
    renamed_demo_users = sum(
        int(_apply_synthetic_display_name(user))
        for user in get_user_model().objects.filter(
            email__startswith=DEMO_EMAIL_PREFIX,
            is_demo=True,
            data_provenance=DataProvenance.DEMO,
        ).iterator()
    )

    totals = Counter()
    reference_time = timezone.now()
    for seed_index, seed in enumerate(manifest["seeds"]):
        suffix = f"seed-{seed}.jsonl"
        attendance = _read_jsonl(run_dir / f"attendance-{suffix}")
        capacity = _read_jsonl(run_dir / f"capacity-{suffix}")
        qr_rows = _read_jsonl(run_dir / f"qr_security-{suffix}")
        pre_rows = _read_jsonl(run_dir / f"organizer_insights_pre_event-{suffix}")
        retro_rows = _read_jsonl(run_dir / f"organizer_insights_retrospective-{suffix}")
        capacity_by_event = {row["event_group"]: row for row in capacity}
        pre_by_event = {row["event_id"]: row for row in pre_rows}
        retro_by_event = {row["event_id"]: row for row in retro_rows}
        attendance_by_event = defaultdict(list)
        for row in attendance:
            attendance_by_event[row["event_group"]].append(row)

        candidate_events = [row for row in capacity if row["event_group"] in attendance_by_event]
        selected = _evenly_sample(candidate_events, min(events_per_seed, len(candidate_events)))
        _email_for_citizen.primary_source_id = attendance_by_event[selected[0]["event_group"]][0]["citizen_id"]

        campaign_map = {}
        for local_index, source_event in enumerate(selected):
            source_id = source_event["event_group"]
            source_attendance = _sample_attendance_rows(attendance_by_event[source_id])
            pre = pre_by_event[source_id]
            retro = retro_by_event[source_id]
            features = pre["features"]
            source_event_at = timezone.datetime.fromisoformat(source_event["event_at"].replace("Z", "+00:00"))
            # The lab source spans several historical years. Rebase each
            # selected, completed demo event into the previous 2–12 months and
            # shift every related timestamp by the same delta.
            days_ago = max(60, 345 - local_index * 14 + seed_index * 3)
            event_at = (reference_time - timedelta(days=days_ago)).replace(
                hour=8 + ((local_index + seed_index * 2) % 10),
                minute=(seed_index * 9 + local_index * 7) % 60,
                second=0,
                microsecond=0,
            )
            time_shift = event_at - source_event_at
            registration_at = timezone.datetime.fromisoformat(
                source_event["registration_closed_at"].replace("Z", "+00:00")
            ) + time_shift
            city = features.get("city") or "Tunis"
            organizer = organizer_map[ORGANIZER_EMAILS[local_index % len(ORGANIZER_EMAILS)]]
            category_key = features.get("campaign_category") or ""
            theme = _event_copy(category_key, local_index)
            date_label = _french_date(event_at)

            # Campaign links follow the Phase 4 pre-event campaign feature; one
            # deterministic campaign is shared by each three-event source block.
            has_campaign = bool(features.get("has_campaign"))
            campaign = None
            if has_campaign:
                campaign_key = f"{seed}:{source_id.rsplit('-', 1)[0]}:{local_index // 3}"
                if campaign_key not in campaign_map:
                    category = category_key or "solidarity"
                    campaign, _ = Campagne.objects.get_or_create(
                        titre=f"{theme['campaign']} · {city} · {_french_date(event_at)}",
                        defaults={
                            "organisateur": organizer,
                            "description": f"{theme['campaign_description']}\n\n{DEMO_MARKER} Contenu fictif de démonstration.",
                            "categorie": category,
                            "date_debut": (event_at - timedelta(days=30)).date(),
                            "date_fin": (event_at + timedelta(days=30)).date(),
                            "objectif_montant": "5000.000",
                            "montant_collecte": "0.000",
                            "statut": Campagne.Statut.CLOTUREE,
                            "ville": city,
                            "date_publication": event_at - timedelta(days=35),
                        },
                    )
                    if campaign.data_provenance != DataProvenance.DEMO:
                        raise ValueError("Une campagne synthétique n'a pas reçu la provenance demo.")
                    campaign_map[campaign_key] = campaign
                campaign = campaign_map[campaign_key]

            event_status = (Evenement.Statut.ANNULE if local_index % 17 == 16
                            else Evenement.Statut.TERMINE)
            event_title = f"{theme['event']} à {city} · {date_label}"
            event, event_created = Evenement.objects.get_or_create(
                titre=event_title,
                defaults={
                    "organisateur": organizer,
                    "campagne": campaign,
                    "description": f"{theme['event_description']}\n\n{DEMO_MARKER} Participants et résultats fictifs de démonstration.",
                    "date_evenement": event_at,
                    "lieu": f"{theme['venue']}, {city}",
                    "ville": city,
                    "capacite": int(features["capacity"]),
                    "statut": event_status,
                    "date_publication": timezone.now() - timedelta(days=1),
                },
            )
            if event.data_provenance != DataProvenance.DEMO:
                raise ValueError("Un événement synthétique n'a pas reçu la provenance demo.")
            totals["events"] += int(event_created)
            if not event_created:
                # An idempotent run never changes an existing event or its data.
                continue
            totals["events_created"] += 1

            source_to_participation = {}
            if event_status != Evenement.Statut.ANNULE:
                for row_index, source_participation in enumerate(source_attendance[:20]):
                    if row_index < 14:
                        state = DemandeParticipationEvenement.Statut.ACCEPTEE
                    elif row_index < 17:
                        state = DemandeParticipationEvenement.Statut.EN_ATTENTE
                    else:
                        state = DemandeParticipationEvenement.Statut.REFUSEE
                    source_user_id = source_participation["citizen_id"]
                    email = _email_for_citizen(source_user_id)
                    User = get_user_model()
                    user = User.objects.filter(email=email).first()
                    if user is None:
                        ordinal = int(hashlib.sha256(source_user_id.encode()).hexdigest()[:8], 16) % 9999 + 1
                        user, created = _demo_user(
                            email, role="citoyen", first_name="Citoyen", last_name=f"Démo {ordinal:04d}", city=city,
                        )
                        created_users += int(created)
                        if email == PRIMARY_CITIZEN_EMAIL:
                            totals["primary_citizen_created"] += int(created)
                    if not user.is_demo or user.data_provenance != DataProvenance.DEMO:
                        raise ValueError("Une participation source n'est pas reliée à un compte de démonstration.")

                    request_at = timezone.datetime.fromisoformat(
                        source_participation["request_at"].replace("Z", "+00:00")
                    ) + time_shift
                    accepted_at = timezone.datetime.fromisoformat(
                        source_participation["accepted_at"].replace("Z", "+00:00")
                    ) + time_shift
                    participation, created = DemandeParticipationEvenement.objects.get_or_create(
                        utilisateur=user, evenement=event,
                        defaults={
                            "type": "benevole", "motif": "Participation fictive pour la démonstration.",
                            "statut": state, "date_demande": request_at,
                            "date_traitement": accepted_at if state != DemandeParticipationEvenement.Statut.EN_ATTENTE else None,
                            "date_arrivee": event_at + timedelta(minutes=8 + row_index) if state == DemandeParticipationEvenement.Statut.ACCEPTEE and source_participation["label"] == 1 else None,
                        },
                    )
                    if created:
                        # auto_now_add otherwise replaces the source-relative
                        # request time with the import time.
                        DemandeParticipationEvenement.objects.filter(pk=participation.pk).update(
                            date_demande=request_at,
                        )
                    if participation.data_provenance != DataProvenance.DEMO:
                        raise ValueError("Une participation synthétique n'a pas reçu la provenance demo.")
                    if not created:
                        continue
                    totals[f"participations_{state}"] += 1
                    source_to_participation[source_participation["participation_id"]] = participation

                    if state != DemandeParticipationEvenement.Statut.ACCEPTEE:
                        continue
                    if source_participation["features"].get("prior_verified_attendances") is not None:
                        AttendanceFeatureSnapshot.objects.get_or_create(
                            participation=participation,
                            defaults={
                                "captured_at": accepted_at,
                                "event_date_at_acceptance": event_at,
                                "event_weekday": event_at.weekday(),
                                "event_month": event_at.month,
                                "event_hour": event_at.hour,
                                "event_capacity": int(source_participation["features"]["event_capacity"]),
                                "event_city": source_participation["features"]["event_city"] or "",
                                "campaign_category": source_participation["features"]["campaign_category"] or "",
                                "has_campaign": bool(source_participation["features"]["has_campaign"]),
                                "days_from_request_to_event": source_participation["features"]["days_from_request_to_event"],
                                "prior_verified_attendances": int(source_participation["features"]["prior_verified_attendances"]),
                            },
                        )
                        totals["attendance_snapshots"] += 1
                    label = source_participation["label"]
                    if label == 1:
                        totals["verified_presences"] += 1
                    elif label is None:
                        totals["unknown_attendance_results"] += 1
                    else:
                        totals["explicit_simulated_absences"] += 1

                registration_close = EventRegistrationClosure.objects.get_or_create(
                    event=event,
                    defaults={
                        "closed_at": registration_at,
                        "closed_by": organizer,
                        "event_date_at_close": event_at,
                        "capacity_at_close": int(features["capacity"]),
                        "city_at_close": city,
                        "campaign_category_at_close": features.get("campaign_category") or "",
                        "has_campaign_at_close": bool(features.get("has_campaign")),
                        "accepted_count_at_close": 14,
                        "accepted_real_count_at_close": 0,
                        "accepted_demo_count_at_close": 14,
                        "accepted_unknown_count_at_close": 0,
                    },
                )
                attendance_close_at = event_at + timedelta(hours=2)
                closure, closure_created = EventAttendanceClosure.objects.get_or_create(
                    event=event,
                    defaults={"closed_at": attendance_close_at, "closed_by": organizer,
                              "event_date_at_close": event_at},
                )
                totals["registration_closures"] += int(registration_close[1])
                totals["attendance_closures"] += int(closure_created)

                accepted_rows = list(DemandeParticipationEvenement.objects.filter(
                    evenement=event, statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
                    data_provenance=DataProvenance.DEMO,
                ).order_by("pk"))
                for row_index, participation in enumerate(accepted_rows):
                    source_label = source_attendance[row_index]["label"] if row_index < len(source_attendance) else None
                    if source_label == 0 and participation.date_arrivee is None:
                        decision, created = AttendanceDecision.objects.get_or_create(
                            participation=participation,
                            action=AttendanceDecision.Action.ABSENCE_CONFIRMED,
                            defaults={
                                "reason": AttendanceDecision.Reason.ORGANIZER_CONFIRMATION,
                                "decided_at": attendance_close_at + timedelta(minutes=5 + row_index),
                                "decided_by": organizer,
                            },
                        )
                        totals["explicit_absence_decisions"] += int(created)

                groups_for_event = [row for row in qr_rows if row["event_group"] == source_id]
                scenario_priority = (
                    ("normal", "technical_retry", "multiple_scans"),
                    ("unusual_behavior",),
                    ("ambiguous", "normal", "technical_retry"),
                )[local_index % 3]
                group_row = next((row for scenario in scenario_priority for row in groups_for_event
                                  if row.get("scenario") == scenario and row["features"]["attempts"] > 0), None)
                if group_row is None:
                    group_key = hashlib.sha256(f"phase4-demo-presence|{source_id}".encode()).hexdigest()
                    group_start = event_at
                    group_end = event_at + timedelta(minutes=30)
                    snapshot_at = group_end
                    source_features = {"attempts": 0, "successes": 0, "failed_attempts": 0,
                                       "distinct_qr_fingerprints": 0, "repeated_fingerprint_attempts": 0,
                                       "active_minutes": 0}
                    decision = "expected"
                    scenario = "attendance_presence"
                else:
                    group_key = group_row["group_key"]
                    group_start = timezone.datetime.fromisoformat(group_row["window_start"].replace("Z", "+00:00")) + time_shift
                    group_end = timezone.datetime.fromisoformat(group_row["window_end"].replace("Z", "+00:00")) + time_shift
                    snapshot_at = timezone.datetime.fromisoformat(group_row["snapshot_at"].replace("Z", "+00:00")) + time_shift
                    source_features = group_row["features"]
                    decision = group_row["human_review_label"]
                    scenario = group_row["scenario"]

                presence_participations = [row for row in accepted_rows if row.date_arrivee is not None]
                attempt_ids = []
                for participation in presence_participations:
                    fingerprint = hashlib.sha256(
                        f"phase4-demo-presence|{source_id}|{participation.pk}".encode()
                    ).hexdigest()
                    attempt = QRValidationAttempt.objects.create(
                        attempted_at=participation.date_arrivee,
                        scanner=organizer, scanner_is_demo=True, participant_is_demo=True,
                        target_type=QRValidationAttempt.TargetType.EVENEMENT,
                        evenement=event, participation_evenement=participation,
                        qr_fingerprint=fingerprint, succeeded=True,
                        reason=QRValidationAttempt.Reason.SUCCESS,
                        explanation="Validation QR synthétique de démonstration; aucune conclusion de fraude.",
                    )
                    attempt_ids.append(attempt.pk)
                    totals["qr_attempts"] += 1
                    totals["qr_presence_success_attempts"] += 1

                source_attempts = int(source_features["attempts"])
                source_failures = min(source_attempts, int(source_features["failed_attempts"]))
                source_successes = min(source_attempts - source_failures, int(source_features["successes"]))
                if source_attempts and not presence_participations:
                    source_failures = source_attempts
                    source_successes = 0
                repeated = min(source_failures, int(source_features["repeated_fingerprint_attempts"]))
                linked = presence_participations[0] if presence_participations else None
                for attempt_index in range(source_attempts):
                    succeeded = attempt_index < source_successes
                    fingerprint_source = f"{group_key}|{'repeat' if attempt_index < repeated else attempt_index}"
                    fingerprint = hashlib.sha256(fingerprint_source.encode()).hexdigest()
                    attempt = QRValidationAttempt.objects.create(
                        attempted_at=group_start + timedelta(minutes=min(attempt_index, 28)),
                        scanner=organizer, scanner_is_demo=True, participant_is_demo=True,
                        target_type=QRValidationAttempt.TargetType.EVENEMENT,
                        evenement=event, participation_evenement=linked if succeeded else None,
                        qr_fingerprint=fingerprint, succeeded=succeeded,
                        reason=QRValidationAttempt.Reason.SUCCESS if succeeded else QRValidationAttempt.Reason.ALREADY_USED if attempt_index < repeated else QRValidationAttempt.Reason.UNKNOWN,
                        classification=(QRValidationAttempt.Classification.UNUSUAL if scenario == "unusual_behavior"
                                        else QRValidationAttempt.Classification.TECHNICAL if scenario == "technical_retry"
                                        else QRValidationAttempt.Classification.NONE),
                        anomaly_category=scenario if scenario == "unusual_behavior" else "",
                        severity=QRValidationAttempt.Severity.MEDIUM if scenario == "unusual_behavior" else QRValidationAttempt.Severity.INFO,
                        explanation="Comportement synthétique de démonstration; aucune conclusion de fraude.",
                    )
                    attempt_ids.append(attempt.pk)
                    totals["qr_attempts"] += 1

                if attempt_ids:
                    combined_attempts = len(attempt_ids)
                    combined_successes = len(presence_participations) + source_successes
                    combined_failures = source_attempts - source_successes
                    distinct_count = len(presence_participations) + int(source_features["distinct_qr_fingerprints"])
                    group, group_created = QRObservationGroup.objects.get_or_create(
                        group_key=group_key,
                        defaults={
                            "target_type": QRValidationAttempt.TargetType.EVENEMENT,
                            "evenement": event,
                            "window_start": group_start,
                            "window_end": group_end,
                            "snapshot_at": snapshot_at,
                            "last_attempt_id": max(attempt_ids),
                            "attempt_count": combined_attempts,
                            "successful_attempts": combined_successes,
                            "failed_attempts": combined_failures,
                            "distinct_qr_fingerprints": max(1, distinct_count),
                            "repeated_fingerprint_attempts": repeated,
                            "active_minutes": min(30, max(int(source_features["active_minutes"]), len(presence_participations) - 1)),
                        },
                    )
                    if group.data_provenance != DataProvenance.DEMO:
                        raise ValueError("Un groupe QR synthétique n'a pas reçu la provenance demo.")
                    if group_created:
                        reason = (QRObservationGroupReview.Reason.NORMAL_ACTIVITY if decision == "expected" else
                                  QRObservationGroupReview.Reason.REPEATED_VALIDATION if decision == "unusual" else
                                  QRObservationGroupReview.Reason.INSUFFICIENT_CONTEXT)
                        QRObservationGroupReview.objects.create(
                            group=group, decision=decision, reason=reason,
                            reviewed_by=organizer, reviewed_at=group_end + timedelta(hours=1),
                        )
                        totals["qr_groups"] += 1
                        totals["qr_demo_reviews"] += 1

    # A limited campaign-participation sample ensures the standard campaign
    # participation page also contains demo data, without attaching personal data.
    for campaign in Campagne.objects.filter(
        (Q(titre__startswith=DEMO_MARKER) | Q(description__contains=DEMO_MARKER)),
        data_provenance=DataProvenance.DEMO,
    ):
        accepted_users = list(DemandeParticipationEvenement.objects.filter(
            evenement__campagne=campaign, statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            data_provenance=DataProvenance.DEMO,
        ).values_list("utilisateur_id", flat=True).distinct()[:6])
        for index, user_id in enumerate(accepted_users):
            state = (DemandeParticipationCampagne.Statut.ACCEPTEE if index < 3 else
                     DemandeParticipationCampagne.Statut.EN_ATTENTE if index == 3 else
                     DemandeParticipationCampagne.Statut.REFUSEE)
            _, created = DemandeParticipationCampagne.objects.get_or_create(
                utilisateur_id=user_id, campagne=campaign,
                defaults={"statut": state, "type": "benevole",
                          "motif": "Participation de campagne synthétique de démonstration."},
            )
            totals["campaign_participations"] += int(created)

    # A current, browsable path lets the citizen demo account reach ordinary
    # event and campaign pages. It deliberately has no attendance outcome.
    User = get_user_model()
    demo_citizen, citizen_created = _demo_user(
        PRIMARY_CITIZEN_EMAIL, role="citoyen", first_name="Citoyen",
        last_name="Démo principal", city="Tunis",
    )
    created_users += int(citizen_created)
    now = timezone.now()
    active_campaign, campaign_created = Campagne.objects.get_or_create(
        titre="Jardins partagés pour tous · Tunis",
        defaults={
            "organisateur": primary_organizer,
            "description": "Aménagement d’un espace de jardinage partagé et ateliers ouverts aux habitants.\n\n[AI SMART DEMO] Contenu fictif de démonstration.",
            "categorie": "environment",
            "date_debut": now.date(),
            "date_fin": (now + timedelta(days=30)).date(),
            "objectif_montant": "5000.000",
            "montant_collecte": "0.000",
            "statut": Campagne.Statut.EN_COURS,
            "ville": "Tunis",
            "date_publication": now,
        },
    )
    if active_campaign.data_provenance != DataProvenance.DEMO:
        raise ValueError("La campagne à venir n'a pas reçu la provenance demo.")
    totals["browsable_campaigns_created"] += int(campaign_created)
    upcoming_at = now + timedelta(days=14)
    upcoming_event, upcoming_created = Evenement.objects.get_or_create(
        titre="Atelier de jardinage participatif · Tunis",
        defaults={
            "organisateur": primary_organizer,
            "campagne": active_campaign,
            "description": "Préparation des bacs, découverte des plantations et organisation des créneaux bénévoles. Aucun résultat de présence n’est simulé pour cet événement à venir.\n\n[AI SMART DEMO] Contenu fictif de démonstration.",
            "date_evenement": upcoming_at,
            "lieu": "Jardin municipal, Tunis",
            "ville": "Tunis",
            "capacite": 80,
            "statut": Evenement.Statut.PLANIFIE,
            "date_publication": now,
        },
    )
    if upcoming_event.data_provenance != DataProvenance.DEMO:
        raise ValueError("L'événement à venir n'a pas reçu la provenance demo.")
    totals["browsable_events_created"] += int(upcoming_created)
    _, pending_created = DemandeParticipationEvenement.objects.get_or_create(
        utilisateur=demo_citizen,
        evenement=upcoming_event,
        defaults={
            "type": "benevole",
            "motif": "Demande fictive pour tester le parcours citoyen.",
            "statut": DemandeParticipationEvenement.Statut.EN_ATTENTE,
        },
    )
    totals["upcoming_pending_participations_created"] += int(pending_created)
    _, campaign_pending_created = DemandeParticipationCampagne.objects.get_or_create(
        utilisateur=demo_citizen,
        campagne=active_campaign,
        defaults={
            "type": "benevole",
            "motif": "Demande fictive pour tester le parcours campagne.",
            "statut": DemandeParticipationCampagne.Statut.EN_ATTENTE,
        },
    )
    totals["upcoming_campaign_participations_created"] += int(campaign_pending_created)

    return {
        "source_run": run_dir.name,
        "source_seeds": manifest["seeds"],
        "events_per_seed_requested": events_per_seed,
        "created_users": created_users,
        "display_names_updated": renamed_demo_users,
        "cleaned": removed,
        "objects": dict(totals),
        "data_provenance": "demo",
        "real_data_modified": False,
    }
