import hashlib
import hmac
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from api.components.campagne.models import Campagne
from api.components.evenement.models import Evenement
from api.components.participation_campagne.models import DemandeParticipationCampagne
from api.components.participation_evenement.models import DemandeParticipationEvenement
from .models import EventAttendanceClosure, QRValidationAttempt
from .rules import classify_qr_attempt


def qr_fingerprint(raw_code) -> str:
    """Retourne un HMAC non réversible ; le code QR brut n'est jamais persisté."""
    value = str(raw_code or "")[:512].encode("utf-8", errors="replace")
    key = str(settings.SECRET_KEY).encode("utf-8")
    return hmac.new(key, b"moubedra-qr-attempt-v1:" + value, hashlib.sha256).hexdigest()


def record_qr_attempt(
    *, scanner, raw_code, reason, target_type="inconnu", campagne=None, evenement=None, participation=None
):
    fingerprint = qr_fingerprint(raw_code)
    now = timezone.now()
    repeated = QRValidationAttempt.objects.filter(
        qr_fingerprint=fingerprint,
        attempted_at__gte=now - timedelta(minutes=15),
    ).exists()
    rule = classify_qr_attempt(reason, repeated=repeated)
    is_authenticated = getattr(scanner, "is_authenticated", False)
    scanner_value = scanner if is_authenticated else None
    is_demo = getattr(scanner, "is_demo", None) if is_authenticated else None
    event_participation = participation if isinstance(participation, DemandeParticipationEvenement) else None
    campaign_participation = participation if isinstance(participation, DemandeParticipationCampagne) else None
    return QRValidationAttempt.objects.create(
        scanner=scanner_value,
        scanner_is_demo=is_demo,
        participant_is_demo=participation.utilisateur.is_demo if participation is not None else None,
        target_type=target_type,
        campagne=campagne,
        evenement=evenement,
        participation_campagne=campaign_participation,
        participation_evenement=event_participation,
        qr_fingerprint=fingerprint,
        succeeded=reason == QRValidationAttempt.Reason.SUCCESS,
        reason=reason,
        classification=rule.classification,
        anomaly_category=rule.category,
        severity=rule.severity,
        explanation=rule.explanation,
        detected_at=now if rule.classification != QRValidationAttempt.Classification.NONE else None,
    )


def _resolve_participation(code, target_type=None):
    if target_type in (None, QRValidationAttempt.TargetType.EVENEMENT):
        participation = DemandeParticipationEvenement.objects.select_related("evenement", "utilisateur").filter(code_qr=code).first()
        if participation:
            return QRValidationAttempt.TargetType.EVENEMENT, participation
    if target_type in (None, QRValidationAttempt.TargetType.CAMPAGNE):
        participation = DemandeParticipationCampagne.objects.select_related("campagne", "utilisateur").filter(code_qr=code).first()
        if participation:
            return QRValidationAttempt.TargetType.CAMPAGNE, participation
    return None, None


