from api.components.utilisateur.models import Utilisateur, UtilisateurManager
from api.components.campagne.models import Campagne
from api.components.evenement.models import Evenement
from api.components.publication.models import Publication
from api.components.commentaire.models import Commentaire
from api.components.like.models import Like
from api.components.don.models import Don
from api.components.participation_campagne.models import DemandeParticipationCampagne
from api.components.participation_evenement.models import DemandeParticipationEvenement
from api.components.demande_organisateur.models import DemandeOrganisateur
from .signalement import Signalement
from api.components.recommandation.models import (
    RecommendationFeedback,
    RecommendationImpression,
    RecommendationInterest,
    RecommendationSession,
)
from api.components.participation_intelligente.models import (
    AttendanceDecision,
    AttendanceFeatureSnapshot,
    EventAttendanceClosure,
    EventRegistrationClosure,
    QRObservationGroup,
    QRObservationGroupReview,
    QRValidationAttempt,
    QRBehaviorReview,
)
