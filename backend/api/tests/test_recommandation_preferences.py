from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from api.components.recommandation.models import (
    RecommendationFeedback,
    RecommendationInterest,
    RecommendationSession,
)
from api.components.recommandation.algorithm import HybridFeatureBuilder
from api.models import Campagne, DemandeParticipationCampagne, Utilisateur
from api.components.provenance import DataProvenance
from api.components.recommandation.django_adapter import DjangoRecommendationAdapter


class RecommendationPreferencesApiTests(APITestCase):
    def setUp(self):
        self.citizen = Utilisateur.objects.create_user(
            email="interest-citizen@example.test", password="test", role="citoyen"
        )
        self.other = Utilisateur.objects.create_user(
            email="interest-other@example.test", password="test", role="citoyen"
        )
        self.organizer = Utilisateur.objects.create_user(
            email="interest-organizer@example.test", password="test", role="organisateur"
        )
        today = timezone.localdate()
        self.campaign = Campagne.objects.create(
            organisateur=self.organizer,
            titre="Jardin écologique",
            description="Action locale pour la nature et le climat",
            categorie="Environnement",
            date_debut=today,
            date_fin=today + timedelta(days=20),
            objectif_montant="1000.000",
            statut=Campagne.Statut.EN_COURS,
        )
        self.client.force_authenticate(self.citizen)

    def test_preferences_are_private_persistent_and_editable(self):
        response = self.client.put(
            "/api/recommandations/interests/",
            {"interests": ["environnement", "culture"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data["selected"]), {"environnement", "culture"})
        self.assertEqual(
            set(RecommendationInterest.objects.filter(user=self.citizen).values_list("key", flat=True)),
            {"environnement", "culture"},
        )
        self.assertEqual(self.client.get("/api/recommandations/interests/").data["selected"], ["culture", "environnement"])

        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get("/api/recommandations/interests/").data["selected"], [])
        self.client.force_authenticate(self.citizen)
        self.client.put("/api/recommandations/interests/", {"interests": ["sport"]}, format="json")
        self.assertEqual(list(RecommendationInterest.objects.filter(user=self.citizen).values_list("key", flat=True)), ["sport"])

    def test_non_citizens_cannot_manage_interests_or_feedback(self):
        self.client.force_authenticate(self.organizer)
        self.assertEqual(self.client.get("/api/recommandations/interests/").status_code, 403)
        self.assertEqual(self.client.put("/api/recommandations/interests/", {"interests": []}, format="json").status_code, 403)

    def test_invalid_interest_key_is_rejected(self):
        response = self.client.put("/api/recommandations/interests/", {"interests": ["unknown-key"]}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_declared_interest_changes_dashboard_recommendation_order_and_explains_it(self):
        response = self.client.put(
            "/api/recommandations/interests/", {"interests": ["environnement"]}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.get("/api/recommandations/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["mode"], "preferences")
        self.assertIn("n’est pas un modèle ML validé", response.data["message"])
        self.assertIn("correspond à vos centres d’intérêt", response.data["results"][0]["explanation"])
        session = RecommendationSession.objects.get(pk=response.data["session_id"])
        self.assertIn(f"campagne:{self.campaign.pk}", session.candidate_ids)

    def test_feedback_is_scoped_to_its_citizen_and_excludes_item_next_time(self):
        session = RecommendationSession.objects.create(
            user=self.citizen,
            source=RecommendationSession.Source.GENERAL,
            candidate_ids=[f"campagne:{self.campaign.pk}"],
        )
        response = self.client.post(
            "/api/recommandations/feedback/",
            {"session_id": str(session.pk), "type": "campagne", "id": self.campaign.pk, "value": "hidden"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(RecommendationFeedback.objects.filter(user=self.citizen, campaign=self.campaign, value="hidden").exists())
        response = self.client.get("/api/recommandations/")
        self.assertNotIn(f"campagne:{self.campaign.pk}", {f"{item['type']}:{item['id']}" for item in response.data["results"]})

    def test_impression_remains_neutral_and_is_not_feedback(self):
        session = RecommendationSession.objects.create(
            user=self.citizen,
            source=RecommendationSession.Source.GENERAL,
            candidate_ids=[f"campagne:{self.campaign.pk}"],
        )
        self.client.post(
            "/api/recommandations/impressions/",
            {"session_id": str(session.pk), "items": [{"type": "campagne", "id": self.campaign.pk, "position": 1}]},
            format="json",
        )
        self.assertFalse(RecommendationFeedback.objects.exists())

    def test_unknown_origin_is_not_admitted_to_real_interaction_stream(self):
        request = DemandeParticipationCampagne.objects.create(
            utilisateur=self.citizen,
            campagne=self.campaign,
            statut=DemandeParticipationCampagne.Statut.ACCEPTEE,
        )
        self.assertEqual(request.data_provenance, DataProvenance.UNKNOWN)
        self.assertEqual(DjangoRecommendationAdapter().load_positive_interactions(), [])

    def test_declared_interest_changes_existing_hybrid_feature(self):
        item = {
            "id": "campagne:topic",
            "type_objet": "campagne",
            "titre": "Action environnementale",
            "description": "Préserver la nature et le climat",
            "theme": "environnement",
            "ville": "tunis",
            "periode": "hiver",
        }
        builder = HybridFeatureBuilder(as_of=timezone.now()).fit([item], [])
        before = builder.feature_vector("citoyen", item["id"])
        builder.set_user_interests("citoyen", ["environnement", "ecologie"])
        after = builder.feature_vector("citoyen", item["id"])
        self.assertEqual(before[1], 0.5)
        self.assertEqual(after[1], 1.0)

    def test_demo_interest_keeps_demo_provenance(self):
        demo = Utilisateur.objects.create_demo_user(
            email="interest-demo@example.test", password="test", role="citoyen"
        )
        row = RecommendationInterest.objects.create(user=demo, key="culture")
        self.assertEqual(row.data_provenance, DataProvenance.DEMO)
