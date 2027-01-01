"""API endpoints for DemandeParticipationEvenement."""
import uuid

from django.db import IntegrityError, transaction
from django_filters.rest_framework import DjangoFilterBackend
from django.db.models import Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response

from api.models import DemandeParticipationEvenement, Evenement
from api.permissions import CanManageParticipationEvenement
from api.participation_services import POINTS_PAR_ACCEPTATION, attribuer_points, envoyer_confirmation_acceptation
from api.serializers.participation_evenement import DemandeParticipationEvenementSerializer
from api.components.participation_intelligente.models import QRValidationAttempt
from api.components.participation_intelligente.services import process_qr_validation
from api.components.participation_intelligente.attendance_dataset import capture_attendance_feature_snapshot
from api.components.participation_intelligente.models import AttendanceDecision, EventAttendanceClosure, EventRegistrationClosure


class DemandeParticipationEvenementViewSet(viewsets.ModelViewSet):
    queryset = DemandeParticipationEvenement.objects.all()
    serializer_class = DemandeParticipationEvenementSerializer
    permission_classes = [CanManageParticipationEvenement]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "evenement": ["exact"],
        "statut": ["exact"],
        "type": ["exact"],
        "date_demande": ["date__gte", "date__lte"],
    }
    search_fields = ["motif", "type", "nom", "prenom", "evenement__titre", "utilisateur__email"]
    ordering_fields = ["date_demande", "date_arrivee", "statut", "type"]
    ordering = ["-date_demande"]

    def get_queryset(self):
        user = self.request.user
        qs = DemandeParticipationEvenement.objects.select_related("utilisateur", "evenement", "evenement__organisateur")
        if getattr(user, "role", None) == "organisateur":
            qs = qs.filter(Q(evenement__organisateur=user) | Q(utilisateur=user))
        elif getattr(user, "role", None) == "citoyen":
            qs = qs.filter(utilisateur=user)
        else:
            return qs.none()
        # ?perimetre=mes : mes demandes · ?perimetre=recues : demandes reçues sur mes événements
        perimetre = self.request.query_params.get("perimetre")
        if perimetre == "mes":
            qs = qs.filter(utilisateur=user)
        elif perimetre == "recues":
            qs = qs.filter(evenement__organisateur=user)
        return qs.order_by("-date_demande")

    def perform_create(self, serializer):
        user = self.request.user
        evenement = serializer.validated_data.get("evenement")
        if not evenement:
            raise ValidationError({"evenement": "Cet événement est requis."})
        if getattr(user, "role", None) == "organisateur" and evenement.organisateur_id == user.id:
            raise ValidationError({"evenement": "Vous ne pouvez pas participer à votre propre événement."})
        if getattr(user, "role", None) not in {"citoyen", "organisateur"}:
            raise PermissionDenied("Vous ne pouvez pas créer cette participation.")
        try:
            with transaction.atomic():
                event = Evenement.objects.select_for_update().get(pk=evenement.pk)
                if EventRegistrationClosure.objects.filter(event=event).exists():
                    raise ValidationError({"evenement": "Les inscriptions de cet événement sont clôturées."})
                if event.statut != Evenement.Statut.PLANIFIE:
                    raise ValidationError({"evenement": "Cet événement n'accepte pas de nouvelles participations."})
                accepted = DemandeParticipationEvenement.objects.filter(
                    evenement=event,
                    statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
                ).count()
                if accepted >= event.capacite:
                    raise ValidationError({"evenement": "La capacité maximale de cet événement est atteinte."})
                serializer.save(utilisateur=user)
        except IntegrityError:
            raise ValidationError({"evenement": "Vous avez déjà une demande pour cet événement."})

    def destroy(self, request, *args, **kwargs):
        participation = self.get_object()
        finalized = (
            participation.date_arrivee is not None
            or participation.attendance_decisions.exists()
            or (
                participation.statut == DemandeParticipationEvenement.Statut.ACCEPTEE
                    and (
                        EventAttendanceClosure.objects.filter(event_id=participation.evenement_id).exists()
                        or EventRegistrationClosure.objects.filter(event_id=participation.evenement_id).exists()
                    )
            )
        )
        if finalized:
            return Response(
                {"detail": "Une participation déjà pointée ou incluse dans un pointage clôturé ne peut pas être supprimée."},
                status=status.HTTP_409_CONFLICT,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["post"])
    def traiter(self, request, pk=None):
        participation = self.get_object()
        if participation.evenement.organisateur_id != request.user.id:
            return Response({"detail": "Seul l'organisateur de l'événement peut traiter cette demande."}, status=status.HTTP_403_FORBIDDEN)
        if participation.statut != DemandeParticipationEvenement.Statut.EN_ATTENTE:
            return Response({"detail": "Cette demande a déjà été traitée."}, status=status.HTTP_409_CONFLICT)

        action_value = request.data.get("action")
        if action_value not in {"accepter", "refuser"}:
            return Response({"action": "Utilisez 'accepter' ou 'refuser'."}, status=status.HTTP_400_BAD_REQUEST)

        if action_value == "refuser":
            participation.statut = DemandeParticipationEvenement.Statut.REFUSEE
            participation.date_traitement = timezone.now()
            participation.save(update_fields=["statut", "date_traitement"])
            return Response(DemandeParticipationEvenementSerializer(participation, context={"request": request}).data)

        with transaction.atomic():
            locked = DemandeParticipationEvenement.objects.select_for_update().select_related("evenement", "utilisateur").get(pk=participation.pk)
            if locked.statut != DemandeParticipationEvenement.Statut.EN_ATTENTE:
                return Response({"detail": "Cette demande a déjà été traitée."}, status=status.HTTP_409_CONFLICT)
            event = Evenement.objects.select_for_update().get(pk=locked.evenement_id)
            if EventRegistrationClosure.objects.filter(event=event).exists():
                return Response({"detail": "Les inscriptions de cet événement sont clôturées."}, status=status.HTTP_409_CONFLICT)
            if event.statut != Evenement.Statut.PLANIFIE:
                return Response({"detail": "Cet événement n'accepte pas de nouvelles participations."}, status=status.HTTP_409_CONFLICT)
            accepted = DemandeParticipationEvenement.objects.filter(
                evenement=event,
                statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            ).exclude(pk=locked.pk).count()
            if accepted >= event.capacite:
                return Response({"detail": "La capacité maximale de cet événement est atteinte."}, status=status.HTTP_409_CONFLICT)
            locked.statut = DemandeParticipationEvenement.Statut.ACCEPTEE
            locked.date_traitement = timezone.now()
            if not locked.code_qr:
                locked.code_qr = uuid.uuid4()
            points_gagnes = attribuer_points(locked)
            locked.save(update_fields=["statut", "date_traitement", "code_qr", "points_attribues"])
            capture_attendance_feature_snapshot(locked, captured_at=locked.date_traitement)
            participation = locked

        resultat_email = envoyer_confirmation_acceptation(
            participation,
            participation.evenement.titre,
            participation.evenement.date_evenement.strftime("%d/%m/%Y à %H:%M"),
            participation.evenement.lieu,
        )
        data = DemandeParticipationEvenementSerializer(participation, context={"request": request}).data
        return Response({
            **data,
            "points_gagnes": POINTS_PAR_ACCEPTATION if points_gagnes else 0,
            **resultat_email,
        })

    @action(detail=True, methods=["get"], url_path="qr_code")
    def qr_code(self, request, pk=None):
        participation = self.get_object()
        if participation.utilisateur_id != request.user.id:
            return Response({"detail": "Vous ne pouvez accéder qu'à votre propre QR code."}, status=status.HTTP_403_FORBIDDEN)
        if participation.statut != DemandeParticipationEvenement.Statut.ACCEPTEE or not participation.code_qr:
            return Response({"detail": "Le QR code n'est disponible que pour une participation acceptée."}, status=status.HTTP_400_BAD_REQUEST)
        participant = getattr(participation.utilisateur, "nom_complet", "") or participation.utilisateur.email
        return Response(
            {
                "code_qr": str(participation.code_qr),
                "evenement": participation.evenement.titre,
                "date_evenement": participation.evenement.date_evenement,
                "lieu": participation.evenement.lieu,
                "participant": participant,
            }
        )

    @action(detail=False, methods=["post"], url_path="verify-qr")
    def verify_qr(self, request):
        code_status, participation, body = process_qr_validation(
            scanner=request.user,
            raw_code=request.data.get("code_qr"),
            target_type=QRValidationAttempt.TargetType.EVENEMENT,
        )
        if code_status != status.HTTP_200_OK:
            if code_status == status.HTTP_403_FORBIDDEN and request.user.role == "organisateur":
                body["detail"] = "Ce QR code appartient à un autre événement."
            return Response(body, status=code_status)

        participant = getattr(participation.utilisateur, "nom_complet", "") or participation.utilisateur.email
        return Response(
            {
                "valide": True,
                "participation": DemandeParticipationEvenementSerializer(participation, context={"request": request}).data,
                "date_arrivee": participation.date_arrivee,
                "message": f"Présence confirmée pour {participant}",
            }
        )

    @action(detail=False, methods=["get"])
    def presences(self, request):
        queryset = self.filter_queryset(self.get_queryset()).filter(date_arrivee__isnull=False).order_by("-date_arrivee")
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(queryset, many=True).data)
