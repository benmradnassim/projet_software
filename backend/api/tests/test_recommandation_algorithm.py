from unittest import mock

import numpy as np
from django.test import SimpleTestCase

from api.components.recommandation.algorithm import HybridFeatureBuilder


def objet_campagne(objet_id="campagne-1", **extra):
    objet = {
        "id": objet_id,
        "type_objet": "campagne",
        "titre": "Atelier de jardinage",
        "description": "Decouverte de la biodiversite locale",
        "theme": "environnement",
        "ville": "ville_01",
        "periode": "printemps",
    }
    objet.update(extra)
    return objet


def objet_evenement(objet_id="evenement-1", **extra):
    objet = {
        "id": objet_id,
        "type_objet": "evenement",
        "titre": "Rencontre autour des livres",
        "description": "Echange fictif sur les ressources educatives",
        "theme": "education",
        "ville": "ville_02",
        "periode": "ete",
    }
    objet.update(extra)
    return objet


def interaction(objet_id="campagne-1", **extra):
    ligne = {
        "utilisateur_id": "utilisateur-synthetique",
        "objet_id": objet_id,
        "date_interaction": "2027-01-02T10:00:00+00:00",
        "label": 1,
        "force_signal": "demande_positive",
    }
    ligne.update(extra)
    return ligne


