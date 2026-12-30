"""Shared endpoints not tied to a single domain resource."""
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenObtainPairView
from .components.utilisateur.securite import envoyer_verification_email
from .serializers import ConnexionSerializer, InscriptionSerializer, ProfilSerializer
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def health(request):
    return Response({"status": "ok", "service": "moubedra-api"})
@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def register(request):
    serializer = InscriptionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    envoyer_verification_email(user)
    return Response(
        {
            "message": "Votre compte a été créé. Cliquez sur le lien envoyé par e-mail pour l'activer.",
            "utilisateur": ProfilSerializer(user).data,
        },
        status=status.HTTP_201_CREATED,
    )


class ConnexionView(TokenObtainPairView):
    """Connexion JWT ; seuls les comptes au statut Actif peuvent se connecter (étape 1 si la 2FA est active)."""

    serializer_class = ConnexionSerializer
