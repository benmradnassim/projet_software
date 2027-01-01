from datetime import date, datetime, time, timezone
from unittest import mock

from django.test import SimpleTestCase

from api.components.recommandation.dataset import generate_synthetic_dataset
from api.components.recommandation.training import (
    _CATEGORIES_VALIDATION,
    _categorie_paire_validation,
    _resumer_marges_pairwise,
    _separer_paires_globalement,
    train_synthetic_model,
)


def paire(user_id, positive_id, negative_id, target):
    return {
        "utilisateur_id": user_id,
        "objet_positif_id": positive_id,
        "objet_negatif_id": negative_id,
        "date_cible": target,
        "source": "synthetic",
    }


class GlobalTemporalSplitTests(SimpleTestCase):
    def test_cutoff_global_ne_separe_pas_les_horodatages_identiques(self):
        paires = [
            paire("u1", "p1", "n1", "2027-01-01T10:00:00+00:00"),
            paire("u2", "p2", "n2", "2027-01-01T10:00:00Z"),
            paire("u1", "p3", "n3", "2027-01-02T10:00:00+00:00"),
            paire("u3", "p4", "n4", "2027-01-03T10:00:00+00:00"),
        ]

        entrainement, validation, cutoff = _separer_paires_globalement(
            paires,
            validation_fraction=0.5,
            cutoff="2027-01-01T10:00:00Z",
        )

        self.assertEqual(len(entrainement), 2)
        self.assertEqual(len(validation), 2)
        self.assertEqual(cutoff, datetime(2027, 1, 1, 10, tzinfo=timezone.utc))
        self.assertTrue(
            all(
                datetime.fromisoformat(item["date_cible"]) <= cutoff
                for item in entrainement
            )
        )
        self.assertTrue(
            all(
                datetime.fromisoformat(item["date_cible"]) > cutoff
                for item in validation
            )
        )
        self.assertEqual(len(entrainement) + len(validation), len(paires))

    def test_cutoff_derive_globalement_et_reste_reproductible(self):
        paires = [
            paire("u1", "p1", "n1", "2027-01-01T00:00:00+00:00"),
            paire("u2", "p2", "n2", "2027-01-02T00:00:00+00:00"),
            paire("u1", "p3", "n3", "2027-01-03T00:00:00+00:00"),
            paire("u2", "p4", "n4", "2027-01-04T00:00:00+00:00"),
        ]

        premiere = _separer_paires_globalement(paires, 0.5)
        seconde = _separer_paires_globalement(paires, 0.5)

        self.assertEqual(premiere, seconde)
        entrainement, validation, _ = premiere
        self.assertEqual(
            [item["objet_positif_id"] for item in entrainement],
            ["p1", "p2"],
        )
        self.assertEqual(
            [item["objet_positif_id"] for item in validation],
            ["p3", "p4"],
        )

    def test_cutoff_sans_validation_conserve_une_validation_vide(self):
        paires = [
            paire("u1", "p1", "n1", "2027-01-01T00:00:00+00:00"),
            paire("u2", "p2", "n2", "2027-01-02T00:00:00+00:00"),
        ]

        entrainement, validation, _ = _separer_paires_globalement(
            paires,
            validation_fraction=0.5,
            cutoff="2027-02-01T00:00:00+00:00",
        )

        self.assertEqual(len(entrainement), 2)
        self.assertEqual(validation, [])

    def test_cutoff_sans_paire_entrainement_est_refuse(self):
        with self.assertRaisesRegex(ValueError, "aucune paire d'entraînement"):
            _separer_paires_globalement(
                [paire("u1", "p1", "n1", "2027-01-01T00:00:00+00:00")],
                validation_fraction=0.5,
                cutoff="2026-12-31T23:59:59+00:00",
            )

    def test_une_seule_date_distincte_ne_peut_pas_etre_scindee(self):
        paires = [
            paire("u1", "p1", "n1", "2027-01-01T10:00:00+00:00"),
            paire("u2", "p2", "n2", "2027-01-01T10:00:00Z"),
        ]

        with self.assertRaisesRegex(ValueError, "deux dates cibles distinctes"):
            _separer_paires_globalement(paires, validation_fraction=0.5)


