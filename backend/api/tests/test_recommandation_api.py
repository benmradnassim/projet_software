import tempfile
from datetime import datetime, time, timedelta, timezone as datetime_timezone
from pathlib import Path

from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from api.components.recommandation.model_persistence import save_model_artifact
from api.components.recommandation.training import train_synthetic_model
from api.models import Campagne, Evenement, Utilisateur


class RecommendationApiTests(APITestCase):
    def setUp(self):
        self.citizen = Utilisateur.objects.create_user(
            email="citizen-recommendations@example.test",
            password="test-password",
            role=Utilisateur.Role.CITOYEN,
        )
        self.organizer = Utilisateur.objects.create_user(
            email="organizer-recommendations@example.test",
            password="test-password",
            role=Utilisateur.Role.ORGANISATEUR,
        )
        today = timezone.localdate()
        self.campaign = Campagne.objects.create(
            organisateur=self.organizer,
            titre="Campagne ouverte",
            description="Soutien local",
            categorie="Environnement",
            date_debut=today,
            date_fin=today + timedelta(days=20),
            objectif_montant="1000.000",
            statut=Campagne.Statut.EN_COURS,
        )
        self.event = Evenement.objects.create(
            organisateur=self.organizer,
            titre="Événement prochain",
            description="Action citoyenne",
            date_evenement=datetime.combine(
                today + timedelta(days=3),
                time(10),
                tzinfo=datetime_timezone.utc,
            ),
            lieu="Salle municipale",
            ville="Tunis",
            capacite=8,
            statut=Evenement.Statut.PLANIFIE,
        )
        self.client.force_authenticate(self.citizen)

    def test_absent_model_returns_honest_general_results_without_personal_data(self):
        with tempfile.TemporaryDirectory() as directory:
            missing_artifact = Path(directory) / "missing.json"
            with override_settings(RECOMMENDATION_MODEL_PATH=missing_artifact):
                response = self.client.get("/api/recommandations/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["mode"], "general")
        self.assertTrue(response.data["session_id"])
        self.assertFalse(response.data["personalized"])
        self.assertIn("non personnalisé", response.data["message"])
        results = response.data["results"]
        self.assertEqual(
            {f'{item["type"]}:{item["id"]}' for item in results},
            {f"campagne:{self.campaign.pk}", f"evenement:{self.event.pk}"},
        )
        self.assertTrue(all("score" not in item for item in results))
        self.assertTrue(
            all(
                not {"email", "telephone", "adresse", "date_naissance"} & item.keys()
                for item in results
            )
        )

    def test_non_citizens_cannot_read_personal_recommendations(self):
        self.client.force_authenticate(self.organizer)

        response = self.client.get("/api/recommandations/")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_anonymous_users_cannot_read_recommendations(self):
        self.client.force_authenticate(None)

        response = self.client.get("/api/recommandations/")

        self.assertIn(
            response.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_synthetic_artifact_never_enables_personalized_api_results(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact_path = Path(directory) / "synthetic.json"
            artifact = train_synthetic_model(seed=42, epochs=1)["model_artifact"]
            save_model_artifact(artifact, artifact_path)
            with override_settings(RECOMMENDATION_MODEL_PATH=artifact_path):
                response = self.client.get("/api/recommandations/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["mode"], "general")
        self.assertFalse(response.data["personalized"])
        self.assertIn("pas un modèle Django validé", response.data["message"])
        self.assertTrue(all("score" not in item for item in response.data["results"]))

    def test_limit_is_validated(self):
        response = self.client.get("/api/recommandations/?limit=0")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_artifact_is_reported_instead_of_silently_falling_back(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "invalid.json"
            artifact.write_text("{invalid", encoding="utf-8")
            with override_settings(RECOMMENDATION_MODEL_PATH=artifact):
                response = self.client.get("/api/recommandations/")

        self.assertEqual(
            response.status_code,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
        self.assertIn("invalide", response.data["detail"])
