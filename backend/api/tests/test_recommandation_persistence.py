import contextlib
import io
import json
import tempfile
from pathlib import Path
from unittest import mock

import numpy as np
from django.test import SimpleTestCase

from api.components.recommandation.algorithm import (
    HybridFeatureBuilder,
    HybridRecommender,
    PairwiseRanker,
    TfidfTextEncoder,
)
from api.components.recommandation.dataset import generate_synthetic_dataset
from api.components.recommandation.model_persistence import (
    ModelProvenance,
    create_model_artifact,
    load_model_artifact,
    save_model_artifact,
)
from api.components.recommandation.training import (
    train_and_display,
    train_synthetic_model,
)


def _items():
    return [
        {
            "id": "campagne:1",
            "type_objet": "campagne",
            "titre": "Ateliers de jardinage",
            "description": "Biodiversite et espaces verts",
            "theme": "environnement",
            "ville": "tunis",
            "periode": "printemps",
        },
        {
            "id": "evenement:1",
            "type_objet": "evenement",
            "titre": "Collecte alimentaire",
            "description": "Repas partages solidaires",
            "theme": "alimentation",
            "ville": "sfax",
            "periode": "ete",
        },
    ]


def _interactions():
    return [
        {
            "utilisateur_id": "user-1",
            "objet_id": "campagne:1",
            "date_interaction": "2027-03-01T10:00:00+00:00",
            "label": 1,
            "force_signal": "demande_positive",
        }
    ]


def _recommender():
    return HybridRecommender(epochs=5).fit(
        _items(),
        _interactions(),
        [
            {
                "utilisateur_id": "user-1",
                "objet_positif_id": "campagne:1",
                "objet_negatif_id": "evenement:1",
                "date_cible": "2027-03-02T10:00:00+00:00",
            }
        ],
    )


