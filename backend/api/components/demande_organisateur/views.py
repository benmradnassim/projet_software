"""
API des demandes organisateur (module « Gestion des utilisateurs »).

- `POST /api/demandes-organisateur/` : un citoyen dépose sa demande (multipart si justificatif).
  Une seule demande active (en attente ou infos demandées) par compte.
- `PATCH /api/demandes-organisateur/<id>/` : le demandeur complète sa demande tant qu'elle est active ;
  une demande « Infos demandées » repasse « En attente ». L'analyse IA est relancée.
- `DELETE /api/demandes-organisateur/<id>/` : le demandeur annule sa demande active.
- `POST /api/demandes-organisateur/<id>/traiter/` (admin) : { decision: acceptee | refusee | infos, message }.
  Acceptée : le compte devient organisateur. Le demandeur est prévenu par e-mail.
- `GET /api/demandes-organisateur/<id>/justificatif/` : le document, pour le demandeur et les admins.
- `POST /api/demandes-organisateur/<id>/analyser/` (admin) : relance l'analyse IA.
- `GET /api/demandes-organisateur/compteur/` (admin) : { en_attente } pour le badge du menu.
Admins : `?statut=en_attente|infos|acceptee|refusee` pour filtrer.
"""
import mimetypes

from django.conf import settings
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from api.components.utilisateur.securite import _envoyer
from api.models import DemandeOrganisateur, Utilisateur
from api.permissions import IsAdminRole
from api.serializers import DemandeOrganisateurAdminSerializer, DemandeOrganisateurSerializer, TraitementDemandeSerializer

from .analyse import lancer_analyse

Statut = DemandeOrganisateur.Statut
ROLES_DEMANDEURS = (Utilisateur.Role.CITOYEN, Utilisateur.Role.UTILISATEUR)


def _envoyer_decision(demande):
    user = demande.utilisateur
    structure = demande.nom_structure or "votre structure"
    if demande.statut == Statut.ACCEPTEE:
        sujet, intro = "Votre demande organisateur est acceptée — moubedra", (
            f"Bonne nouvelle : {structure} est maintenant organisateur vérifié sur moubedra. "
            "Vous pouvez créer vos campagnes et vos événements."
        )
        lien, bouton = f"{settings.FRONTEND_URL}/organisateur", "Ouvrir mon espace organisateur"
    elif demande.statut == Statut.INFOS:
        sujet, intro = "Votre demande organisateur : informations demandées — moubedra", (
            f"Notre équipe a besoin de précisions pour valider {structure}."
        )
        lien, bouton = f"{settings.FRONTEND_URL}/espace/devenir-organisateur", "Compléter ma demande"
    else:
        sujet, intro = "Votre demande organisateur — moubedra", f"Après examen, nous ne pouvons pas valider {structure} pour le moment."
        lien, bouton = f"{settings.FRONTEND_URL}/espace/devenir-organisateur", "Voir ma demande"
    fin = f"Message de l'équipe : {demande.message_admin}" if demande.message_admin else "Merci pour votre engagement."
    _envoyer(user, sujet, intro, lien, bouton, fin)


