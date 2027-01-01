from django.conf import settings
from django.db import models
from django.utils import timezone
from api.components.provenance import ProvenanceQuerySet, ProvenanceTrackedModel


class ImmutableSnapshotQuerySet(ProvenanceQuerySet):
    def update(self, **kwargs):
        raise ValueError("Un snapshot historique est immuable.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValueError("Un snapshot historique est immuable.")

    def delete(self):
        raise ValueError("Un snapshot historique ne peut pas être supprimé.")


ImmutableSnapshotManager = models.Manager.from_queryset(ImmutableSnapshotQuerySet)


class AppendOnlyHistoryQuerySet(ProvenanceQuerySet):
    def update(self, **kwargs):
        raise ValueError("Un historique append-only ne peut pas être modifié.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValueError("Un historique append-only ne peut pas être modifié.")

    def delete(self):
        raise ValueError("Un historique append-only ne peut pas être supprimé.")


AppendOnlyHistoryManager = models.Manager.from_queryset(AppendOnlyHistoryQuerySet)


class QRValidationAttempt(ProvenanceTrackedModel):
    class TargetType(models.TextChoices):
        CAMPAGNE = "campagne", "Campagne"
        EVENEMENT = "evenement", "Événement"
        UNKNOWN = "inconnu", "Inconnu"

    class Reason(models.TextChoices):
        SUCCESS = "success", "Validation réussie"
        MALFORMED = "malformed", "Format invalide"
        UNKNOWN = "unknown", "Code introuvable"
        WRONG_ORGANIZER = "wrong_organizer", "Organisateur non propriétaire"
        NOT_ACCEPTED = "not_accepted", "Participation non acceptée"
        ALREADY_USED = "already_used", "Présence déjà enregistrée"
        UNAUTHORIZED_ROLE = "unauthorized_role", "Rôle non autorisé"
        EVENT_CLOSED = "event_closed", "Pointage clôturé"
        TOO_EARLY = "too_early", "Scan avant la fenêtre autorisée"

    class Classification(models.TextChoices):
        NONE = "none", "Aucune anomalie"
        TECHNICAL = "technical", "Erreur technique"
        UNUSUAL = "unusual", "Comportement inhabituel"

    class Severity(models.TextChoices):
        INFO = "info", "Information"
        LOW = "low", "Faible"
        MEDIUM = "medium", "Modérée"
        HIGH = "high", "Élevée"

    attempted_at = models.DateTimeField(default=timezone.now, db_index=True)
    detected_at = models.DateTimeField(null=True, blank=True)
    scanner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="qr_validation_attempts",
    )
    # Null on old rows: scanner/demo provenance was not snapshotted at the time.
    scanner_is_demo = models.BooleanField(null=True, blank=True)
    participant_is_demo = models.BooleanField(null=True, blank=True)
    target_type = models.CharField(max_length=12, choices=TargetType.choices, default=TargetType.UNKNOWN, db_index=True)
    campagne = models.ForeignKey(
        "api.Campagne", null=True, blank=True, on_delete=models.SET_NULL, related_name="qr_validation_attempts"
    )
    evenement = models.ForeignKey(
        "api.Evenement", null=True, blank=True, on_delete=models.SET_NULL, related_name="qr_validation_attempts"
    )
    participation_campagne = models.ForeignKey(
        "api.DemandeParticipationCampagne",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="qr_validation_attempts",
    )
    participation_evenement = models.ForeignKey(
        "api.DemandeParticipationEvenement",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="qr_validation_attempts",
    )
    qr_fingerprint = models.CharField(max_length=64, db_index=True)
    succeeded = models.BooleanField(default=False, db_index=True)
    reason = models.CharField(max_length=24, choices=Reason.choices)
    classification = models.CharField(max_length=12, choices=Classification.choices, default=Classification.NONE, db_index=True)
    anomaly_category = models.CharField(max_length=32, blank=True, default="", db_index=True)
    severity = models.CharField(max_length=8, choices=Severity.choices, default=Severity.INFO)
    explanation = models.CharField(max_length=240, blank=True, default="")

    class Meta:
        ordering = ["-attempted_at", "-pk"]
        indexes = [
            models.Index(fields=["scanner", "attempted_at"], name="qr_scan_actor_time_idx"),
            models.Index(fields=["classification", "attempted_at"], name="qr_scan_anomaly_time_idx"),
        ]

    def provenance_sources(self):
        participant = self.participation_evenement if self.participation_evenement_id else (
            self.participation_campagne if self.participation_campagne_id else None
        )
        target = self.evenement if self.evenement_id else (self.campagne if self.campagne_id else None)
        return (self.scanner, participant, target)

    def __str__(self):
        return f"Tentative QR {self.pk}: {self.reason}"


class EventAttendanceClosure(ProvenanceTrackedModel):
    """Clôture explicite, distincte du statut métier de l'événement."""

    event = models.OneToOneField("api.Evenement", on_delete=models.CASCADE, related_name="attendance_closure")
    closed_at = models.DateTimeField(default=timezone.now, db_index=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="event_attendance_closures")
    event_date_at_close = models.DateTimeField()

    class Meta:
        ordering = ["-closed_at", "-pk"]

    def provenance_sources(self):
        return (self.event, self.closed_by)


class EventRegistrationClosure(ProvenanceTrackedModel):
    """Immutable, provenance-aware snapshot taken when registrations close."""

    event = models.OneToOneField(
        "api.Evenement", on_delete=models.PROTECT, related_name="registration_closure"
    )
    closed_at = models.DateTimeField(default=timezone.now, db_index=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="event_registration_closures"
    )
    event_date_at_close = models.DateTimeField()
    capacity_at_close = models.PositiveIntegerField()
    city_at_close = models.CharField(max_length=100, blank=True, default="")
    campaign_category_at_close = models.CharField(max_length=100, blank=True, default="")
    has_campaign_at_close = models.BooleanField(default=False)
    accepted_count_at_close = models.PositiveIntegerField()
    accepted_real_count_at_close = models.PositiveIntegerField()
    accepted_demo_count_at_close = models.PositiveIntegerField()
    accepted_unknown_count_at_close = models.PositiveIntegerField()

    objects = ImmutableSnapshotManager()

    class Meta:
        ordering = ["-closed_at", "-pk"]

    def provenance_sources(self):
        return (self.event, self.closed_by)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            stored = type(self)._base_manager.filter(pk=self.pk).values(
                "event_id", "closed_at", "closed_by_id", "event_date_at_close", "capacity_at_close",
                "city_at_close", "campaign_category_at_close", "has_campaign_at_close",
                "accepted_count_at_close", "accepted_real_count_at_close", "accepted_demo_count_at_close",
                "accepted_unknown_count_at_close", "data_provenance",
            ).first()
            if stored is not None and any(getattr(self, key) != value for key, value in stored.items()):
                raise ValueError("Un snapshot historique est immuable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Un snapshot historique ne peut pas être supprimé.")


class AttendanceDecision(ProvenanceTrackedModel):
    """Historique append-only des confirmations et corrections d'absence."""

    class Action(models.TextChoices):
        ABSENCE_CONFIRMED = "absence_confirmed", "Absence confirmée"
        ABSENCE_REVOKED = "absence_revoked", "Confirmation d'absence corrigée"

    class Reason(models.TextChoices):
        ORGANIZER_CONFIRMATION = "organizer_confirmation", "Confirmation explicite de l'organisateur"
        ADMINISTRATIVE_CORRECTION = "administrative_correction", "Correction administrative"

    participation = models.ForeignKey(
        "api.DemandeParticipationEvenement", on_delete=models.CASCADE, related_name="attendance_decisions"
    )
    action = models.CharField(max_length=24, choices=Action.choices)
    reason = models.CharField(max_length=32, choices=Reason.choices)
    decided_at = models.DateTimeField(default=timezone.now, db_index=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="attendance_decisions")
    supersedes = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="corrections"
    )

    class Meta:
        ordering = ["-decided_at", "-pk"]
        indexes = [models.Index(fields=["participation", "decided_at"], name="attendance_decision_time_idx")]

    objects = AppendOnlyHistoryManager()

    def provenance_sources(self):
        return (self.participation, self.decided_by)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            stored = type(self)._base_manager.filter(pk=self.pk).values(
                "participation_id", "action", "reason", "decided_at", "decided_by_id", "supersedes_id", "data_provenance"
            ).first()
            if stored is not None and any(getattr(self, key) != value for key, value in stored.items()):
                raise ValueError("Un historique append-only ne peut pas être modifié.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Un historique append-only ne peut pas être supprimé.")

    def __str__(self):
        return f"Attendance decision {self.pk}: {self.action}"


