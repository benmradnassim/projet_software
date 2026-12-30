from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status, viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from api.models import Signalement
from api.serializers import SignalementSerializer
from signalements_ia.services.integration import appliquer_analyse
from signalements_ia.services.similarite import trouver_similaires


class SignalementViewSet(viewsets.ModelViewSet):

    serializer_class = SignalementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user

        if getattr(user, "est_admin", False):
            return Signalement.objects.all().order_by("-date_signalement")

        est_org = getattr(user, "est_organisateur", False) or getattr(user, "role", None) == "organisateur"
        if est_org:
            return (
                Signalement.objects.filter(
                    Q(declarant=user)
                    | Q(campagne__organisateur=user)
                    | Q(evenement__organisateur=user)
                    | Q(publication__auteur=user)
                )
                .distinct()
                .order_by("-date_signalement")
            )

        return Signalement.objects.filter(declarant=user).order_by("-date_signalement")
    def perform_create(self, serializer):
        signalement = serializer.save(declarant=self.request.user)
        appliquer_analyse(signalement)

    # Annulation : seulement par le déclarant, et tant que c'est « en attente »
    def destroy(self, request, *args, **kwargs):
        signalement = self.get_object()
        if signalement.declarant_id != request.user.id:
            raise PermissionDenied("Vous ne pouvez annuler que vos signalements.")
        if signalement.statut != Signalement.Statut.EN_ATTENTE:
            return Response(
                {"detail": "Ce signalement est déjà pris en charge."},
                status=status.HTTP_409_CONFLICT,
            )
        return super().destroy(request, *args, **kwargs)

    # PUT et PATCH sur /signalements/<id>/ sont interdits
    # (la décision passe uniquement par l'action "traiter")
    def update(self, request, *args, **kwargs):
        return Response(
            {"detail": "Modification non autorisée."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    @action(detail=True, methods=["get"])
    def similaires(self, request, pk=None):
        if not getattr(request.user, "est_admin", False):
            return Response({"detail": "Réservé à l'administrateur."}, status=403)

        signalement = self.get_object()
        candidats = Signalement.objects.exclude(
            pk=signalement.pk
        ).order_by("-date_signalement")[:500]
        return Response(trouver_similaires(signalement, candidats))

    # ---------- Listes par rôle ----------

    @action(detail=False, methods=["get"], url_path="mes")
    def mes(self, request):
        qs = Signalement.objects.filter(declarant=request.user).order_by("-date_signalement")
        return Response(self.get_serializer(qs, many=True).data)

    @action(detail=False, methods=["get"], url_path="sur-mes-contenus")
    def sur_mes_contenus(self, request):
        qs = (
            Signalement.objects.filter(
                Q(campagne__organisateur=request.user)
                | Q(evenement__organisateur=request.user)
                | Q(publication__auteur=request.user)
            )
            .distinct()
            .order_by("-date_signalement")
        )
        return Response(self.get_serializer(qs, many=True).data)

    # ---------- Admin ----------
    @action(detail=False, methods=["get"])
    def statistiques(self, request):
        if not getattr(request.user, "est_admin", False):
            return Response({"detail": "Réservé à l'administrateur."}, status=403)

        qs = Signalement.objects.all()
        ouverts = qs.filter(statut__in=["en_attente", "en_cours"])

        return Response({
            "total": qs.count(),
            "en_attente": ouverts.count(),
            "traites": qs.filter(statut__in=["resolu", "rejete"]).count(),
            "a_verifier": ouverts.filter(a_verifier=True).count(),
            "par_categorie": list(
                qs.order_by().values("categorie")
                .annotate(nombre=Count("id"))
                .order_by("-nombre")
            ),
        })

    @action(detail=True, methods=["patch", "post"])
    def traiter(self, request, pk=None):
        user = request.user
        if not getattr(user, "est_admin", False):
            raise PermissionDenied("Seul un administrateur peut traiter un signalement.")

        signalement = self.get_object()

        # Garde AVANT toute modification
        if signalement.statut in (Signalement.Statut.RESOLU, Signalement.Statut.REJETE):
            return Response(
                {"detail": "Ce signalement est déjà traité."},
                status=status.HTTP_409_CONFLICT,
            )

        decision = request.data.get("decision")

        if decision == "retirer":
            signalement.statut = Signalement.Statut.RESOLU
        elif decision == "classer":
            signalement.statut = Signalement.Statut.REJETE
        else:
            return Response(
                {"detail": "Décision invalide. Utilisez 'retirer' ou 'classer'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        signalement.traite_par = user
        signalement.date_traitement = timezone.now()
        signalement.save(update_fields=["statut", "traite_par", "date_traitement"])

        return Response(self.get_serializer(signalement).data, status=status.HTTP_200_OK)

    # ---------- Organisateur ----------

    @action(detail=True, methods=["post"], url_path="reponse")
    def reponse(self, request, pk=None):
        signalement = self.get_object()
        user = request.user

        est_proprietaire = (
            (signalement.campagne_id and signalement.campagne.organisateur_id == user.id)
            or (signalement.evenement_id and signalement.evenement.organisateur_id == user.id)
            or (signalement.publication_id and signalement.publication.auteur_id == user.id)
        )
        if not est_proprietaire:
            raise PermissionDenied("Ce signalement ne concerne pas vos contenus.")

        if signalement.statut in (Signalement.Statut.RESOLU, Signalement.Statut.REJETE):
            return Response(
                {"detail": "Ce signalement est déjà traité."},
                status=status.HTTP_409_CONFLICT,
            )

        message = (request.data.get("message") or "").strip()
        if not message:
            return Response({"detail": "Le message est obligatoire."}, status=status.HTTP_400_BAD_REQUEST)
        if len(message) > 500:
            return Response({"detail": "500 caractères maximum."}, status=status.HTTP_400_BAD_REQUEST)

        signalement.reponse_organisateur = message
        signalement.date_reponse = timezone.now()
        signalement.save(update_fields=["reponse_organisateur", "date_reponse"])

        return Response(self.get_serializer(signalement).data, status=status.HTTP_200_OK)