class HybridFeatureBuilderTests(SimpleTestCase):
    def test_fit_normalise_campagnes_et_evenements_sur_les_champs_autorises(self):
        campagne = objet_campagne(email="non-utilise@example.invalid")
        evenement = objet_evenement(telephone="00000000")

        builder = HybridFeatureBuilder().fit([campagne, evenement], [])

        self.assertEqual(
            builder.items_["campagne-1"],
            {
                "id": "campagne-1",
                "type_objet": "campagne",
                "titre": campagne["titre"],
                "description": campagne["description"],
                "theme": "environnement",
                "ville": "ville_01",
                "periode": "printemps",
            },
        )
        self.assertEqual(
            builder.items_["evenement-1"],
            {
                "id": "evenement-1",
                "type_objet": "evenement",
                "titre": evenement["titre"],
                "description": evenement["description"],
                "theme": "education",
                "ville": "ville_02",
                "periode": "ete",
            },
        )

    def test_fit_refuse_les_identifiants_dupliques_et_les_types_invalides(self):
        builder = HybridFeatureBuilder()

        with self.assertRaisesRegex(ValueError, "dupliqué"):
            builder.fit(
                [objet_campagne(), objet_evenement("campagne-1")],
                [],
            )
        with self.assertRaisesRegex(ValueError, "type"):
            builder.fit([objet_campagne(type_objet="publication")], [])

        self.assertFalse(builder.is_fitted_)
        self.assertEqual(builder.items_, {})
        self.assertEqual(builder.item_vectors_, {})

    def test_fit_refuse_la_verite_terrain_dans_objets_et_interactions(self):
        builder = HybridFeatureBuilder()

        with self.assertRaisesRegex(ValueError, "verite_terrain"):
            builder.fit(
                [objet_campagne(verite_terrain={})],
                [],
            )
        with self.assertRaisesRegex(ValueError, "preferences_latentes"):
            builder.fit(
                [objet_campagne()],
                [interaction(preferences_latentes={})],
            )

        self.assertFalse(builder.is_fitted_)

    def test_fit_construit_les_vecteurs_et_indexes_attendus(self):
        builder = HybridFeatureBuilder().fit(
            [objet_campagne(), objet_evenement()],
            [interaction()],
        )

        self.assertTrue(builder.is_fitted_)
        self.assertEqual(set(builder.items_), {"campagne-1", "evenement-1"})
        self.assertEqual(
            builder.interactions_by_pair_.keys(),
            {("utilisateur-synthetique", "campagne-1")},
        )
        self.assertIn("utilisateur-synthetique", builder.interactions_by_user_)
        self.assertEqual(
            set(builder.item_vectors_),
            {"campagne-1", "evenement-1"},
        )
        self.assertEqual(
            builder.FEATURE_NAMES,
            (
                "similarite_textuelle",
                "correspondance_theme",
                "correspondance_ville",
                "correspondance_periode",
                "affinite_type_objet",
                "signal_collaboratif",
            ),
        )
        for vector in builder.item_vectors_.values():
            self.assertEqual(vector.shape, (len(builder.text_encoder.vocabulary_),))
            self.assertTrue(np.all(np.isfinite(vector)))
            self.assertAlmostEqual(float(np.linalg.norm(vector)), 1.0)

        features = builder.feature_vector(
            "utilisateur-synthetique",
            "evenement-1",
            as_of="2027-01-03T00:00:00+00:00",
        )
        self.assertEqual(features.shape, (len(builder.FEATURE_NAMES),))
        self.assertEqual(len(builder.FEATURE_NAMES), 6)
        self.assertTrue(np.all(np.isfinite(features)))

    def test_fit_reentraine_un_builder_deja_ajuste(self):
        builder = HybridFeatureBuilder().fit(
            [objet_campagne()],
            [interaction()],
        )
        ancien_encodeur = builder.text_encoder

        builder.fit(
            [objet_evenement("nouvel-evenement")],
            [
                interaction(
                    "nouvel-evenement",
                    utilisateur_id="autre-utilisateur",
                )
            ],
        )

        self.assertTrue(builder.is_fitted_)
        self.assertIsNot(builder.text_encoder, ancien_encodeur)
        self.assertEqual(set(builder.items_), {"nouvel-evenement"})
        self.assertEqual(set(builder.item_vectors_), {"nouvel-evenement"})
        self.assertEqual(
            set(builder.interactions_by_pair_),
            {("autre-utilisateur", "nouvel-evenement")},
        )
        self.assertNotIn("utilisateur-synthetique", builder.interactions_by_user_)

    def test_fit_initial_en_echec_ne_publie_aucun_etat_partiel(self):
        builder = HybridFeatureBuilder()
        encoder_initial = builder.text_encoder
        items_initiaux = builder.items_
        vecteurs_initiaux = builder.item_vectors_

        with self.assertRaisesRegex(ValueError, "introuvable"):
            builder.fit(
                [objet_campagne()],
                [interaction("objet-inconnu")],
            )

        self.assertFalse(builder.is_fitted_)
        self.assertIs(builder.text_encoder, encoder_initial)
        self.assertIs(builder.items_, items_initiaux)
        self.assertIs(builder.item_vectors_, vecteurs_initiaux)
        self.assertEqual(builder.text_encoder.vocabulary_, {})

    def test_echec_du_refit_preserve_integralement_ancien_etat(self):
        builder = HybridFeatureBuilder().fit(
            [objet_campagne(), objet_evenement()],
            [interaction()],
        )
        ancien_encodeur = builder.text_encoder
        anciens_items = builder.items_
        anciens_vecteurs = builder.item_vectors_
        anciennes_interactions = builder.interactions_
        ancien_index_utilisateur = builder.interactions_by_user_
        ancien_index_objet = builder.interactions_by_pair_
        ancienne_reference = builder.reference_datetime_
        ancien_vocabulaire = dict(ancien_encodeur.vocabulary_)
        anciens_idf = ancien_encodeur.idf_.copy()
        vecteurs_copies = {
            objet_id: vecteur.copy()
            for objet_id, vecteur in anciens_vecteurs.items()
        }

        with self.assertRaisesRegex(ValueError, "introuvable"):
            builder.fit(
                [objet_evenement("remplacement")],
                [interaction("objet-inconnu")],
            )

        self.assertTrue(builder.is_fitted_)
        self.assertIs(builder.text_encoder, ancien_encodeur)
        self.assertIs(builder.items_, anciens_items)
        self.assertIs(builder.item_vectors_, anciens_vecteurs)
        self.assertIs(builder.interactions_, anciennes_interactions)
        self.assertIs(builder.interactions_by_user_, ancien_index_utilisateur)
        self.assertIs(builder.interactions_by_pair_, ancien_index_objet)
        self.assertEqual(builder.reference_datetime_, ancienne_reference)
        self.assertEqual(builder.text_encoder.vocabulary_, ancien_vocabulaire)
        np.testing.assert_array_equal(builder.text_encoder.idf_, anciens_idf)
        for objet_id, vecteur in vecteurs_copies.items():
            np.testing.assert_array_equal(
                builder.item_vectors_[objet_id],
                vecteur,
            )

    def test_fit_refuse_label_et_date_interaction_invalides_sans_mutation(self):
        builder = HybridFeatureBuilder().fit([objet_campagne()], [])
        ancien_encodeur = builder.text_encoder
        anciens_items = builder.items_
        anciens_vecteurs = builder.item_vectors_

        invalides = (
            interaction(label=0),
            interaction(date_interaction="pas-une-date"),
        )
        for ligne in invalides:
            with self.subTest(interaction=ligne):
                with self.assertRaises(ValueError):
                    builder.fit([objet_evenement("remplacement")], [ligne])
                self.assertIs(builder.text_encoder, ancien_encodeur)
                self.assertIs(builder.items_, anciens_items)
                self.assertIs(builder.item_vectors_, anciens_vecteurs)
                self.assertTrue(builder.is_fitted_)

    def test_add_items_exige_un_fit_prealable(self):
        builder = HybridFeatureBuilder()

        with self.assertRaisesRegex(ValueError, "fit"):
            builder.add_items([objet_evenement()])

        self.assertEqual(builder.items_, {})
        self.assertEqual(builder.item_vectors_, {})

    def test_add_items_emploie_transform_sans_reajuster_le_tfidf(self):
        builder = HybridFeatureBuilder().fit([objet_campagne()], [])
        vocabulaire = dict(builder.text_encoder.vocabulary_)
        idf = builder.text_encoder.idf_.copy()

        with (
            mock.patch.object(
                builder.text_encoder,
                "fit",
                side_effect=AssertionError("fit ne doit pas être appelé"),
            ),
            mock.patch.object(
                builder.text_encoder,
                "fit_transform",
                side_effect=AssertionError("fit_transform ne doit pas être appelé"),
            ),
        ):
            builder.add_items([objet_evenement()])

        self.assertEqual(builder.text_encoder.vocabulary_, vocabulaire)
        np.testing.assert_array_equal(builder.text_encoder.idf_, idf)
        self.assertIn("evenement-1", builder.item_vectors_)

    def test_add_items_preserve_les_anciens_objets_vecteurs_et_features(self):
        builder = HybridFeatureBuilder().fit(
            [objet_campagne()],
            [interaction()],
        )
        anciens_items = builder.items_
        anciens_vecteurs = builder.item_vectors_
        ancien_vecteur = builder.item_vectors_["campagne-1"]
        ancien_vecteur_copie = ancien_vecteur.copy()
        anciennes_features = builder.feature_vector(
            "utilisateur-synthetique",
            "campagne-1",
            as_of="2027-01-03T00:00:00+00:00",
        )

        builder.add_items([objet_evenement()])

        self.assertEqual(set(anciens_items), {"campagne-1"})
        self.assertEqual(set(anciens_vecteurs), {"campagne-1"})
        self.assertIs(builder.item_vectors_["campagne-1"], ancien_vecteur)
        np.testing.assert_array_equal(ancien_vecteur, ancien_vecteur_copie)
        np.testing.assert_array_equal(
            builder.feature_vector(
                "utilisateur-synthetique",
                "campagne-1",
                as_of="2027-01-03T00:00:00+00:00",
            ),
            anciennes_features,
        )
        self.assertEqual(
            set(builder.items_),
            {"campagne-1", "evenement-1"},
        )

    def test_add_items_refuse_doublons_et_lots_invalides_sans_mutation(self):
        builder = HybridFeatureBuilder().fit([objet_campagne()], [])
        ancien_encodeur = builder.text_encoder
        anciens_items = builder.items_
        anciens_vecteurs = builder.item_vectors_
        ancien_vocabulaire = dict(builder.text_encoder.vocabulary_)
        anciens_idf = builder.text_encoder.idf_.copy()
        lot_invalide = objet_evenement("ajout-valide")

        lots = (
            [objet_evenement("campagne-1")],
            [
                objet_evenement("doublon"),
                objet_campagne("doublon"),
            ],
            [lot_invalide, objet_evenement("type-invalide", type_objet="autre")],
            [objet_evenement("verite", preferences_latentes={})],
        )
        for lot in lots:
            with self.subTest(lot=lot):
                with self.assertRaises(ValueError):
                    builder.add_items(lot)
                self.assertIs(builder.text_encoder, ancien_encodeur)
                self.assertIs(builder.items_, anciens_items)
                self.assertIs(builder.item_vectors_, anciens_vecteurs)
                self.assertEqual(builder.text_encoder.vocabulary_, ancien_vocabulaire)
                np.testing.assert_array_equal(builder.text_encoder.idf_, anciens_idf)

    def test_add_items_accepte_un_texte_hors_vocabulaire_et_feature_vector(self):
        builder = HybridFeatureBuilder().fit([objet_campagne()], [])
        objet_inconnu = objet_evenement(
            "termes-inconnus",
            titre="qzxvplm",
            description="wkjhgfds",
        )

        builder.add_items([objet_inconnu])

        vecteur = builder.item_vectors_["termes-inconnus"]
        self.assertEqual(vecteur.shape, (len(builder.text_encoder.vocabulary_),))
        np.testing.assert_array_equal(vecteur, np.zeros_like(vecteur))
        features = builder.feature_vector("nouvel-utilisateur", "termes-inconnus")
        self.assertEqual(features.shape, (6,))
        self.assertTrue(np.all(np.isfinite(features)))

    def test_fit_et_add_items_rejettent_les_references_inconnues(self):
        builder = HybridFeatureBuilder()
        with self.assertRaisesRegex(ValueError, "introuvable"):
            builder.fit(
                [objet_campagne()],
                [interaction("inconnu")],
            )

        builder.fit([objet_campagne()], [])
        with self.assertRaisesRegex(ValueError, "introuvable"):
            builder.feature_vector("utilisateur-synthetique", "inconnu")


