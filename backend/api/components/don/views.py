"""API endpoints for donations (travail de May : annulation et vérification des dons)."""
from django.db import transaction
from django.db.models import F, Q
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from api.models import Campagne, Don
from api.serializers import DonSerializer


class DonViewSet(viewsets.ModelViewSet):
    """
    POST /api/dons/                    crée un don « en attente » (donateur = utilisateur connecté)
    GET  /api/dons/?perimetre=mes      mes dons · ?perimetre=recus : dons reçus sur mes campagnes
    POST /api/dons/{id}/annuler/       le donateur annule un don encore en attente
    POST /api/dons/{id}/verifier/      l'organisateur confirme ou refuse un don en attente
    Un don ne se modifie ni ne se supprime : seules ces actions changent son statut.
    """

    queryset = Don.objects.select_related("campagne", "donateur").order_by("-date_don")
    serializer_class = DonSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    @staticmethod
    def _est_admin(user):
        return user.is_staff or user.role == "admin"

    def get_queryset(self):
        user = self.request.user
        perimetre = self.request.query_params.get("perimetre")
        if perimetre == "mes":
            return self.queryset.filter(donateur=user)
        if perimetre == "recus":
            return self.queryset.filter(campagne__organisateur=user)
        if self._est_admin(user):
            return self.queryset
        if user.role == "organisateur":
            return self.queryset.filter(Q(campagne__organisateur=user) | Q(donateur=user))
        return self.queryset.filter(donateur=user)

    def perform_create(self, serializer):
        serializer.save(donateur=self.request.user)

    def _don(self, pk):
        don = Don.objects.select_related("campagne").filter(pk=pk).first()
        if don is None or not self.get_queryset().filter(pk=pk).exists():
            raise NotFound("Don introuvable.")
        return don

    @action(detail=True, methods=["post"])
    def annuler(self, request, pk=None):
        """Le donateur annule un don encore en attente de confirmation."""
        with transaction.atomic():
            don = self._don(pk)
            if don.donateur_id != request.user.pk and not request.user.is_staff:
                raise PermissionDenied("Seul le donateur peut annuler ce don.")
            # Mise à jour conditionnelle : deux requêtes simultanées ne peuvent pas annuler un don déjà traité.
            if not Don.objects.filter(pk=don.pk, statut=Don.Statut.EN_ATTENTE).update(statut=Don.Statut.ANNULE):
                raise ValidationError({"detail": "Seul un don en attente peut être annulé."})
            don.statut = Don.Statut.ANNULE
        return Response(self.get_serializer(don).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def verifier(self, request, pk=None):
        """L'organisateur de la campagne confirme ou refuse un don en attente."""
        decision = request.data.get("statut")
        if decision not in {Don.Statut.CONFIRME, Don.Statut.REFUSE}:
            raise ValidationError({"statut": "Valeurs acceptées : 'confirme' ou 'refuse'."})

        with transaction.atomic():
            don = self._don(pk)
            if not self._est_admin(request.user) and don.campagne.organisateur_id != request.user.pk:
                raise PermissionDenied("Seul l'organisateur de la campagne peut vérifier ce don.")
            if not Don.objects.filter(pk=don.pk, statut=Don.Statut.EN_ATTENTE).update(statut=decision):
                raise ValidationError({"detail": "Ce don a déjà été traité."})
            don.statut = decision
            if decision == Don.Statut.CONFIRME:
                # Le montant collecté n'augmente qu'une fois, dans la même transaction.
                Campagne.objects.filter(pk=don.campagne_id).update(
                    montant_collecte=F("montant_collecte") + don.montant
                )
        return Response(self.get_serializer(don).data, status=status.HTTP_200_OK)