def process_qr_validation(*, scanner, raw_code, target_type=None):
    """Valide un QR campagne/événement et journalise une seule fois chaque appel."""
    requested_type = target_type or QRValidationAttempt.TargetType.UNKNOWN
    if getattr(scanner, "role", None) != "organisateur":
        record_qr_attempt(scanner=scanner, raw_code=raw_code, reason=QRValidationAttempt.Reason.UNAUTHORIZED_ROLE, target_type=requested_type)
        return 403, None, {"valide": False, "detail": "Seul un organisateur peut vérifier un QR code."}

    try:
        code = uuid.UUID(str(raw_code))
    except (ValueError, TypeError, AttributeError):
        record_qr_attempt(scanner=scanner, raw_code=raw_code, reason=QRValidationAttempt.Reason.MALFORMED, target_type=requested_type)
        return 400, None, {"valide": False, "detail": "Code QR invalide."}

    resolved_type, participation = _resolve_participation(code, target_type)
    if participation is None:
        record_qr_attempt(scanner=scanner, raw_code=raw_code, reason=QRValidationAttempt.Reason.UNKNOWN, target_type=requested_type)
        return 404, None, {"valide": False, "detail": "Code QR introuvable."}

    if resolved_type == QRValidationAttempt.TargetType.CAMPAGNE:
        target = participation.campagne
        owner_id = target.organisateur_id
        accepted = participation.statut == DemandeParticipationCampagne.Statut.ACCEPTEE
        arrived = participation.date_arrivee
    else:
        target = participation.evenement
        owner_id = target.organisateur_id
        accepted = participation.statut == DemandeParticipationEvenement.Statut.ACCEPTEE
        arrived = participation.date_arrivee

    with transaction.atomic():
        if resolved_type == QRValidationAttempt.TargetType.EVENEMENT:
            target = Evenement.objects.select_for_update().get(pk=participation.evenement_id)
            if EventAttendanceClosure.objects.filter(event=target).exists():
                record_qr_attempt(
                    scanner=scanner,
                    raw_code=raw_code,
                    reason=QRValidationAttempt.Reason.EVENT_CLOSED,
                    target_type=resolved_type,
                    evenement=target,
                    participation=participation,
                )
                return 409, None, {"valide": False, "code": QRValidationAttempt.Reason.EVENT_CLOSED, "detail": "Le pointage de cet événement est clôturé."}
        if resolved_type == QRValidationAttempt.TargetType.CAMPAGNE:
            participation = DemandeParticipationCampagne.objects.select_for_update().select_related("campagne", "utilisateur").get(pk=participation.pk)
            target = participation.campagne
            owner_id = target.organisateur_id
            accepted = participation.statut == DemandeParticipationCampagne.Statut.ACCEPTEE
            arrived = participation.date_arrivee
        else:
            participation = DemandeParticipationEvenement.objects.select_for_update().select_related("evenement", "utilisateur").get(pk=participation.pk)
            target = participation.evenement
            owner_id = target.organisateur_id
            accepted = participation.statut == DemandeParticipationEvenement.Statut.ACCEPTEE
            arrived = participation.date_arrivee
        if owner_id != scanner.pk:
            record_qr_attempt(scanner=scanner, raw_code=raw_code, reason=QRValidationAttempt.Reason.WRONG_ORGANIZER, target_type=resolved_type, campagne=target if resolved_type == QRValidationAttempt.TargetType.CAMPAGNE else None, evenement=target if resolved_type == QRValidationAttempt.TargetType.EVENEMENT else None, participation=participation)
            return 403, None, {"valide": False, "detail": "Ce QR code appartient à un autre objet."}
        if not accepted:
            record_qr_attempt(scanner=scanner, raw_code=raw_code, reason=QRValidationAttempt.Reason.NOT_ACCEPTED, target_type=resolved_type, campagne=target if resolved_type == QRValidationAttempt.TargetType.CAMPAGNE else None, evenement=target if resolved_type == QRValidationAttempt.TargetType.EVENEMENT else None, participation=participation)
            return 400, participation, {"valide": False, "detail": "Cette participation n'est pas acceptée."}
        if resolved_type == QRValidationAttempt.TargetType.EVENEMENT:
            early_minutes = max(0, int(getattr(settings, "QR_CHECKIN_EARLY_MINUTES", 0)))
            opens_at = target.date_evenement - timedelta(minutes=early_minutes)
            if timezone.now() < opens_at:
                record_qr_attempt(
                    scanner=scanner,
                    raw_code=raw_code,
                    reason=QRValidationAttempt.Reason.TOO_EARLY,
                    target_type=resolved_type,
                    evenement=target,
                    participation=participation,
                )
                heure_locale = timezone.localtime(opens_at).strftime("%d/%m/%Y à %H:%M")
                return 400, participation, {
                    "valide": False,
                    "code": QRValidationAttempt.Reason.TOO_EARLY,
                    "detail": f"Le scan est trop anticipé. Le pointage ouvrira à partir du {heure_locale}.",
                }
        if arrived is not None:
            record_qr_attempt(scanner=scanner, raw_code=raw_code, reason=QRValidationAttempt.Reason.ALREADY_USED, target_type=resolved_type, campagne=target if resolved_type == QRValidationAttempt.TargetType.CAMPAGNE else None, evenement=target if resolved_type == QRValidationAttempt.TargetType.EVENEMENT else None, participation=participation)
            return 409, participation, {"valide": False, "detail": "La présence de ce participant a déjà été enregistrée.", "date_arrivee": arrived}

        participation.date_arrivee = timezone.now()
        participation.save(update_fields=["date_arrivee"])
        record_qr_attempt(scanner=scanner, raw_code=raw_code, reason=QRValidationAttempt.Reason.SUCCESS, target_type=resolved_type, campagne=target if resolved_type == QRValidationAttempt.TargetType.CAMPAGNE else None, evenement=target if resolved_type == QRValidationAttempt.TargetType.EVENEMENT else None, participation=participation)
    return 200, participation, {"valide": True, "date_arrivee": participation.date_arrivee}


def purge_expired_qr_attempts(now=None):
    retention_days = max(1, int(getattr(settings, "QR_ATTEMPT_RETENTION_DAYS", 90)))
    cutoff = (now or timezone.now()) - timedelta(days=retention_days)
    deleted, _ = QRValidationAttempt.objects.filter(attempted_at__lt=cutoff).delete()
    return deleted