class DemandeOrganisateurViewSet(viewsets.ModelViewSet):
    queryset = DemandeOrganisateur.objects.select_related("utilisateur", "traite_par")
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = self.queryset
        if not self.request.user.est_admin:
            return qs.filter(utilisateur=self.request.user)
        statut = self.request.query_params.get("statut")
        return qs.filter(statut=statut) if statut else qs

    def get_serializer_class(self):
        return DemandeOrganisateurAdminSerializer if self.request.user.est_admin else DemandeOrganisateurSerializer

    def get_object(self):
        try:
            return super().get_object()
        except Http404:
            raise NotFound("Demande introuvable")

    def _demande_du_demandeur(self):
        """Modifier ou annuler : réservé au demandeur, tant que la demande est active."""
        demande = self.get_object()
        if demande.utilisateur_id != self.request.user.pk:
            raise PermissionDenied("Seul le demandeur peut modifier sa demande. Un admin utilise « traiter ».")
        if not demande.est_active:
            raise ValidationError({"detail": "Cette demande a déjà été traitée."})
        return demande

    # ------------------------------------------------------------------ demandeur
    def perform_create(self, serializer):
        user = self.request.user
        if user.role not in ROLES_DEMANDEURS:
            raise ValidationError({"detail": "Votre compte est déjà organisateur ou administrateur."})
        if DemandeOrganisateur.objects.filter(utilisateur=user, statut__in=DemandeOrganisateur.STATUTS_ACTIFS).exists():
            raise ValidationError({"detail": "Vous avez déjà une demande en cours."})
        demande = serializer.save(utilisateur=user)
        lancer_analyse(demande)

    def partial_update(self, request, *args, **kwargs):
        demande = self._demande_du_demandeur()
        ancien = demande.justificatif.name if demande.justificatif else None
        serializer = self.get_serializer(demande, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        demande = serializer.save(statut=Statut.EN_ATTENTE)
        if ancien and ancien != (demande.justificatif.name if demande.justificatif else None):
            demande.justificatif.storage.delete(ancien)
        lancer_analyse(demande)
        return Response(self.get_serializer(demande).data)

    def destroy(self, request, *args, **kwargs):
        demande = self._demande_du_demandeur()
        if demande.justificatif:
            demande.justificatif.delete(save=False)
        demande.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get"], url_path="justificatif")
    def justificatif(self, request, pk=None):
        demande = self.get_object()  # demandeur ou admin (get_queryset filtre déjà)
        if not demande.justificatif:
            raise NotFound("Aucun justificatif pour cette demande.")
        nom = demande.justificatif.name.rsplit("/", 1)[-1]
        type_mime = mimetypes.guess_type(nom)[0] or "application/octet-stream"
        reponse = FileResponse(demande.justificatif.open("rb"), content_type=type_mime, filename=nom)
        reponse["X-Content-Type-Options"] = "nosniff"
        reponse["Cache-Control"] = "private, no-store"
        return reponse

    # ------------------------------------------------------------------ admin
    @action(detail=True, methods=["post"], url_path="traiter", permission_classes=[permissions.IsAuthenticated, IsAdminRole])
    def traiter(self, request, pk=None):
        demande = self.get_object()
        if not demande.est_active:
            raise ValidationError({"detail": "Cette demande a déjà été traitée."})
        serializer = TraitementDemandeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        demande.statut = serializer.validated_data["decision"]
        demande.message_admin = serializer.validated_data["message"]
        demande.traite_par = request.user
        demande.date_traitement = timezone.now()
        demande.save(update_fields=["statut", "message_admin", "traite_par", "date_traitement"])
        if demande.statut == Statut.ACCEPTEE:
            user = demande.utilisateur
            user.role = Utilisateur.Role.ORGANISATEUR
            user.nom_organisation = demande.nom_structure or user.nom_organisation
            user.date_validation = timezone.localdate()
            user.save(update_fields=["role", "nom_organisation", "date_validation"])
        _envoyer_decision(demande)
        messages = {Statut.ACCEPTEE: "Demande acceptée : le compte est maintenant organisateur.", Statut.REFUSEE: "Demande refusée.", Statut.INFOS: "Informations demandées."}
        return Response({"message": messages[demande.statut], "demande": DemandeOrganisateurAdminSerializer(demande).data})

    @action(detail=True, methods=["post"], url_path="analyser", permission_classes=[permissions.IsAuthenticated, IsAdminRole])
    def analyser(self, request, pk=None):
        demande = self.get_object()
        lancer_analyse(demande)
        return Response(DemandeOrganisateurAdminSerializer(demande).data)

    @action(detail=False, methods=["get"], url_path="compteur", permission_classes=[permissions.IsAuthenticated, IsAdminRole])
    def compteur(self, request):
        return Response({"en_attente": DemandeOrganisateur.objects.filter(statut=Statut.EN_ATTENTE).count()})
