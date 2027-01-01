import uuid

from django.conf import settings
from django.db import models

from api.components.provenance import ProvenanceTrackedModel


class RecommendationSession(models.Model):
    """Server-issued snapshot of items returned by one recommendation request."""

    class Source(models.TextChoices):
        GENERAL = "general", "Classement général"
        ML = "ml", "Modèle ML validé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recommendation_sessions")
    source = models.CharField(max_length=12, choices=Source.choices)
    candidate_ids = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class RecommendationImpression(models.Model):
    class Context(models.TextChoices):
        DISCOVER = "discover", "Panneau Découvrir"

    session = models.ForeignKey(RecommendationSession, on_delete=models.CASCADE, related_name="impressions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recommendation_impressions")
    campaign = models.ForeignKey("api.Campagne", null=True, blank=True, on_delete=models.CASCADE, related_name="recommendation_impressions")
    event = models.ForeignKey("api.Evenement", null=True, blank=True, on_delete=models.CASCADE, related_name="recommendation_impressions")
    position = models.PositiveSmallIntegerField()
    context = models.CharField(max_length=16, choices=Context.choices, default=Context.DISCOVER)
    shown_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=(models.Q(campaign__isnull=False, event__isnull=True) | models.Q(campaign__isnull=True, event__isnull=False)), name="recommendation_impression_one_target"),
            models.UniqueConstraint(fields=["session", "campaign"], condition=models.Q(campaign__isnull=False), name="unique_reco_session_campaign"),
            models.UniqueConstraint(fields=["session", "event"], condition=models.Q(event__isnull=False), name="unique_reco_session_event"),
            models.UniqueConstraint(fields=["session", "position"], name="unique_reco_session_position"),
        ]
        indexes = [models.Index(fields=["user", "shown_at"], name="reco_impression_user_time")]


class RecommendationInterest(ProvenanceTrackedModel):
    """One declared, durable interest belonging to one citizen."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recommendation_interests",
    )
    key = models.SlugField(max_length=48)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="unique_user_recommendation_interest"),
        ]
        ordering = ["key"]

    def provenance_sources(self):
        return (self.user,)


class RecommendationFeedback(ProvenanceTrackedModel):
    """Latest explicit citizen response for one campaign or event."""

    class Value(models.TextChoices):
        NOT_INTERESTED = "not_interested", "Pas intéressé"
        HIDDEN = "hidden", "Masquer"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recommendation_feedback",
    )
    campaign = models.ForeignKey(
        "api.Campagne", null=True, blank=True, on_delete=models.CASCADE,
        related_name="recommendation_feedback",
    )
    event = models.ForeignKey(
        "api.Evenement", null=True, blank=True, on_delete=models.CASCADE,
        related_name="recommendation_feedback",
    )
    value = models.CharField(max_length=20, choices=Value.choices)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(campaign__isnull=False, event__isnull=True) | models.Q(campaign__isnull=True, event__isnull=False)),
                name="recommendation_feedback_one_target",
            ),
            models.UniqueConstraint(fields=["user", "campaign"], condition=models.Q(campaign__isnull=False), name="unique_reco_feedback_campaign"),
            models.UniqueConstraint(fields=["user", "event"], condition=models.Q(event__isnull=False), name="unique_reco_feedback_event"),
        ]

    def provenance_sources(self):
        target = self.campaign if self.campaign_id else self.event
        return (self.user, target)
