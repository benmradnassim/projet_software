"""API endpoints for DemandeParticipationCampagne."""
import uuid

from django.db import transaction
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response

from api.models import DemandeParticipationCampagne
from api.participation_services import POINTS_PAR_ACCEPTATION, attribuer_points, envoyer_confirmation_acceptation
from api.serializers import DemandeParticipationCampagneSerializer
from api.permissions import IsParticipationOwnerOrOrganizer


class DemandeParticipationCampagneViewSet(viewsets.ModelViewSet):
    queryset = DemandeParticipationCampagne.objects.all()
    serializer_class = DemandeParticipationCampagneSerializer
    permission_classes = [permissions.IsAuthenticated, IsParticipationOwnerOrOrganizer]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "campagne": ["exact"],
        "utilisateur": ["exact"],
        "statut": ["exact"],
        "type": ["exact"],
        "date_demande": ["date__gte", "date__lte"],
    }
    search_fields = ["motif", "type", "campagne__titre", "utilisateur__email"]
    ordering_fields = ["date_demande", "date_arrivee", "statut", "type"]
    ordering = ["-date_demande"]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff or user.role == "admin":
            return self.queryset.select_related("utilisateur", "campagne")
        if user.role == "organisateur":
            return self.queryset.filter(campagne__organisateur=user).select_related("utilisateur", "campagne")
        return self.queryset.filter(utilisateur=user).select_related("utilisateur", "campagne")

    def perform_create(self, serializer):
        serializer.save(utilisateur=self.request.user)

    def perform_update(self, serializer):
        if serializer.instance.statut != DemandeParticipationCampagne.Statut.EN_ATTENTE:
            raise serializers.ValidationError({"detail": "Seules les participations en attente peuvent être modifiées."})
        serializer.save()

    @action(detail=True, methods=["post"])
    def traiter(self, request, pk=None):
        participation = self.get_object()
        if not (request.user.is_staff or request.user.role == "admin" or participation.campagne.organisateur_id == request.user.id):
            return Response({"detail": "Seul l'organisateur de la campagne peut traiter cette demande."}, status=status.HTTP_403_FORBIDDEN)
        if participation.statut != DemandeParticipationCampagne.Statut.EN_ATTENTE:
            return Response({"detail": "Cette demande a déjà été traitée."}, status=status.HTTP_409_CONFLICT)

        statut = request.data.get("statut")
        if statut not in {DemandeParticipationCampagne.Statut.ACCEPTEE, DemandeParticipationCampagne.Statut.REFUSEE}:
            return Response({"statut": "Utilisez 'acceptee' ou 'refusee'."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            locked = (
                DemandeParticipationCampagne.objects.select_for_update()
                .select_related("campagne", "utilisateur")
                .get(pk=participation.pk)
            )
            if locked.statut != DemandeParticipationCampagne.Statut.EN_ATTENTE:
                return Response({"detail": "Cette demande a déjà été traitée."}, status=status.HTTP_409_CONFLICT)
            locked.statut = statut
            points_gagnes = False
            if statut == DemandeParticipationCampagne.Statut.ACCEPTEE:
                points_gagnes = attribuer_points(locked)
            locked.save(update_fields=["statut", "points_attribues"])
            participation = locked

        data = DemandeParticipationCampagneSerializer(participation, context={"request": request}).data
        if statut == DemandeParticipationCampagne.Statut.ACCEPTEE:
            campagne = participation.campagne
            resultat_email = envoyer_confirmation_acceptation(
                participation,
                campagne.titre,
                f"Du {campagne.date_debut:%d/%m/%Y} au {campagne.date_fin:%d/%m/%Y}",
                campagne.point_collecte or campagne.ville,
            )
            return Response({
                **data,
                "points_gagnes": POINTS_PAR_ACCEPTATION if points_gagnes else 0,
                **resultat_email,
            })
        return Response(data)

    @action(detail=True, methods=["post"])
    def annuler(self, request, pk=None):
        participation = self.get_object()
        if participation.utilisateur_id != request.user.id and not (request.user.is_staff or request.user.role == "admin"):
            return Response({"detail": "Vous ne pouvez annuler que votre propre participation."}, status=status.HTTP_403_FORBIDDEN)
        if participation.statut == DemandeParticipationCampagne.Statut.ANNULEE:
            return Response({"detail": "Cette participation est déjà annulée."}, status=status.HTTP_409_CONFLICT)

        participation.statut = DemandeParticipationCampagne.Statut.ANNULEE
        participation.save(update_fields=["statut"])
        return Response(DemandeParticipationCampagneSerializer(participation, context={"request": request}).data)

    @action(detail=True, methods=["get"], url_path="qr_code")
    def qr_code(self, request, pk=None):
        participation = self.get_object()
        if participation.utilisateur_id != request.user.id:
            return Response({"detail": "Vous ne pouvez accéder qu'à votre propre QR code."}, status=status.HTTP_403_FORBIDDEN)
        if participation.statut != DemandeParticipationCampagne.Statut.ACCEPTEE:
            return Response({"detail": "Le QR code n'est disponible que pour une participation acceptée."}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            "code_qr": str(participation.code_qr),
            "campagne": participation.campagne.titre,
            "date_debut": participation.campagne.date_debut,
            "date_fin": participation.campagne.date_fin,
            "lieu": participation.campagne.point_collecte or participation.campagne.ville,
            "participant": getattr(participation.utilisateur, "nom_complet", "") or participation.utilisateur.email,
        })

    @action(detail=False, methods=["post"], url_path="verify-qr")
    def verify_qr(self, request):
        if getattr(request.user, "role", None) != "organisateur":
            return Response({"valide": False, "detail": "Seul un organisateur peut vérifier un QR code."}, status=status.HTTP_403_FORBIDDEN)
        try:
            code_qr = uuid.UUID(str(request.data.get("code_qr")))
        except (ValueError, TypeError, AttributeError):
            return Response({"valide": False, "detail": "Code QR invalide."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            try:
                participation = (
                    DemandeParticipationCampagne.objects.select_for_update()
                    .select_related("utilisateur", "campagne")
                    .get(code_qr=code_qr)
                )
            except DemandeParticipationCampagne.DoesNotExist:
                return Response({"valide": False, "detail": "Code QR introuvable."}, status=status.HTTP_404_NOT_FOUND)

            if participation.campagne.organisateur_id != request.user.id:
                return Response({"valide": False, "detail": "Ce QR code appartient à une autre campagne."}, status=status.HTTP_403_FORBIDDEN)
            if participation.statut != DemandeParticipationCampagne.Statut.ACCEPTEE:
                return Response({"valide": False, "detail": "Cette participation n'est pas acceptée."}, status=status.HTTP_400_BAD_REQUEST)
            if participation.date_arrivee is not None:
                return Response({
                    "valide": False,
                    "detail": "La présence de ce participant a déjà été enregistrée.",
                    "date_arrivee": participation.date_arrivee,
                }, status=status.HTTP_409_CONFLICT)

            participation.date_arrivee = timezone.now()
            participation.save(update_fields=["date_arrivee"])

        data = DemandeParticipationCampagneSerializer(participation, context={"request": request}).data
        participant = getattr(participation.utilisateur, "nom_complet", "") or participation.utilisateur.email
        return Response({
            "valide": True,
            "participation": data,
            "date_arrivee": participation.date_arrivee,
            "message": f"Présence confirmée pour {participant}",
        })

    @action(detail=False, methods=["get"])
    def presences(self, request):
        queryset = self.filter_queryset(self.get_queryset()).filter(date_arrivee__isnull=False).order_by("-date_arrivee")
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(queryset, many=True).data)