class AttendanceFeatureSnapshot(ProvenanceTrackedModel):
    """Public event-context snapshot captured at acceptance, before the outcome."""

    participation = models.OneToOneField(
        "api.DemandeParticipationEvenement", on_delete=models.CASCADE, related_name="attendance_feature_snapshot"
    )
    captured_at = models.DateTimeField(default=timezone.now, db_index=True)
    event_date_at_acceptance = models.DateTimeField()
    event_weekday = models.PositiveSmallIntegerField()
    event_month = models.PositiveSmallIntegerField()
    event_hour = models.PositiveSmallIntegerField()
    event_capacity = models.PositiveIntegerField()
    event_city = models.CharField(max_length=100, blank=True, default="")
    campaign_category = models.CharField(max_length=100, blank=True, default="")
    has_campaign = models.BooleanField(default=False)
    days_from_request_to_event = models.DecimalField(max_digits=10, decimal_places=3)
    prior_verified_attendances = models.PositiveIntegerField(default=0)

    class Meta:
        indexes = [models.Index(fields=["captured_at"], name="att_feature_captured_idx")]

    objects = ImmutableSnapshotManager()

    def provenance_sources(self):
        return (self.participation,)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            stored = type(self)._base_manager.filter(pk=self.pk).values(
                "participation_id", "captured_at", "event_date_at_acceptance", "event_weekday", "event_month",
                "event_hour", "event_capacity", "event_city", "campaign_category", "has_campaign",
                "days_from_request_to_event", "prior_verified_attendances", "data_provenance",
            ).first()
            if stored is not None and any(getattr(self, key) != value for key, value in stored.items()):
                raise ValueError("Un snapshot historique est immuable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Un snapshot historique ne peut pas être supprimé.")