class ValidationCategoryTests(SimpleTestCase):
    def test_paires_reparties_dans_les_quatre_categories(self):
        objets_connus = {"p_connu", "n_connu"}
        paires = {
            "known_known": paire("u1", "p_connu", "n_connu", "2027-02-01T00:00:00Z"),
            "known_new": paire("u1", "p_connu", "n_nouveau", "2027-02-01T00:00:00Z"),
            "new_known": paire("u2", "p_nouveau", "n_connu", "2027-02-01T00:00:00Z"),
            "new_new": paire("u2", "p_nouveau", "n_nouveau", "2027-02-01T00:00:00Z"),
        }

        categories = {
            _categorie_paire_validation(item, objets_connus)
            for item in paires.values()
        }

        self.assertEqual(categories, set(_CATEGORIES_VALIDATION))

    def test_categorie_vide_est_non_evaluable_sans_exactitude_artificielle(self):
        resultats = _resumer_marges_pairwise([], minimum_paires=10)

        self.assertEqual(resultats["pair_count"], 0)
        self.assertEqual(resultats["correct_predictions"], 0)
        self.assertIsNone(resultats["pairwise_accuracy"])
        self.assertTrue(resultats["insufficient_sample"])
        self.assertFalse(resultats["evaluable"])

    def test_categorie_non_vide_signale_un_echantillon_insuffisant(self):
        resultats = _resumer_marges_pairwise([1.0, -1.0, 0.0], minimum_paires=10)

        self.assertEqual(resultats["pair_count"], 3)
        self.assertEqual(resultats["correct_predictions"], 1)
        self.assertEqual(resultats["tie_count"], 1)
        self.assertAlmostEqual(resultats["pairwise_accuracy"], 0.5)
        self.assertTrue(resultats["insufficient_sample"])
        self.assertTrue(resultats["evaluable"])


class SyntheticDatasetTemporalTests(SimpleTestCase):
    def test_seed42_genere_des_dates_utc_et_quatre_fenetres_utilisables(self):
        dataset = generate_synthetic_dataset(seed=42)
        objets = dataset["campagnes"] + dataset["evenements"]

        for objet in objets:
            publication = datetime.fromisoformat(objet["date_publication"])
            self.assertIsNotNone(publication.tzinfo)
            self.assertEqual(publication.utcoffset().total_seconds(), 0)
            if objet["type_objet"] == "campagne":
                fin_validite = datetime.combine(
                    date.fromisoformat(objet["date_fin"]),
                    time.max,
                    tzinfo=timezone.utc,
                )
            else:
                fin_validite = datetime.fromisoformat(objet["date_evenement"])
            self.assertLessEqual(publication, fin_validite)

        self.assertEqual(
            [fenetre["paires_generees"] for fenetre in dataset["metadata"]["couverture_temporelle"]],
            [9, 9, 9, 9],
        )

    def test_paires_synthetiques_sont_disponibles_et_latentiellement_ordonnees(self):
        dataset = generate_synthetic_dataset(seed=42)
        objets = {
            str(objet["id"]): objet
            for objet in dataset["campagnes"] + dataset["evenements"]
        }

        for pair in dataset["paires_apprentissage"]:
            date_cible = datetime.fromisoformat(pair["date_cible"])
            utilisateur_id = pair["utilisateur_id"]
            utilites = dataset["verite_terrain"]["utilites_latentes"][utilisateur_id]
            self.assertGreater(
                utilites[pair["objet_positif_id"]],
                utilites[pair["objet_negatif_id"]],
            )
            for objet_id in (
                pair["objet_positif_id"],
                pair["objet_negatif_id"],
            ):
                objet = objets[objet_id]
                publication = datetime.fromisoformat(objet["date_publication"])
                self.assertLessEqual(publication, date_cible)
                self.assertIn(
                    (objet["type_objet"], objet["statut"]),
                    {("campagne", "en_cours"), ("evenement", "planifie")},
                )
                if objet["type_objet"] == "campagne":
                    fin_validite = datetime.combine(
                        date.fromisoformat(objet["date_fin"]),
                        time.max,
                        tzinfo=timezone.utc,
                    )
                else:
                    fin_validite = datetime.fromisoformat(
                        objet["date_evenement"]
                    )
                self.assertLessEqual(date_cible, fin_validite)

    def test_dataset_reproductible_et_caracteristiques_sans_verite_terrain(self):
        premier = generate_synthetic_dataset(seed=42)
        second = generate_synthetic_dataset(seed=42)

        self.assertEqual(premier, second)
        for objet in premier["caracteristiques_objets"]:
            self.assertNotIn("verite_terrain", objet)
            self.assertNotIn("preferences_latentes", objet)
            self.assertNotIn("utilites_latentes", objet)


