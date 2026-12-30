from rest_framework import serializers
from api.models import Signalement


class SignalementSerializer(serializers.ModelSerializer):
    declarant_nom = serializers.SerializerMethodField()

    class Meta:
        model = Signalement
        fields = "__all__"
        read_only_fields = [
            "id",
            "declarant",
            "statut",
            "date_signalement",
            "traite_par",
            "date_traitement",
            "reponse_organisateur",
            "date_reponse",
            "categorie",
            "score_ia",
        ]

    def get_declarant_nom(self, obj):
        if not obj.declarant:
            return "Utilisateur"

        full_name = (
            f"{getattr(obj.declarant, 'first_name', '')} "
            f"{getattr(obj.declarant, 'last_name', '')}"
        ).strip()

        return (
            full_name
            or getattr(obj.declarant, "nom", None)
            or getattr(obj.declarant, "username", None)
            or getattr(obj.declarant, "email", "Utilisateur")
        )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None)

        est_admin = getattr(user, "est_admin", False)
        est_declarant = instance.declarant_id == getattr(user, "id", None)

        # Anonymat : seuls l'admin et le déclarant voient l'identité
        if not est_admin and not est_declarant:
            data.pop("declarant", None)
            data.pop("declarant_nom", None)

        # Analyse IA : réservée à l'admin
        if not est_admin:
            for champ in ("categorie", "score_ia", "a_verifier"):
                data.pop(champ, None)

        return data
