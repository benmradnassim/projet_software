from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from api.models import Campagne, RecommendationImpression, RecommendationSession, Utilisateur


class RecommendationImpressionTests(APITestCase):
    def setUp(self):
        self.user = Utilisateur.objects.create_user(email="impressions@example.test", password="test-password", role=Utilisateur.Role.CITOYEN)
        self.other = Utilisateur.objects.create_user(email="other-impressions@example.test", password="test-password", role=Utilisateur.Role.CITOYEN)
        self.organizer = Utilisateur.objects.create_user(email="orga-impressions@example.test", password="test-password", role=Utilisateur.Role.ORGANISATEUR)
        today = timezone.localdate()
        self.campaign = Campagne.objects.create(organisateur=self.organizer, titre="Ouverte", description="", categorie="Solidarité", date_debut=today, date_fin=today + timedelta(days=5), objectif_montant="100.000", statut=Campagne.Statut.EN_COURS)
        self.client.force_authenticate(self.user)

    def _session(self):
        return RecommendationSession.objects.create(user=self.user, source=RecommendationSession.Source.GENERAL, candidate_ids=[f"campagne:{self.campaign.pk}"])

    def test_grouped_impression_is_owned_validated_and_idempotent(self):
        session = self._session()
        payload = {"session_id": str(session.pk), "items": [{"type": "campagne", "id": self.campaign.pk, "position": 1}]}
        first = self.client.post("/api/recommandations/impressions/", payload, format="json")
        second = self.client.post("/api/recommandations/impressions/", payload, format="json")
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.data)
        self.assertEqual(first.data["created"], 1)
        self.assertEqual(second.data["created"], 0)
        impression = RecommendationImpression.objects.get()
        self.assertEqual(impression.user, self.user)
        self.assertEqual(impression.position, 1)
        self.assertEqual(first.data["source"], "general")

    def test_user_cannot_submit_another_users_session(self):
        session = self._session()
        self.client.force_authenticate(self.other)
        response = self.client.post("/api/recommandations/impressions/", {"session_id": str(session.pk), "items": [{"type": "campagne", "id": self.campaign.pk, "position": 1}]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_anonymous_user_is_rejected(self):
        self.client.force_authenticate(None)
        response = self.client.post("/api/recommandations/impressions/", {"session_id": str(self._session().pk), "items": [{"type": "campagne", "id": self.campaign.pk, "position": 1}]}, format="json")
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_item_not_in_server_issued_session_is_rejected(self):
        session = RecommendationSession.objects.create(user=self.user, source="general", candidate_ids=[])
        response = self.client.post("/api/recommandations/impressions/", {"session_id": str(session.pk), "items": [{"type": "campagne", "id": self.campaign.pk, "position": 1}]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(RecommendationImpression.objects.exists())