class SyntheticTrainingIntegrationTests(SimpleTestCase):
    def test_catalogue_cutoff_et_categories_conservent_toutes_les_paires(self):
        result = train_synthetic_model(seed=42, epochs=2)
        dataset = generate_synthetic_dataset(seed=42)
        cutoff = datetime.fromisoformat(result["split"]["cutoff"])
        nombre_objets_publies = sum(
            datetime.fromisoformat(objet["date_publication"]) <= cutoff
            for objet in dataset["campagnes"] + dataset["evenements"]
        )
        categories = result["metrics"]["validation_by_category"]

        self.assertEqual(result["training_parameters"]["split_strategy"], "global_temporal_cutoff")
        self.assertEqual(result["split"]["training_object_count"], nombre_objets_publies)
        self.assertEqual(result["metrics"]["training_pair_count"], 27)
        self.assertEqual(result["metrics"]["validation_pair_count"], 9)
        self.assertEqual(result["split"]["validation_pair_count_skipped_unseen_objects"], 0)
        self.assertEqual(
            sum(values["pair_count"] for values in categories.values()),
            result["metrics"]["validation_pair_count"],
        )
        self.assertEqual(
            [categories[name]["pair_count"] for name in _CATEGORIES_VALIDATION],
            [0, 3, 6, 0],
        )
        self.assertIsNone(categories["known_known"]["pairwise_accuracy"])
        self.assertIsNone(categories["new_new"]["pairwise_accuracy"])
        self.assertTrue(
            all(values["insufficient_sample"] for values in categories.values())
        )

    def test_cutoff_configurable_et_toutes_les_paires_sont_comptabilisees(self):
        result = train_synthetic_model(
            seed=42,
            epochs=2,
            cutoff="2027-05-01T19:57:00Z",
        )
        categories = result["metrics"]["validation_by_category"]

        self.assertEqual(result["metrics"]["training_pair_count"], 18)
        self.assertEqual(result["metrics"]["validation_pair_count"], 18)
        self.assertEqual(
            [categories[name]["pair_count"] for name in _CATEGORIES_VALIDATION],
            [9, 3, 6, 0],
        )
        self.assertEqual(
            sum(values["pair_count"] for values in categories.values()),
            18,
        )

    def test_entrainement_reproductible_avec_la_meme_seed(self):
        premiere = train_synthetic_model(seed=42, epochs=2)
        seconde = train_synthetic_model(seed=42, epochs=2)

        self.assertEqual(premiere["split"], seconde["split"])
        self.assertEqual(premiere["weights"], seconde["weights"])
        self.assertEqual(premiere["metrics"], seconde["metrics"])

    @mock.patch(
        "api.components.recommandation.training.generate_synthetic_dataset"
    )
    def test_horodatages_incorrects_dans_les_paires_sont_refuses(self, generator):
        dataset = generate_synthetic_dataset(seed=42)
        dataset["paires_apprentissage"][0]["date_cible"] = "date-invalide"
        generator.return_value = dataset

        with self.assertRaisesRegex(ValueError, "date_cible"):
            train_synthetic_model(seed=42, epochs=1)
