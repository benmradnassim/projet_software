"""API endpoints for Don."""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from api.models import Campagne, Don, DonMateriel
from api.serializers import DonMaterielSerializer, DonSerializer
from api.components.don.affectation import affecter_dons_en_attente


class DonViewSet(viewsets.ModelViewSet):
    queryset = Don.objects.select_related("donateur", "campagne", "verifie_par")
    serializer_class = DonSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff or user.role == "admin":
            queryset = self.queryset
        elif user.role == "organisateur":
            queryset = self.queryset.filter(campagne__organisateur=user)
        else:
            queryset = self.queryset.filter(donateur=user)

        params = self.request.query_params
        filters = {
            "statut": "statut",
            "mode_paiement": "mode_paiement",
            "campagne": "campagne_id",
        }
        for param, field in filters.items():
            value = params.get(param)
            if value:
                queryset = queryset.filter(**{field: value})

        for param, lookup in (
            ("date_debut", "date_don__date__gte"),
            ("date_fin", "date_don__date__lte"),
        ):
            value = params.get(param)
            if value:
                parsed = parse_date(value)
                if parsed is None:
                    raise ValidationError({param: "Utilisez une date au format AAAA-MM-JJ."})
                queryset = queryset.filter(**{lookup: parsed})

        for param, lookup in (
            ("montant_min", "montant__gte"),
            ("montant_max", "montant__lte"),
        ):
            value = params.get(param)
            if value:
                try:
                    amount = Decimal(value)
                    if not amount.is_finite() or amount < 0:
                        raise InvalidOperation
                except (InvalidOperation, ValueError):
                    raise ValidationError({param: "Indiquez un montant positif valide."})
                queryset = queryset.filter(**{lookup: amount})

        search = params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(reference_paiement__icontains=search)
                | Q(donateur__email__icontains=search)
                | Q(donateur__first_name__icontains=search)
                | Q(donateur__last_name__icontains=search)
                | Q(campagne__categorie__icontains=search)
                | Q(campagne__titre__icontains=search)
            )
        return queryset.order_by("-date_don")

    def perform_create(self, serializer):
        auto = serializer.validated_data.get("affectation_automatique", False)
        serializer.save(
            donateur=self.request.user,
            campagne=None if auto else serializer.validated_data.get("campagne"),
        )
        affecter_dons_en_attente()
        serializer.instance.refresh_from_db()

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def verifier(self, request, pk=None):
        don = self.get_object()
        if request.data.get("conforme") is not True:
            raise ValidationError({"conforme": "Confirmez la vérification des informations avant validation."})
        if don.statut != Don.Statut.EN_ATTENTE:
            return Response(
                {"detail": "Seuls les dons en attente peuvent être vérifiés."},
                status=status.HTTP_409_CONFLICT,
            )

        commentaire = request.data.get("commentaire", "")
        if not isinstance(commentaire, str):
            raise ValidationError({"commentaire": "Le commentaire doit être du texte."})
        commentaire = commentaire.strip()
        if len(commentaire) > 1000:
            raise ValidationError({"commentaire": "Le commentaire ne peut pas dépasser 1000 caractères."})

        date_verification = timezone.now()
        updated = Don.objects.filter(
            pk=don.pk,
            statut=Don.Statut.EN_ATTENTE,
        ).update(
            statut=Don.Statut.CONFIRME,
            verifie_le=date_verification,
            verifie_par=request.user,
            commentaire_verification=commentaire,
        )
        if not updated:
            return Response(
                {"detail": "Ce don a déjà été vérifié."},
                status=status.HTTP_409_CONFLICT,
            )
        Campagne.objects.filter(pk=don.campagne_id).update(
            montant_collecte=F("montant_collecte") + don.montant
        )
        don.refresh_from_db()
        return Response(self.get_serializer(don).data)


class DonMaterielViewSet(viewsets.ModelViewSet):
    queryset = DonMateriel.objects.select_related("donateur", "campagne", "verifie_par")
    serializer_class = DonMaterielSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff or user.role == "admin":
            queryset = self.queryset
        elif user.role == "organisateur":
            queryset = self.queryset.filter(campagne__organisateur=user)
        else:
            queryset = self.queryset.filter(donateur=user)

        params = self.request.query_params
        for param, field in (
            ("statut", "statut"),
            ("campagne", "campagne_id"),
        ):
            value = params.get(param)
            if value:
                queryset = queryset.filter(**{field: value})

        for param, lookup in (
            ("date_debut", "date_don__date__gte"),
            ("date_fin", "date_don__date__lte"),
        ):
            value = params.get(param)
            if value:
                parsed = parse_date(value)
                if parsed is None:
                    raise ValidationError({param: "Utilisez une date au format AAAA-MM-JJ."})
                queryset = queryset.filter(**{lookup: parsed})

        for param, lookup in (
            ("quantite_min", "quantite_total__gte"),
            ("quantite_max", "quantite_total__lte"),
        ):
            value = params.get(param)
            if value:
                try:
                    quantity = int(value)
                    if quantity < 0:
                        raise ValueError
                except (TypeError, ValueError):
                    raise ValidationError({param: "Indiquez une quantité entière positive."})
                queryset = queryset.filter(**{lookup: quantity})

        search = params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(code__icontains=search)
                | Q(donateur__email__icontains=search)
                | Q(donateur__first_name__icontains=search)
                | Q(donateur__last_name__icontains=search)
                | Q(campagne__categorie__icontains=search)
                | Q(campagne__titre__icontains=search)
                | Q(articles__icontains=search)
            )
        return queryset.order_by("-date_don")

    def perform_create(self, serializer):
        auto = serializer.validated_data.get("affectation_automatique", False)
        articles = serializer.validated_data["articles"]
        serializer.save(
            donateur=self.request.user,
            campagne=None if auto else serializer.validated_data.get("campagne"),
            quantite_total=sum(article["quantite"] for article in articles),
        )
        affecter_dons_en_attente()
        serializer.instance.refresh_from_db()

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def verifier(self, request, pk=None):
        don = self.get_object()
        if request.data.get("conforme") is not True:
            raise ValidationError({"conforme": "Confirmez la réception et l’état des articles avant validation."})
        if don.statut != DonMateriel.Statut.EN_ATTENTE:
            return Response(
                {"detail": "Seuls les dons matériels en attente peuvent être vérifiés."},
                status=status.HTTP_409_CONFLICT,
            )

        commentaire = request.data.get("commentaire", "")
        if not isinstance(commentaire, str):
            raise ValidationError({"commentaire": "Le commentaire doit être du texte."})
        commentaire = commentaire.strip()
        if len(commentaire) > 1000:
            raise ValidationError({"commentaire": "Le commentaire ne peut pas dépasser 1000 caractères."})

        updated = DonMateriel.objects.filter(
            pk=don.pk,
            statut=DonMateriel.Statut.EN_ATTENTE,
        ).update(
            statut=DonMateriel.Statut.CONFIRME,
            verifie_le=timezone.now(),
            verifie_par=request.user,
            commentaire_verification=commentaire,
        )
        if not updated:
            return Response(
                {"detail": "Ce don matériel a déjà été vérifié."},
                status=status.HTTP_409_CONFLICT,
            )
        don.refresh_from_db()
        return Response(self.get_serializer(don).data)

