from django.conf import settings
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers

from api.models import DemandeOrganisateur

EXTENSIONS_JUSTIFICATIF = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}


class DemandeOrganisateurSerializer(serializers.ModelSerializer):
    """
    Ce que voit et envoie le demandeur. L'analyse IA n'est PAS exposée ici : elle est réservée aux admins
    (sinon on apprendrait à la contourner). `justificatif` : fichier PDF ou image (multipart), facultatif.
    """

    statut_label = serializers.CharField(source="get_statut_display", read_only=True)
    justificatif = serializers.FileField(write_only=True, required=False, allow_null=True)
    justificatif_nom = serializers.SerializerMethodField()

    class Meta:
        model = DemandeOrganisateur
        fields = [
            "id", "nom_structure", "motif", "justificatif", "justificatif_nom", "statut", "statut_label",
            "date_demande", "date_traitement", "message_admin",
        ]
        read_only_fields = ["id", "statut", "date_demande", "date_traitement", "message_admin"]

    def get_justificatif_nom(self, obj):
        return obj.justificatif.name.rsplit("/", 1)[-1] if obj.justificatif else None

    def validate_motif(self, value):
        value = value.strip()
        if len(value) < 40:
            raise serializers.ValidationError("Présentez votre structure en 40 caractères minimum.")
        if len(value) > 2000:
            raise serializers.ValidationError("2000 caractères maximum.")
        return value

    def validate_nom_structure(self, value):
        return value.strip()

    def validate_justificatif(self, fichier):
        if fichier is None:
            return None
        if fichier.size > settings.DEMANDE_JUSTIFICATIF_MAX_MO * 1024 * 1024:
            raise serializers.ValidationError(f"Fichier trop lourd : {settings.DEMANDE_JUSTIFICATIF_MAX_MO} Mo maximum.")
        extension = "." + fichier.name.rsplit(".", 1)[-1].lower() if "." in fichier.name else ""
        if extension not in EXTENSIONS_JUSTIFICATIF:
            raise serializers.ValidationError("Formats acceptés : PDF, PNG, JPG ou WEBP.")
        # On vérifie le contenu réel, pas seulement l'extension.
        debut = fichier.read(5)
        fichier.seek(0)
        if extension == ".pdf":
            if debut[:4] != b"%PDF":
                raise serializers.ValidationError("Ce fichier n'est pas un PDF valide.")
        else:
            try:
                Image.open(fichier).verify()
            except (UnidentifiedImageError, OSError, SyntaxError):
                raise serializers.ValidationError("Cette image est illisible.")
            fichier.seek(0)
        return fichier


class DemandeOrganisateurAdminSerializer(DemandeOrganisateurSerializer):
    """Vue admin : le demandeur, l'analyse IA (null = en cours) et qui a traité la demande."""

    utilisateur = serializers.SerializerMethodField()
    traite_par_nom = serializers.SerializerMethodField()
    a_justificatif = serializers.SerializerMethodField()

    class Meta(DemandeOrganisateurSerializer.Meta):
        fields = [*DemandeOrganisateurSerializer.Meta.fields, "utilisateur", "traite_par_nom", "a_justificatif", "score_ia", "analyse"]
        read_only_fields = fields

    def get_utilisateur(self, obj):
        u = obj.utilisateur
        return {
            "id": u.id, "email": u.email, "nom_complet": u.nom_complet, "ville": u.ville,
            "statut": u.statut, "date_inscription": u.date_inscription, "totp_actif": u.totp_actif,
        }

    def get_traite_par_nom(self, obj):
        return obj.traite_par.nom_complet if obj.traite_par else None

    def get_a_justificatif(self, obj):
        return bool(obj.justificatif)


class TraitementDemandeSerializer(serializers.Serializer):
    """Décision d'un admin. Un message est obligatoire pour refuser ou demander des informations."""

    decision = serializers.ChoiceField(choices=[
        DemandeOrganisateur.Statut.ACCEPTEE, DemandeOrganisateur.Statut.REFUSEE, DemandeOrganisateur.Statut.INFOS,
    ])
    message = serializers.CharField(required=False, allow_blank=True, max_length=1000, default="")

    def validate(self, attrs):
        attrs["message"] = attrs["message"].strip()
        if attrs["decision"] != DemandeOrganisateur.Statut.ACCEPTEE and not attrs["message"]:
            raise serializers.ValidationError({"message": "Expliquez votre décision au demandeur."})
        return attrs
