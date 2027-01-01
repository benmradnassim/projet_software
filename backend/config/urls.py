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
    RecommendationsView,
    RecommendationImpressionsView,
    RecommendationInterestsView,
    RecommendationFeedbackView,
    AttendanceDatasetStatusView,
    AttendancePredictionView,
    CapacityForecastView,
    QrMlAlertsView,
    QRBehaviorReviewView,
    QRObservationGroupsView,
    QRObservationGroupReviewView,
    SmartParticipationOverviewView,
    SyntheticDemoOverviewView,
    AttendanceDecisionCorrectionViewSet,
    EventAttendanceViewSet,
    QRValidationAttemptViewSet,
    VerifyParticipationQRView,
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
router.register("participation-intelligente/qr-attempts", QRValidationAttemptViewSet, basename="qr-attempt")
router.register("participation-intelligente/evenements", EventAttendanceViewSet, basename="event-attendance")
router.register("participation-intelligente/decisions-presence", AttendanceDecisionCorrectionViewSet, basename="attendance-decision")
urlpatterns = [
    path("", RedirectView.as_view(url="/api/", permanent=False), name="home"),
    path("admin/", admin.site.urls),
    path("api/health/", health, name="health"),
    path(
        "api/recommandations/",
        RecommendationsView.as_view(),
        name="recommendations",
    ),
    path("api/recommandations/impressions/", RecommendationImpressionsView.as_view(), name="recommendation-impressions"),
    path("api/recommandations/interests/", RecommendationInterestsView.as_view(), name="recommendation-interests"),
    path("api/recommandations/feedback/", RecommendationFeedbackView.as_view(), name="recommendation-feedback"),
    path("api/participation-intelligente/verify-qr/", VerifyParticipationQRView.as_view({"post": "create"}), name="smart-participation-verify-qr"),
    path("api/participation-intelligente/attendance-dataset-status/", AttendanceDatasetStatusView.as_view(), name="attendance-dataset-status"),
    path("api/participation-intelligente/ml/", SmartParticipationOverviewView.as_view(), name="smart-participation-ml-overview"),
    path("api/participation-intelligente/demo/overview/", SyntheticDemoOverviewView.as_view(), name="smart-participation-demo-overview"),
    path("api/participation-intelligente/ml/qr-alerts/", QrMlAlertsView.as_view(), name="smart-participation-qr-ml-alerts"),
    path("api/participation-intelligente/ml/qr-alerts/<int:attempt_id>/review/", QRBehaviorReviewView.as_view(), name="smart-participation-qr-review"),
    path("api/participation-intelligente/ml/qr-observation-groups/", QRObservationGroupsView.as_view(), name="smart-participation-qr-observation-groups"),
    path("api/participation-intelligente/ml/qr-observation-groups/<str:group_key>/review/", QRObservationGroupReviewView.as_view(), name="smart-participation-qr-observation-group-review"),
    path("api/participation-intelligente/ml/evenements/<int:event_id>/attendance-prediction/", AttendancePredictionView.as_view(), name="smart-participation-attendance-prediction"),
    path("api/participation-intelligente/ml/evenements/<int:event_id>/capacity-forecast/", CapacityForecastView.as_view(), name="smart-participation-capacity-forecast"),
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