class QRBehaviorReview(ProvenanceTrackedModel):
    """Human-reviewed QR behavior label; review text is never used as a feature."""

    class Decision(models.TextChoices):
        EXPECTED = "expected", "Comportement attendu"
        UNUSUAL = "unusual", "Comportement inhabituel confirmé"
        INCONCLUSIVE = "inconclusive", "Non concluant"

    attempt = models.OneToOneField(QRValidationAttempt, on_delete=models.CASCADE, related_name="behavior_review")
    decision = models.CharField(max_length=12, choices=Decision.choices, db_index=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="qr_behavior_reviews")
    reviewed_at = models.DateTimeField(default=timezone.now, db_index=True)
    note = models.CharField(max_length=240, blank=True, default="")

    objects = AppendOnlyHistoryManager()

    class Meta:
        ordering = ["-reviewed_at", "-pk"]

    def provenance_sources(self):
        return (self.attempt, self.reviewed_by)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            stored = type(self)._base_manager.filter(pk=self.pk).values(
                "attempt_id", "decision", "reviewed_by_id", "reviewed_at", "note", "data_provenance"
            ).first()
            if stored is not None and any(getattr(self, key) != value for key, value in stored.items()):
                raise ValueError("Une revue QR historique ne peut pas être remplacée.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Une revue QR historique ne peut pas être supprimée.")


