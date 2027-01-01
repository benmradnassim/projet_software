from rest_framework import serializers

from .models import AttendanceDecision, QRValidationAttempt


class QRValidationAttemptSerializer(serializers.ModelSerializer):
    target_title = serializers.SerializerMethodField()
    target_id = serializers.SerializerMethodField()

    class Meta:
        model = QRValidationAttempt
        fields = [
            "id", "attempted_at", "detected_at", "target_type", "target_id", "target_title",
            "succeeded", "reason", "classification", "anomaly_category", "severity", "explanation",
        ]
        read_only_fields = fields

    def _visible_target(self, obj):
        user = self.context["request"].user
        if obj.campagne_id and (user.is_staff or getattr(user, "role", None) == "admin" or obj.campagne.organisateur_id == user.pk):
            return obj.campagne
        if obj.evenement_id and (user.is_staff or getattr(user, "role", None) == "admin" or obj.evenement.organisateur_id == user.pk):
            return obj.evenement
        return None

    def get_target_title(self, obj):
        target = self._visible_target(obj)
        return target.titre if target else None

    def get_target_id(self, obj):
        target = self._visible_target(obj)
        return target.pk if target else None


class AttendanceDecisionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendanceDecision
        fields = ["id", "participation", "action", "reason", "decided_at", "decided_by", "supersedes"]
        read_only_fields = fields