class ModelPersistenceTests(SimpleTestCase):
    def test_tfidf_state_roundtrip_preserves_vocabulaire_idf_and_transform(self):
        encoder = TfidfTextEncoder().fit(
            ["Ateliers de jardinage", "Biodiversite locale"]
        )
        restored = TfidfTextEncoder.from_state(encoder.to_state())

        self.assertEqual(restored.vocabulary_, encoder.vocabulary_)
        np.testing.assert_array_equal(restored.idf_, encoder.idf_)
        np.testing.assert_array_equal(
            restored.transform(["Ateliers et biodiversite"]),
            encoder.transform(["Ateliers et biodiversite"]),
        )

    def test_ranker_state_roundtrip_preserves_scores(self):
        ranker = PairwiseRanker(epochs=3).fit(
            np.asarray([[1.0, -0.5], [0.2, 0.8]])
        )
        restored = PairwiseRanker.from_state(ranker.to_state())
        features = np.asarray([[0.5, 0.25], [-0.1, 0.8]])

        np.testing.assert_array_equal(
            restored.predict_scores(features),
            ranker.predict_scores(features),
        )

    def test_artifact_roundtrip_restaure_les_scores_sans_refit_tfidf(self):
        recommender = _recommender()
        builder = recommender.feature_builder
        encoder = builder.text_encoder
        feature_user = builder.feature_vector("user-1", "evenement:1")
        score = recommender.score_user_item("user-1", "evenement:1")
        artifact = create_model_artifact(
            builder,
            recommender.model,
            provenance=ModelProvenance.experimental(),
        )

        with (
            tempfile.TemporaryDirectory() as dossier,
            mock.patch.object(
                TfidfTextEncoder,
                "fit",
                side_effect=AssertionError("L'encodeur ne doit pas être réajusté"),
            ),
            mock.patch.object(
                TfidfTextEncoder,
                "fit_transform",
                side_effect=AssertionError("L'encodeur ne doit pas être réajusté"),
            ),
        ):
            chemin = Path(dossier) / "recommender.json"
            save_model_artifact(artifact, chemin)
            restored = load_model_artifact(
                chemin,
                items=_items(),
                positive_interactions=_interactions(),
            )

        self.assertEqual(
            restored.artifact_provenance_["origin"],
            "experimental",
        )
        self.assertTrue(restored.artifact_signature_valid_)
        self.assertEqual(
            restored.feature_builder.text_encoder.vocabulary_,
            encoder.vocabulary_,
        )
        np.testing.assert_array_equal(
            restored.feature_builder.text_encoder.idf_,
            encoder.idf_,
        )
        np.testing.assert_array_equal(
            restored.feature_builder.feature_vector("user-1", "evenement:1"),
            feature_user,
        )
        self.assertEqual(
            restored.score_user_item("user-1", "evenement:1"),
            score,
        )

    def test_artefact_ne_persiste_aucune_interaction_ni_cle_utilisateur(self):
        recommender = _recommender()
        artifact = create_model_artifact(
            recommender.feature_builder,
            recommender.model,
            provenance=ModelProvenance.experimental(),
        )

        self.assertNotIn("interactions", artifact)
        self.assertNotIn("items", artifact)
        self.assertNotIn("user-1", repr(artifact))

    def test_artifact_refuse_les_features_ou_poids_invalides(self):
        recommender = _recommender()
        artifact = create_model_artifact(
            recommender.feature_builder,
            recommender.model,
            provenance=ModelProvenance.experimental(),
        )

        artifact["feature_names"] = ["feature-inconnue"]
        with self.assertRaisesRegex(ValueError, "caractéristiques"):
            HybridRecommender.from_artifact(
                artifact,
                items=_items(),
                positive_interactions=_interactions(),
            )

        artifact = create_model_artifact(
            recommender.feature_builder,
            recommender.model,
            provenance=ModelProvenance.experimental(),
        )
        artifact["ranker"]["weights"][0] = float("nan")
        with self.assertRaisesRegex(ValueError, "état de l'artefact"):
            HybridRecommender.from_artifact(
                artifact,
                items=_items(),
                positive_interactions=_interactions(),
            )

    def test_fit_with_encoder_ne_modifie_pas_le_builder_si_interaction_invalide(self):
        builder = HybridFeatureBuilder().fit(_items(), [])
        ancienne_map = builder.items_
        ancien_encodeur = builder.text_encoder
        encodeur_restaure = TfidfTextEncoder.from_state(
            ancien_encodeur.to_state()
        )

        with self.assertRaisesRegex(ValueError, "introuvable"):
            builder.fit_with_encoder(
                _items(),
                [
                    {
                        "utilisateur_id": "user-1",
                        "objet_id": "inconnu",
                        "date_interaction": "2027-03-01T10:00:00Z",
                    }
                ],
                encodeur_restaure,
            )

        self.assertIs(builder.items_, ancienne_map)
        self.assertIs(builder.text_encoder, ancien_encodeur)

    def test_entrainement_synthetique_exporte_un_artifact_rechargeable(self):
        result = train_synthetic_model(seed=42, epochs=2)
        artifact = result["model_artifact"]
        dataset = generate_synthetic_dataset(seed=42)
        dataset_items = dataset["campagnes"] + dataset["evenements"]

        self.assertEqual(artifact["provenance"]["origin"], "synthetic")
        self.assertEqual(
            artifact["feature_names"],
            result["feature_names"],
        )
        self.assertNotIn("interactions", artifact)
        with tempfile.TemporaryDirectory() as dossier:
            path = Path(dossier) / "synthetic-model.json"
            save_model_artifact(artifact, path)
            self.assertTrue(path.is_file())
            restored = load_model_artifact(
                path,
                items=dataset_items,
                positive_interactions=dataset["interactions_positives"],
            )
        self.assertEqual(restored.artifact_provenance_["origin"], "synthetic")
        self.assertTrue(restored.artifact_signature_valid_)
        self.assertEqual(
            restored.feature_builder.text_encoder.vocabulary_,
            {
                token: index
                for token, index in artifact["feature_builder"]["text_encoder"][
                    "vocabulary"
                ].items()
            },
        )

    def test_provenance_reelle_ne_peut_pas_etre_creee_par_un_libelle(self):
        recommender = _recommender()

        with self.assertRaisesRegex(ValueError, "pipeline d'entraînement Django"):
            ModelProvenance(
                origin="django",
                stage="validated",
                dataset_fingerprint="fingerprint",
                training_cutoff="2027-03-01T00:00:00+00:00",
                training_run_id="run-1",
            )
        with self.assertRaises(TypeError):
            create_model_artifact(
                recommender.feature_builder,
                recommender.model,
                source="real",
            )

    def test_artefact_modifie_apres_signature_est_refuse(self):
        recommender = _recommender()
        artifact = create_model_artifact(
            recommender.feature_builder,
            recommender.model,
            provenance=ModelProvenance.experimental(),
        )
        artifact["provenance"]["origin"] = "django"

        with tempfile.TemporaryDirectory() as dossier:
            path = Path(dossier) / "tampered.json"
            path.write_text(json.dumps(artifact), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "signature"):
                load_model_artifact(
                    path,
                    items=_items(),
                    positive_interactions=_interactions(),
                )

    def test_ancien_artefact_marque_real_est_downgrade_en_experimental(self):
        recommender = _recommender()
        legacy = create_model_artifact(
            recommender.feature_builder,
            recommender.model,
            provenance=ModelProvenance.experimental(),
        )
        legacy.pop("integrity_signature")
        legacy.pop("provenance")
        legacy["artifact_version"] = 1
        legacy["source"] = "real"

        with tempfile.TemporaryDirectory() as dossier:
            path = Path(dossier) / "legacy.json"
            path.write_text(json.dumps(legacy), encoding="utf-8")
            restored = load_model_artifact(
                path,
                items=_items(),
                positive_interactions=_interactions(),
            )

        self.assertEqual(
            restored.artifact_provenance_["origin"],
            "experimental",
        )
        self.assertFalse(restored.artifact_signature_valid_)

    def test_train_and_display_exporte_separement_rapport_et_artifact_chargeable(self):
        with tempfile.TemporaryDirectory() as dossier:
            report_path = Path(dossier) / "training-report.json"
            artifact_path = Path(dossier) / "recommender.json"
            with contextlib.redirect_stdout(io.StringIO()):
                result = train_and_display(
                    seed=42,
                    epochs=2,
                    output_path=report_path,
                    artifact_output_path=artifact_path,
                )

            report = json.loads(report_path.read_text(encoding="utf-8"))
            dataset = generate_synthetic_dataset(seed=42)
            items = dataset["campagnes"] + dataset["evenements"]
            interactions = dataset["interactions_positives"]
            restored = load_model_artifact(
                artifact_path,
                items=items,
                positive_interactions=interactions,
            )
            expected = HybridRecommender.from_artifact(
                result["model_artifact"],
                items=items,
                positive_interactions=interactions,
            )
            saved_artifact = json.loads(artifact_path.read_text(encoding="utf-8"))

        user_id = interactions[0]["utilisateur_id"]
        item_id = interactions[0]["objet_id"]
        self.assertIn("metrics", report)
        self.assertIn("model_artifact", report)
        self.assertIn("provenance", saved_artifact)
        self.assertEqual(
            restored.score_user_item(user_id, item_id),
            expected.score_user_item(user_id, item_id),
        )

    def test_train_and_display_refuse_le_meme_chemin_pour_rapport_et_artifact(self):
        with tempfile.TemporaryDirectory() as dossier:
            path = Path(dossier) / "same.json"
            with self.assertRaisesRegex(ValueError, "deux fichiers distincts"):
                train_and_display(
                    output_path=path,
                    artifact_output_path=path,
                    epochs=1,
                )
