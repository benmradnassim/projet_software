"""API endpoints for Campagne."""

from django.db.models import Q
from django.db.models.deletion import ProtectedError
from .classification import classer
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from .prediction import predire, charger
from api.models import Campagne
from api.serializers.campagne import CampagnePhotoSerializer, CampagneSerializer
from api.components.campagne.permissions import CampagnePermission
import logging



from api.components.campagne.similarity import (
    ComparaisonCampagneSerializer,
    comparer_campagnes,
)

logger = logging.getLogger(__name__)

from api.components.campagne.suggestion_besoins import (
    DonneesInsuffisantes,
    SuggestionBesoinsSerializer,
    entrainer_modele_besoins,
    suggerer_articles,
)













class CampagneViewSet(viewsets.ModelViewSet):
    queryset = Campagne.objects.all()
    serializer_class = CampagneSerializer
    permission_classes = [CampagnePermission]

    def get_queryset(self):
        user = self.request.user

        qs = Campagne.objects.select_related("organisateur")

        # Administrateur : toutes les campagnes
        if user.is_authenticated and (
            user.role == "admin" or user.is_staff
        ):
            return qs

        # Organisateur : ses campagnes et les campagnes publiques
        if user.is_authenticated and user.role == "organisateur":
            return qs.filter(
                Q(organisateur=user) |
                Q(statut=Campagne.Statut.EN_COURS)
            )

        # Citoyen ou visiteur : uniquement les campagnes publiées
        return qs.filter(statut=Campagne.Statut.EN_COURS)



    @action(detail=False, methods=["post"], url_path="comparer")
    def comparer(self, request):
        serializer = ComparaisonCampagneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        campagnes = list(
            Campagne.objects.filter(statut=Campagne.Statut.EN_COURS)
            .exclude(pk=serializer.validated_data.get("campagne_id"))
            .only("id", "titre", "description", "categorie")
            .order_by("id")
        )
        if not campagnes:
            return Response([])

        try:
            resultats = comparer_campagnes(
                serializer.validated_data,
                campagnes,
            )
        except (ImportError, OSError, RuntimeError):
            logger.exception(
                "Le modèle de comparaison des campagnes est indisponible."
            )
            return Response(
                {
                    "detail": (
                        "Le modèle de similarité est indisponible. "
                        "Réessayez plus tard."
                    ),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(resultats)




    




    @action(detail=False, methods=["post"], url_path="suggerer-besoins")
    def suggerer_besoins(self, request):
        serializer = SuggestionBesoinsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            modele, classes = entrainer_modele_besoins()
            resultats = suggerer_articles(
                modele,
                classes,
                **serializer.validated_data,
            )
        except DonneesInsuffisantes as erreur:
            return Response(
                {"detail": str(erreur)},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except ImportError:
            return Response(
                {"detail": "La bibliothèque scikit-learn est indisponible."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(resultats)










    

    def perform_create(self, serializer):
        # Le propriétaire est automatiquement l'utilisateur connecté.
        serializer.save(
            organisateur=self.request.user,
            statut=Campagne.Statut.BROUILLON
        )

    def perform_destroy(self, instance):
        user = self.request.user
        is_admin = user.role == "admin" or user.is_staff

        # L'organisateur supprime uniquement ses brouillons.
        if not is_admin and instance.statut != Campagne.Statut.BROUILLON:
            raise ValidationError({
                "statut": "Seules les campagnes en brouillon peuvent être supprimées."
            })

        # Les dons associés peuvent protéger la campagne.
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": (
                    "Impossible de supprimer cette campagne : "
                    "des dons y sont associés."
                )
            })

    @action(
        detail=False,
        methods=["get"],
        url_path="mes-campagnes"
    )
    def mes_campagnes(self, request):
        # Réservé aux organisateurs (un visiteur anonyme n'a pas d'attribut `role`)
        if getattr(request.user, "role", None) != "organisateur":
            return Response(
                {"detail": "Accès réservé aux organisateurs."},
                status=status.HTTP_403_FORBIDDEN
            )

        qs = Campagne.objects.filter(
            organisateur=request.user
        ).order_by("-cree_le")

        page = self.paginate_queryset(qs)

        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)

    @action(
        detail=True,
        methods=["post"],
        url_path="publier"
    )
    def publier(self, request, pk=None):
        campagne = self.get_object()

        if campagne.statut != Campagne.Statut.BROUILLON:
            raise ValidationError({
                "statut": "Seule une campagne en brouillon peut être publiée."
            })

        campagne.statut = Campagne.Statut.EN_COURS
        campagne.save(update_fields=["statut", "modifie_le"])

        return Response({
            "message": "Campagne publiée avec succès.",
            "campagne": self.get_serializer(campagne).data
        })

    @action(
        detail=True,
        methods=["post"],
        url_path="cloturer"
    )
    def cloturer(self, request, pk=None):
        campagne = self.get_object()

        if campagne.statut != Campagne.Statut.EN_COURS:
            raise ValidationError({
                "statut": "Seule une campagne en cours peut être clôturée."
            })

        campagne.statut = Campagne.Statut.CLOTUREE
        campagne.save(update_fields=["statut", "modifie_le"])

        return Response({
            "message": "Campagne clôturée avec succès.",
            "campagne": self.get_serializer(campagne).data
        })

    @action(
        detail=True,
        methods=["post"],
        url_path="photo",
        parser_classes=[MultiPartParser, FormParser],
    )
    def photo(self, request, pk=None):
        """Envoie (ou remplace) la photo de la campagne : multipart, champ `photo`."""
        campagne = self.get_object()

        serializer = CampagnePhotoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        ancienne = campagne.photo.name if campagne.photo else None
        campagne.photo = serializer.validated_data["photo"]
        campagne.save(update_fields=["photo", "modifie_le"])

        # `image` reste le seul champ lu par le front : il reçoit l'URL de la photo.
        campagne.image = request.build_absolute_uri(campagne.photo.url)
        campagne.save(update_fields=["image", "modifie_le"])

        if ancienne and ancienne != campagne.photo.name:
            campagne.photo.storage.delete(ancienne)

        return Response(self.get_serializer(campagne).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="prediction-succes"
    )
    def prediction_succes(self, request, pk=None):
        """Prédiction du succès avec Random Forest."""

        campagne = self.get_object()

        taux = (
            request.data.get("tnd_par_usd")
            if hasattr(request.data, "get")
            else None
        )

        if isinstance(taux, bool) or not isinstance(
            taux, (str, int, float)
        ):
            return Response(
                {"detail": "Veuillez renseigner le taux de change."},
                status=400
            )

        try:
            charger()

        except (OSError, ValueError, KeyError, TypeError):
            logger.exception("Chargement du modèle impossible")

            return Response(
                {"detail": "Modèle IA indisponible."},
                status=503
            )

        try:
            score = predire(
                campagne.titre,
                campagne.date_debut,
                campagne.date_fin,
                campagne.objectif_montant,
                taux
            )

        except (ValueError, OverflowError):
            return Response(
                {
                    "detail": "Vérifie le taux, le titre, "
                              "la durée et l’objectif."
                },
                status=400
            )

        except (TypeError, KeyError, IndexError, ZeroDivisionError):
            logger.exception("Erreur du modèle")

            return Response(
                {"detail": "Prédiction indisponible."},
                status=503
            )

        return Response({
            "campagne_id": campagne.id,
            "titre": campagne.titre,
            "score": round(score * 100, 1),
            "modele": "Random Forest",
            "source": "Kickstarter",
            "experimental": True,
        })
        
    @action(
        detail=False,
        methods=["post"],
        url_path="classer-campagne"
    )
    def classer_campagne(self, request):
        """Classification automatique pour l'administration."""
       

        if not hasattr(request.data, "get"):

            return Response(
                {"detail": "Données invalides."},
                status=400
            )

        titre = request.data.get(
            "titre",
            ""
        )

        description = request.data.get(
            "description",
            ""
        )

        if not isinstance(titre, str) or not isinstance(
            description, str
        ):

            return Response(
                {"detail": "Texte invalide."},
                status=400
            )

        titre = titre.strip()

        description = description.strip()

        if not titre and not description:

            return Response(
                {
                    "detail": (
                        "Veuillez renseigner un titre "
                        "ou une description."
                    )
                },
                status=400
            )

        if len(titre) > 200 or len(description) > 20000:

            return Response(
                {"detail": "Texte trop long."},
                status=400
            )

        texte = f"{titre} {description}"

        try:

            resultat = classer(texte)

        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            ZeroDivisionError
        ):

            logger.exception(
                "Erreur de classification des campagnes"
            )

            return Response(
                {
                    "detail": (
                        "Le modèle de classification "
                        "est indisponible."
                    )
                },
                status=503
            )

        return Response({

            "categorie": resultat["categorie"],

            "termes": resultat["termes"],

            "scores": resultat["scores"],

            "modele": "TF-IDF + Logistic Regression",

        })
    @action(
        detail=True,
        methods=["post"],
        url_path="simuler"
    )
    def simuler_campagne(self, request, pk=None):

        """Simulation virtuelle d'une campagne."""

        from .simulation import simuler

        campagne = self.get_object()

        # Vérification du propriétaire

        if (
            request.user.role != "organisateur"
            or campagne.organisateur_id != request.user.id
        ):

            return Response(
                {
                    "detail": "Accès refusé."
                },
                status=403
            )

        # Simulation réservée aux brouillons

        if campagne.statut != "brouillon":

            return Response(
                {
                    "detail": (
                        "La simulation est réservée "
                        "aux campagnes en brouillon."
                    )
                },
                status=400
            )

        if not isinstance(request.data, dict):

            return Response(
                {"detail": "Données invalides."},
                status=400
            )

        try:

            resultat = simuler(
                campagne,
                request.data
            )

            return Response(
                resultat,
                status=200
            )

        except (
            ValueError,
            TypeError,
            OverflowError
        ):

            return Response(
                {
                    "detail": (
                        "Vérifiez les paramètres du brouillon "
                        "et de la simulation. "
                        "Le taux doit être positif, "
                        "le titre doit contenir entre 3 et 150 caractères, "
                        "la durée entre 2 et 60 jours "
                        "et l'objectif entre 50 et 100 000 USD "
                        "après conversion."
                    )
                },
                status=400
            )

        except (
            OSError,
            KeyError,
            IndexError
        ):

            return Response(
                {
                    "detail": "Modèle IA indisponible."
                },
                status=503
            )




    
