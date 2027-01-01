"""API endpoints for Utilisateur (module « Gestion des utilisateurs »)."""
from django.conf import settings
from django.http import Http404
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.views import TokenViewBase

from api.models import EmpreinteVisage, JournalConnexion, Utilisateur
from api.permissions import IsAdminRole
from api.serializers import (
    ActivationVisageSerializer,
    ConnexionVisageSerializer,
    DefiVisageSerializer,
    ChangementMotDePasseSerializer,
    ChangementStatutSerializer,
    CodeTotpSerializer,
    Connexion2faSerializer,
    DesactivationTotpSerializer,
    EmailSerializer,
    JournalConnexionAdminSerializer,
    JournalConnexionSerializer,
    ProfilSerializer,
    ReinitialisationMotDePasseSerializer,
    UtilisateurSerializer,
    VerificationEmailSerializer,
)

from . import securite, visage


class AuthVisageThrottle(AnonRateThrottle):
    """Limite les tentatives de connexion par le visage (voir DEFAULT_THROTTLE_RATES["auth_visage"])."""

    scope = "auth_visage"


class UtilisateurViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Liste et détail : administrateurs uniquement (US-UTIL-16, US-UTIL-17).
    `moi/` : profil courant (US-UTIL-04, US-UTIL-05) ; `moi/mot-de-passe/` (US-UTIL-06).
    `{id}/statut/` : changement de statut par un admin (US-UTIL-18).
    `moi/2fa/configurer|activer|desactiver/` : double authentification TOTP.
    `moi/connexions/` : activité de connexion du compte, avec le score de risque de chaque tentative.
    `connexions-suspectes/` : connexions jugées suspectes par l'IA, tous comptes confondus (admin).
    `moi/visage/` : activer (POST), consulter (GET) ou supprimer (DELETE) la connexion par le visage.
    `visage/defi/` puis `visage/connexion/` : connexion sans mot de passe (publics, voir visage.py).
    Aucune suppression physique : la désactivation passe par le statut.
    """

    queryset = Utilisateur.objects.all().order_by("id")
    serializer_class = UtilisateurSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]
    # `date_inscription__gte` : « nouveaux cette semaine » sur la page admin.
    filterset_fields = {"role": ["exact"], "statut": ["exact"], "date_inscription": ["gte"]}
    search_fields = ["email", "first_name", "last_name", "prenom"]
    ordering_fields = ["date_inscription", "email", "last_name"]

    def get_object(self):
        try:
            return super().get_object()
        except Http404:
            raise NotFound("Compte introuvable")

    @action(detail=False, methods=["get", "patch"], url_path="moi", permission_classes=[permissions.IsAuthenticated])
    def moi(self, request):
        if request.method == "GET":
            return Response(ProfilSerializer(request.user).data)
        serializer = ProfilSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": "Profil mis à jour avec succès.", "utilisateur": serializer.data})

    @action(detail=False, methods=["post"], url_path="moi/mot-de-passe", permission_classes=[permissions.IsAuthenticated])
    def mot_de_passe(self, request):
        serializer = ChangementMotDePasseSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": "Mot de passe modifié avec succès."})

    @action(detail=True, methods=["post"], url_path="statut")
    def statut(self, request, pk=None):
        compte = self.get_object()
        if compte.pk == request.user.pk:
            raise PermissionDenied("Vous ne pouvez pas modifier le statut de votre propre compte.")
        serializer = ChangementStatutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        compte.statut = serializer.validated_data["statut"]
        compte.save(update_fields=["statut"])
        messages = {
            Utilisateur.Statut.ACTIF: "Compte réactivé.",
            Utilisateur.Statut.SUSPENDU: "Compte suspendu.",
            Utilisateur.Statut.DESACTIVE: "Compte désactivé.",
        }
        return Response(
            {"message": messages[compte.statut], "utilisateur": UtilisateurSerializer(compte).data},
            status=status.HTTP_200_OK,
        )

    # ------------------------------------------------------------------ connexions suspectes (IA)
    @action(detail=False, methods=["get"], url_path="moi/connexions", permission_classes=[permissions.IsAuthenticated])
    def mes_connexions(self, request):
        """Les 20 dernières tentatives de connexion sur mon compte."""
        connexions = JournalConnexion.objects.filter(utilisateur=request.user)[:20]
        return Response(JournalConnexionSerializer(connexions, many=True).data)

    @action(detail=False, methods=["get"], url_path="connexions-suspectes")
    def connexions_suspectes(self, request):
        """Connexions suspectes, les plus récentes d'abord (paginé). `?utilisateur=<id>` pour un seul compte."""
        connexions = JournalConnexion.objects.filter(suspecte=True).select_related("utilisateur")
        utilisateur = request.query_params.get("utilisateur")
        if utilisateur:
            if not utilisateur.isdigit():
                raise ValidationError({"utilisateur": "Identifiant invalide."})
            connexions = connexions.filter(utilisateur_id=utilisateur)
        page = self.paginate_queryset(connexions)
        return self.get_paginated_response(JournalConnexionAdminSerializer(page, many=True).data)

    # ------------------------------------------------------------------ double authentification
    @action(detail=False, methods=["post"], url_path="moi/2fa/configurer", permission_classes=[permissions.IsAuthenticated])
    def configurer_2fa(self, request):
        """Génère un nouveau secret ; il ne sert qu'une fois confirmé par un premier code (`activer`)."""
        user = request.user
        if user.totp_actif:
            raise ValidationError({"detail": "La double authentification est déjà activée."})
        user.totp_secret = securite.nouveau_secret_totp()
        user.totp_dernier_pas = None
        user.save(update_fields=["totp_secret", "totp_dernier_pas"])
        return Response({"secret": user.totp_secret, "otpauth_uri": securite.uri_totp(user)})

    @action(detail=False, methods=["post"], url_path="moi/2fa/activer", permission_classes=[permissions.IsAuthenticated])
    def activer_2fa(self, request):
        user = request.user
        if user.totp_actif:
            raise ValidationError({"detail": "La double authentification est déjà activée."})
        if not user.totp_secret:
            raise ValidationError({"detail": "Commencez par scanner le QR code."})
        serializer = CodeTotpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not securite.verifier_code_totp(user, serializer.validated_data["code"]):
            raise ValidationError({"code": "Code incorrect. Vérifiez l'heure de votre téléphone et réessayez."})
        user.totp_actif = True
        user.save(update_fields=["totp_actif"])
        return Response({"message": "Double authentification activée.", "utilisateur": ProfilSerializer(user).data})

    @action(detail=False, methods=["post"], url_path="moi/2fa/desactiver", permission_classes=[permissions.IsAuthenticated])
    def desactiver_2fa(self, request):
        """Exige le mot de passe ET un code valide : une session volée ne suffit pas à retirer la 2FA."""
        user = request.user
        if not user.totp_actif:
            raise ValidationError({"detail": "La double authentification n'est pas activée."})
        serializer = DesactivationTotpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not user.check_password(serializer.validated_data["mot_de_passe"]):
            raise ValidationError({"mot_de_passe": "Mot de passe incorrect."})
        if not securite.verifier_code_totp(user, serializer.validated_data["code"]):
            raise ValidationError({"code": "Code incorrect ou expiré."})
        user.totp_actif, user.totp_secret, user.totp_dernier_pas = False, "", None
        user.save(update_fields=["totp_actif", "totp_secret", "totp_dernier_pas"])
        return Response({"message": "Double authentification désactivée.", "utilisateur": ProfilSerializer(user).data})

    # ------------------------------------------------------------------ connexion par le visage
    @action(detail=False, methods=["get", "post", "delete"], url_path="moi/visage", permission_classes=[permissions.IsAuthenticated])
    def mon_visage(self, request):
        if request.method == "POST":
            serializer = ActivationVisageSerializer(data=request.data, context={"request": request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
            message = "Connexion par le visage activée."
        elif request.method == "DELETE":
            EmpreinteVisage.objects.filter(utilisateur=request.user).delete()
            message = "Connexion par le visage désactivée : l'empreinte de votre visage a été supprimée."
        else:
            message = None
        empreinte = EmpreinteVisage.objects.filter(utilisateur=request.user).first()
        etat = {
            "actif": empreinte is not None,
            "date_activation": empreinte.date_activation if empreinte else None,
            "derniere_utilisation": empreinte.derniere_utilisation if empreinte else None,
            "nombre_connexions": empreinte.nombre_connexions if empreinte else 0,
        }
        if message:
            etat["message"] = message
        return Response(etat, status=status.HTTP_201_CREATED if request.method == "POST" else status.HTTP_200_OK)

    @action(
        detail=False, methods=["post"], url_path="visage/defi",
        permission_classes=[permissions.AllowAny], throttle_classes=[AuthVisageThrottle],
    )
    def defi_visage(self, request):
        """Défi de la connexion par le visage : même réponse que l'adresse ait un compte ou non."""
        serializer = DefiVisageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        jeton, direction = visage.creer_defi(serializer.validated_data["email"])
        return Response({"jeton": jeton, "direction": direction, "duree": settings.VISAGE_DEFI_DUREE})

    @action(
        detail=False, methods=["post"], url_path="visage/connexion",
        permission_classes=[permissions.AllowAny], throttle_classes=[AuthVisageThrottle],
    )
    def connexion_visage(self, request):
        serializer = ConnexionVisageSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data)


# ---------------------------------------------------------------------- endpoints publics (api/auth/)
class AuthEmailThrottle(AnonRateThrottle):
    """Limite les demandes qui envoient un e-mail (voir DEFAULT_THROTTLE_RATES["auth_email"])."""

    scope = "auth_email"


MESSAGE_SI_COMPTE = "Si un compte correspond à cette adresse, un e-mail vient de lui être envoyé."


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([AuthEmailThrottle])
def mot_de_passe_oublie(request):
    """Envoie un lien de réinitialisation. La réponse est la même que l'e-mail existe ou non."""
    serializer = EmailSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = Utilisateur.objects.filter(
        email__iexact=serializer.validated_data["email"], statut=Utilisateur.Statut.ACTIF
    ).first()
    if user:
        securite.envoyer_reinitialisation(user)
    return Response({"message": MESSAGE_SI_COMPTE})


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def reinitialiser_mot_de_passe(request):
    serializer = ReinitialisationMotDePasseSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response({"message": "Mot de passe réinitialisé. Vous pouvez maintenant vous connecter."})


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def verifier_email(request):
    serializer = VerificationEmailSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = securite.verifier_jeton_email(serializer.validated_data["jeton"])
    if user is None:
        raise ValidationError({"detail": "Ce lien est invalide ou a expiré. Demandez un nouveau lien.", "code": "lien_invalide"})
    if user.statut == Utilisateur.Statut.ACTIF:
        return Response({"message": "Votre adresse e-mail est déjà vérifiée. Vous pouvez vous connecter."})
    if user.statut != Utilisateur.Statut.EN_ATTENTE:
        raise ValidationError({"detail": "Ce compte ne peut pas être activé.", "code": "compte_inactif"})
    user.statut = Utilisateur.Statut.ACTIF
    user.save(update_fields=["statut"])
    return Response({"message": "Adresse e-mail vérifiée : votre compte est activé. Vous pouvez vous connecter."})


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([AuthEmailThrottle])
def renvoyer_verification(request):
    serializer = EmailSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = Utilisateur.objects.filter(
        email__iexact=serializer.validated_data["email"], statut=Utilisateur.Statut.EN_ATTENTE
    ).first()
    if user:
        securite.envoyer_verification_email(user)
    return Response({"message": MESSAGE_SI_COMPTE})


class Connexion2faView(TokenViewBase):
    """Connexion, étape 2 : { jeton_2fa, code } -> { access, refresh }."""

    serializer_class = Connexion2faSerializer