class PairwiseReferenceTests(SimpleTestCase):
    def test_pairwise_differences_utilise_date_cible_et_excluent_le_futur(self):
        date_cible = "2027-01-04T10:00:00+00:00"
        objets = [
            objet_campagne("historique-ancien"),
            objet_evenement("positif"),
            objet_campagne("negatif", theme="alimentation", ville="ville_03"),
            objet_evenement("historique-recent", theme="education"),
        ]

        def action(user_id, item_id, date_interaction):
            return {
                "utilisateur_id": user_id,
                "objet_id": item_id,
                "date_interaction": date_interaction,
                "label": 1,
            }

        interactions = [
            action("u1", "historique-ancien", "2027-01-01T10:00:00+00:00"),
            action("u1", "positif", "2027-01-02T10:00:00+00:00"),
            action("u1", "historique-recent", "2027-01-03T10:00:00+00:00"),
            action("u1", "positif", date_cible),
            action("u2", "historique-ancien", "2027-01-05T10:00:00+00:00"),
            action("u2", "negatif", "2027-01-05T10:00:00+00:00"),
            action("u3", "historique-recent", "2027-01-06T10:00:00+00:00"),
            action("u3", "negatif", "2027-01-06T10:00:00+00:00"),
        ]
        paire = {
            "utilisateur_id": "u1",
            "objet_positif_id": "positif",
            "objet_negatif_id": "negatif",
            "date_cible": date_cible,
        }

        builder = HybridFeatureBuilder(
            min_collaborative_interactions=1,
        ).fit(objets, interactions)
        sans_interactions_futures = HybridFeatureBuilder(
            min_collaborative_interactions=1,
        ).fit(
            objets,
            [
                ligne
                for ligne in interactions
                if ligne["date_interaction"] <= date_cible
            ],
        )

        differences = builder.pairwise_differences([paire])
        differences_sans_futur = sans_interactions_futures.pairwise_differences(
            [paire]
        )
        attendues_a_date_cible = (
            builder.feature_vector("u1", "positif", as_of=date_cible)
            - builder.feature_vector("u1", "negatif", as_of=date_cible)
        )
        differences_avec_ancienne_date_deduite = (
            builder.feature_vector(
                "u1",
                "positif",
                as_of="2027-01-02T10:00:00+00:00",
            )
            - builder.feature_vector(
                "u1",
                "negatif",
                as_of="2027-01-02T10:00:00+00:00",
            )
        )

        np.testing.assert_array_equal(differences[0], attendues_a_date_cible)
        np.testing.assert_array_equal(differences, differences_sans_futur)
        self.assertFalse(
            np.array_equal(
                differences[0],
                differences_avec_ancienne_date_deduite,
            )
        )

    def test_pairwise_differences_exige_une_date_cible(self):
        builder = HybridFeatureBuilder().fit(
            [objet_campagne()],
            [interaction()],
        )

        with self.assertRaisesRegex(ValueError, "date_cible"):
            builder.pairwise_differences(
                [
                    {
                        "utilisateur_id": "utilisateur-synthetique",
                        "objet_positif_id": "campagne-1",
                        "objet_negatif_id": "campagne-1",
                    }
                ]
            )

    def test_pairwise_differences_refuse_les_objets_inconnus(self):
        builder = HybridFeatureBuilder().fit(
            [objet_campagne(), objet_evenement()],
            [interaction()],
        )

        with self.assertRaisesRegex(ValueError, "absent du catalogue"):
            builder.pairwise_differences(
                [
                    {
                        "utilisateur_id": "utilisateur-synthetique",
                        "objet_positif_id": "campagne-1",
                        "objet_negatif_id": "inconnu",
                        "date_cible": "2027-01-03T10:00:00+00:00",
                    }
                ]
            )
