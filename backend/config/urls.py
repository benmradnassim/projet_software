from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic.base import RedirectView
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from api.views import (
    CampagneViewSet,
    Connexion2faView,
    ConnexionView,
    CommentaireViewSet,
    DemandeOrganisateurViewSet,
    DemandeParticipationCampagneViewSet,
    DemandeParticipationEvenementViewSet,
    DonViewSet,
    EvenementViewSet,
    LikeViewSet,
    PublicationViewSet,
    SignalementViewSet,
    UtilisateurViewSet,
    health,
    mot_de_passe_oublie,
    register,
    reinitialiser_mot_de_passe,
    renvoyer_verification,
    verifier_email,
)
router = DefaultRouter()
router.register("utilisateurs", UtilisateurViewSet)
router.register("campagnes", CampagneViewSet)
router.register("evenements", EvenementViewSet)
router.register("publications", PublicationViewSet)
router.register("commentaires", CommentaireViewSet)
router.register("likes", LikeViewSet)
router.register("dons", DonViewSet)
router.register("participations/campagnes", DemandeParticipationCampagneViewSet)
router.register("participations/evenements", DemandeParticipationEvenementViewSet)
router.register("demandes-organisateur", DemandeOrganisateurViewSet)
router.register("signalements", SignalementViewSet, basename="signalement")
urlpatterns = [
    path("", RedirectView.as_view(url="/api/", permanent=False), name="home"),
    path("admin/", admin.site.urls),
    path("api/health/", health, name="health"),
    path("api/auth/inscription/", register, name="register"),
    path("api/auth/connexion/", ConnexionView.as_view(), name="token_obtain_pair"),
    path("api/auth/renouveler/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/auth/connexion/2fa/", Connexion2faView.as_view(), name="connexion_2fa"),
    path("api/auth/mot-de-passe-oublie/", mot_de_passe_oublie, name="mot_de_passe_oublie"),
    path("api/auth/reinitialiser-mot-de-passe/", reinitialiser_mot_de_passe, name="reinitialiser_mot_de_passe"),
    path("api/auth/verifier-email/", verifier_email, name="verifier_email"),
    path("api/auth/renvoyer-verification/", renvoyer_verification, name="renvoyer_verification"),
    path("api/", include(router.urls)),
]

# Photos envoyées (campagnes…) servies par Django en développement uniquement.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
