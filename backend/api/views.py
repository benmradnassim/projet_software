"""Aggregate imports for URL configuration; each view is defined by its component."""
from .components.utilisateur.views import (
    Connexion2faView,
    UtilisateurViewSet,
    mot_de_passe_oublie,
    reinitialiser_mot_de_passe,
    renvoyer_verification,
    verifier_email,
)
from .components.campagne.views import CampagneViewSet
from .components.evenement.views import EvenementViewSet
from .components.publication.views import PublicationViewSet
from .components.commentaire.views import CommentaireViewSet
from .components.like.views import LikeViewSet
from .components.don.views import DonViewSet
from .components.participation_campagne.views import DemandeParticipationCampagneViewSet
from .components.participation_evenement.views import DemandeParticipationEvenementViewSet
from .components.demande_organisateur.views import DemandeOrganisateurViewSet
from .components.signalement.views import SignalementViewSet
from .components.recommandation.views import (
    RecommendationFeedbackView,
    RecommendationImpressionsView,
    RecommendationInterestsView,
    RecommendationsView,
)
from .components.participation_intelligente.views import (
    AttendanceDatasetStatusView,
    AttendanceDecisionCorrectionViewSet,
    EventAttendanceViewSet,
    QRValidationAttemptViewSet,
    VerifyParticipationQRView,
)
from .components.participation_intelligente.ml_views import (
    AttendancePredictionView,
    CapacityForecastView,
    QrMlAlertsView,
    QRBehaviorReviewView,
    QRObservationGroupsView,
    QRObservationGroupReviewView,
    SmartParticipationOverviewView,
)
from .components.participation_intelligente.demo_views import SyntheticDemoOverviewView
from .views_common import ConnexionView, health, register