class QRObservationGroup(ProvenanceTrackedModel):
    """Privacy-preserving, immutable aggregate of attempts in one UTC day window."""

    group_key = models.CharField(max_length=64, unique=True)
    target_type = models.CharField(max_length=12, choices=QRValidationAttempt.TargetType.choices)
    evenement = models.ForeignKey(
        "api.Evenement", null=True, blank=True, on_delete=models.PROTECT, related_name="qr_observation_groups"
    )
    campagne = models.ForeignKey(
        "api.Campagne", null=True, blank=True, on_delete=models.PROTECT, related_name="qr_observation_groups"
    )
    window_start = models.DateTimeField(db_index=True)
    window_end = models.DateTimeField()
    snapshot_at = models.DateTimeField(default=timezone.now)
    last_attempt_id = models.PositiveBigIntegerField()
    attempt_count = models.PositiveIntegerField()
    successful_attempts = models.PositiveIntegerField()
    failed_attempts = models.PositiveIntegerField()
    distinct_qr_fingerprints = models.PositiveIntegerField()
    repeated_fingerprint_attempts = models.PositiveIntegerField()
    active_minutes = models.PositiveIntegerField(default=0)

    objects = ImmutableSnapshotManager()

    class Meta:
        ordering = ["-window_start", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(evenement__isnull=False, campagne__isnull=True)
                           | models.Q(evenement__isnull=True, campagne__isnull=False)),
                name="qr_group_one_target",
            ),
            models.CheckConstraint(condition=models.Q(window_start__lt=models.F("window_end")), name="qr_group_valid_window"),
        ]

    def provenance_sources(self):
        return (self.evenement if self.evenement_id else self.campagne,)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            fields = [field.attname for field in self._meta.concrete_fields if not field.primary_key]
            stored = type(self)._base_manager.filter(pk=self.pk).values(*fields).first()
            if stored is not None and any(getattr(self, key) != value for key, value in stored.items()):
                raise ValueError("Un groupe d'observation QR est un snapshot immuable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Un groupe d'observation QR ne peut pas être supprimé.")


class QRObservationGroupReview(ProvenanceTrackedModel):
    class Decision(models.TextChoices):
        EXPECTED = "expected", "Comportement attendu"
        UNUSUAL = "unusual", "Comportement inhabituel"
        INCONCLUSIVE = "inconclusive", "Non concluant"

    class Reason(models.TextChoices):
        NORMAL_ACTIVITY = "normal_activity", "Activité attendue"
        TECHNICAL_ISSUE = "technical_issue", "Incident technique"
        REPEATED_VALIDATION = "repeated_validation", "Validations répétées à examiner"
        CONTEXT_MISMATCH = "context_mismatch", "Incohérence de contexte"
        INSUFFICIENT_CONTEXT = "insufficient_context", "Contexte insuffisant"
        OTHER = "other", "Autre motif"

    group = models.ForeignKey(QRObservationGroup, on_delete=models.PROTECT, related_name="reviews")
    decision = models.CharField(max_length=12, choices=Decision.choices, db_index=True)
    reason = models.CharField(max_length=32, choices=Reason.choices)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="qr_observation_group_reviews"
    )
    reviewed_at = models.DateTimeField(default=timezone.now, db_index=True)
    supersedes = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="corrections")

    objects = AppendOnlyHistoryManager()

    class Meta:
        ordering = ["-reviewed_at", "-pk"]
        indexes = [models.Index(fields=["group", "reviewed_at"], name="qr_group_review_time_idx")]

    def provenance_sources(self):
        return (self.group, self.reviewed_by)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            stored = type(self)._base_manager.filter(pk=self.pk).values(
                "group_id", "decision", "reason", "reviewed_by_id", "reviewed_at", "supersedes_id", "data_provenance"
            ).first()
            if stored is not None and any(getattr(self, key) != value for key, value in stored.items()):
                raise ValueError("Une revue QR append-only ne peut pas être modifiée.")
        if self.supersedes_id and self.supersedes.group_id != self.group_id:
            raise ValueError("Une correction doit référencer une revue du même groupe QR.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Une revue QR append-only ne peut pas être supprimée.")

