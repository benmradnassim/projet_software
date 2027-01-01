import tempfile
from datetime import date, datetime, time, timedelta, timezone as datetime_timezone
from pathlib import Path
from unittest import mock

import numpy as np
from django.test import TestCase
from django.utils import timezone

from api.components.recommandation.algorithm import HybridRecommender
from api.components.recommandation.django_adapter import (
    DjangoRecommendationAdapter,
    campagne_vers_objet,
    evenement_vers_objet,
)
from api.components.recommandation.model_persistence import (
    ModelProvenance,
    create_model_artifact,
    save_model_artifact,
)
from api.models import (
    Campagne,
    DemandeParticipationCampagne,
    DemandeParticipationEvenement,
    Evenement,
    RecommendationImpression,
    RecommendationSession,
    Utilisateur,
)


class DjangoRecommendationAdapterTests(TestCase):
    def setUp(self):
        self.organisateur = self._utilisateur("organisateur@example.test")
        self.utilisateur = self._utilisateur("citoyen@example.test")
        self.autre_utilisateur = self._utilisateur("autre@example.test")
        self.adapter = DjangoRecommendationAdapter()

    @staticmethod
    def _utilisateur(email, role=Utilisateur.Role.CITOYEN):
        return Utilisateur.objects.create_real_user(
            email=email,
            password="test-password",
            role=role,
        )

    def _campagne(
        self,
        titre,
        *,
        organisateur=None,
        statut=Campagne.Statut.EN_COURS,
        debut=None,
        fin=None,
        categorie="Éducation",
        ville=" Tunis ",
    ):
        debut = debut or date(2027, 3, 1)
        fin = fin or date(2027, 3, 31)
        return Campagne.objects.create(
            organisateur=organisateur or self.organisateur,
            titre=titre,
            description="Ateliers et entraide locale",
            categorie=categorie,
            date_debut=debut,
            date_fin=fin,
            objectif_montant="100.000",
            statut=statut,
            ville=ville,
        )

    def _evenement(
        self,
        titre,
        *,
        organisateur=None,
        statut=Evenement.Statut.PLANIFIE,
        date_evenement=None,
        capacite=10,
        campagne=None,
    ):
        date_evenement = date_evenement or datetime(
            2027,
            7,
            10,
            12,
            tzinfo=datetime_timezone.utc,
        )
        return Evenement.objects.create(
            organisateur=organisateur or self.organisateur,
            campagne=campagne,
            titre=titre,
            description="Rencontre et partage",
            date_evenement=date_evenement,
            lieu="Salle publique",
            ville=" Sfax ",
            capacite=capacite,
            statut=statut,
        )

    def test_mapping_normalise_campagne_et_evenement_lie(self):
        campagne = self._campagne(
            "Atelier de jardinage",
            debut=date(2027, 3, 1),
            categorie="Éducation",
        )
        evenement = self._evenement(
            "Rencontre",
            campagne=campagne,
            date_evenement=datetime(
                2027,
                7,
                10,
                12,
                tzinfo=datetime_timezone.utc,
            ),
        )

        mapped_campaign = campagne_vers_objet(campagne)
        mapped_event = evenement_vers_objet(evenement)

        self.assertEqual(mapped_campaign["id"], f"campagne:{campagne.pk}")
        self.assertEqual(mapped_campaign["type_objet"], "campagne")
        self.assertEqual(mapped_campaign["theme"], "education")
        self.assertEqual(mapped_campaign["ville"], "tunis")
        self.assertEqual(mapped_campaign["periode"], "printemps")
        self.assertEqual(mapped_event["id"], f"evenement:{evenement.pk}")
        self.assertEqual(mapped_event["type_objet"], "evenement")
        self.assertEqual(mapped_event["theme"], "education")
        self.assertEqual(mapped_event["ville"], "sfax")
        self.assertEqual(mapped_event["periode"], "ete")
        self.assertNotIn("lieu", mapped_event)
        self.assertNotIn("capacite", mapped_event)

    def test_evenement_sans_campagne_a_un_theme_vide(self):
        evenement = self._evenement("Sans catégorie", campagne=None)

        self.assertEqual(evenement_vers_objet(evenement)["theme"], "")

    def test_catalogue_garde_objets_publics_et_objets_historiques(self):
        active = self._campagne("Campagne publique")
        historique = self._campagne(
            "Campagne clôturée",
            statut=Campagne.Statut.CLOTUREE,
        )
        brouillon = self._campagne(
            "Brouillon privé",
            statut=Campagne.Statut.BROUILLON,
        )
        DemandeParticipationCampagne.objects.create(
            utilisateur=self.utilisateur,
            campagne=historique,
        )

        objets = self.adapter.load_feature_catalog()
        ids = {item["id"] for item in objets}

        self.assertIn(f"campagne:{active.pk}", ids)
        self.assertIn(f"campagne:{historique.pk}", ids)
        self.assertNotIn(f"campagne:{brouillon.pk}", ids)

    def test_interactions_sont_positives_et_excluent_les_champs_personnels(self):
        demandes = [
            (
                "En attente",
                DemandeParticipationCampagne.Statut.EN_ATTENTE,
                None,
            ),
            (
                "Refusée",
                DemandeParticipationCampagne.Statut.REFUSEE,
                None,
            ),
            (
                "Annulée",
                DemandeParticipationCampagne.Statut.ANNULEE,
                None,
            ),
            (
                "Présence",
                DemandeParticipationCampagne.Statut.ACCEPTEE,
                timezone.now(),
            ),
        ]
        campagnes = []
        for titre, statut, arrivee in demandes:
            campagne = self._campagne(titre)
            campagnes.append(campagne)
            DemandeParticipationCampagne.objects.create(
                utilisateur=self.utilisateur,
                campagne=campagne,
                statut=statut,
                date_arrivee=arrivee,
                nom="Non exposé",
                telephone="00000000",
                cin="12345678",
                adresse="Adresse non exposée",
                motif="Motif non exposé",
            )
        evenement = self._evenement("Demande événement")
        DemandeParticipationEvenement.objects.create(
            utilisateur=self.utilisateur,
            evenement=evenement,
            statut=DemandeParticipationEvenement.Statut.REFUSEE,
        )

        lignes = self.adapter.load_positive_interactions(
            timezone.now() + timedelta(days=1)
        )
        demandes_mappees = [
            ligne
            for ligne in lignes
            if ligne["objet_id"].startswith("campagne:")
        ]
        signaux = {
            (ligne["objet_id"], ligne["force_signal"])
            for ligne in lignes
        }

        self.assertIn((f"campagne:{campagnes[0].pk}", "demande_positive"), signaux)
        self.assertNotIn((f"campagne:{campagnes[1].pk}", "demande_positive"), signaux)
        self.assertNotIn((f"campagne:{campagnes[2].pk}", "demande_positive"), signaux)
        self.assertIn((f"campagne:{campagnes[3].pk}", "demande_positive"), signaux)
        self.assertIn(
            (f"campagne:{campagnes[-1].pk}", "presence_verifiee"),
            signaux,
        )
        self.assertNotIn((f"evenement:{evenement.pk}", "demande_positive"), signaux)
        self.assertTrue(all(ligne["label"] == 1 for ligne in lignes))
        self.assertTrue(
            all(
                set(ligne)
                == {
                    "utilisateur_id",
                    "objet_id",
                    "date_interaction",
                    "label",
                    "force_signal",
                    "impression_ids",
                }
                for ligne in lignes
            )
        )
        self.assertTrue(
            all(ligne["utilisateur_id"] == str(self.utilisateur.pk) for ligne in demandes_mappees)
        )

    def test_accepted_and_verified_signals_keep_distinct_timestamps_and_impression_link(self):
        campaign = self._campagne("Interaction chronologique")
        shown_at = timezone.now() - timedelta(minutes=2)
        session = RecommendationSession.objects.create(
            user=self.utilisateur,
            source=RecommendationSession.Source.GENERAL,
            candidate_ids=[f"campagne:{campaign.pk}"],
        )
        impression = RecommendationImpression.objects.create(
            session=session,
            user=self.utilisateur,
            campaign=campaign,
            position=1,
        )
        RecommendationImpression.objects.filter(pk=impression.pk).update(shown_at=shown_at)
        request = DemandeParticipationCampagne.objects.create(
            utilisateur=self.utilisateur,
            campagne=campaign,
            statut=DemandeParticipationCampagne.Statut.ACCEPTEE,
        )
        decision = timezone.now()
        arrival = decision + timedelta(minutes=5)
        DemandeParticipationCampagne.objects.filter(pk=request.pk).update(
            date_traitement=decision,
            date_arrivee=arrival,
        )

        signals = self.adapter.load_positive_interactions(arrival + timedelta(seconds=1))
        item_signals = [line for line in signals if line["objet_id"] == f"campagne:{campaign.pk}"]

        self.assertEqual([line["force_signal"] for line in item_signals], ["demande_positive", "participation_acceptee", "presence_verifiee"])
        self.assertEqual(item_signals[1]["date_interaction"], decision)
        self.assertEqual(item_signals[2]["date_interaction"], arrival)
        self.assertTrue(all(line["impression_ids"] == [impression.pk] for line in item_signals))
        self.assertEqual(request.statut, DemandeParticipationCampagne.Statut.ACCEPTEE)

    def test_demo_user_interactions_are_excluded(self):
        demo = self._utilisateur("demo-interactions@example.test")
        demo.is_demo = True
        demo.save(update_fields=["is_demo"])
        campaign = self._campagne("Démo exclue")
        DemandeParticipationCampagne.objects.create(
            utilisateur=demo,
            campagne=campaign,
            statut=DemandeParticipationCampagne.Statut.EN_ATTENTE,
        )

        self.assertFalse(self.adapter.load_positive_interactions())

    def test_cutoff_exclut_les_demandes_et_presences_futures(self):
        campagne = self._campagne("Historique")
        demande = DemandeParticipationCampagne.objects.create(
            utilisateur=self.utilisateur,
            campagne=campagne,
            date_arrivee=timezone.now() + timedelta(days=2),
        )
        cutoff = timezone.now() - timedelta(days=1)

        lignes = self.adapter.load_positive_interactions(cutoff)

        self.assertEqual(lignes, [])
        self.assertIsNotNone(demande.pk)

    def test_candidats_respectent_statut_dates_capacite_et_demandes_existantes(self):
        aujourd_hui = date(2027, 7, 1)
        maintenant = datetime.combine(
            aujourd_hui,
            time(10),
            tzinfo=datetime_timezone.utc,
        )
        campagne_admissible = self._campagne(
            "Campagne admissible",
            debut=aujourd_hui,
            fin=aujourd_hui + timedelta(days=30),
        )
        campagne_avec_demande = self._campagne(
            "Déjà demandée",
            debut=aujourd_hui,
            fin=aujourd_hui + timedelta(days=30),
        )
        campagne_annulee = self._campagne(
            "Demande annulée",
            debut=aujourd_hui,
            fin=aujourd_hui + timedelta(days=30),
        )
        campagne_propre = self._campagne(
            "Propre",
            organisateur=self.utilisateur,
            debut=aujourd_hui,
            fin=aujourd_hui + timedelta(days=30),
        )
        campagne_expiree = self._campagne(
            "Expirée",
            debut=aujourd_hui - timedelta(days=30),
            fin=aujourd_hui - timedelta(days=1),
        )
        campagne_future = self._campagne(
            "Début futur",
            debut=aujourd_hui + timedelta(days=1),
            fin=aujourd_hui + timedelta(days=30),
        )
        campagne_brouillon = self._campagne(
            "Brouillon",
            statut=Campagne.Statut.BROUILLON,
            debut=aujourd_hui,
            fin=aujourd_hui + timedelta(days=30),
        )
        DemandeParticipationCampagne.objects.create(
            utilisateur=self.utilisateur,
            campagne=campagne_avec_demande,
            statut=DemandeParticipationCampagne.Statut.EN_ATTENTE,
        )
        DemandeParticipationCampagne.objects.create(
            utilisateur=self.utilisateur,
            campagne=campagne_annulee,
            statut=DemandeParticipationCampagne.Statut.ANNULEE,
        )

        evenement_admissible = self._evenement(
            "Événement avec une place",
            capacite=2,
            date_evenement=maintenant + timedelta(days=5),
        )
        evenement_complet = self._evenement(
            "Complet",
            capacite=1,
            date_evenement=maintenant + timedelta(days=5),
        )
        evenement_propre = self._evenement(
            "Mon événement",
            organisateur=self.utilisateur,
            date_evenement=maintenant + timedelta(days=5),
        )
        evenement_passe = self._evenement(
            "Passé",
            date_evenement=maintenant - timedelta(days=1),
        )
        evenement_demande = self._evenement(
            "Demande existante",
            date_evenement=maintenant + timedelta(days=5),
        )
        DemandeParticipationEvenement.objects.create(
            utilisateur=self.autre_utilisateur,
            evenement=evenement_complet,
            statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
        )
        DemandeParticipationEvenement.objects.create(
            utilisateur=self.utilisateur,
            evenement=evenement_demande,
            statut=DemandeParticipationEvenement.Statut.ANNULEE,
        )

        items = self.adapter.load_candidate_items(
            self.utilisateur.pk,
            as_of=maintenant,
        )
        ids = {item["id"] for item in items}

        self.assertIn(f"campagne:{campagne_admissible.pk}", ids)
        self.assertIn(f"campagne:{campagne_annulee.pk}", ids)
        self.assertNotIn(f"campagne:{campagne_avec_demande.pk}", ids)
        self.assertNotIn(f"campagne:{campagne_propre.pk}", ids)
        self.assertNotIn(f"campagne:{campagne_expiree.pk}", ids)
        self.assertNotIn(f"campagne:{campagne_future.pk}", ids)
        self.assertNotIn(f"campagne:{campagne_brouillon.pk}", ids)
        self.assertIn(f"evenement:{evenement_admissible.pk}", ids)
        self.assertNotIn(f"evenement:{evenement_complet.pk}", ids)
        self.assertNotIn(f"evenement:{evenement_propre.pk}", ids)
        self.assertNotIn(f"evenement:{evenement_passe.pk}", ids)
        self.assertNotIn(f"evenement:{evenement_demande.pk}", ids)

    def test_catalogue_historique_exclut_les_objets_sans_preuve_de_disponibilite(self):
        self._campagne("Campagne actuelle")
        self._evenement("Événement actuel")
        cutoff = datetime(
            2027,
            7,
            1,
            10,
            tzinfo=datetime_timezone.utc,
        )

        result = self.adapter.load_historical_feature_catalog(cutoff)

        self.assertEqual(result.items, ())
        self.assertEqual(result.cutoff, cutoff)
        self.assertEqual(result.excluded_unverifiable, 2)
        self.assertIn("historique de disponibilité", result.exclusion_reason)

    def test_catalogue_historique_ne_garde_que_les_objets_publies_et_inchanges(self):
        cutoff = datetime(2027, 7, 1, 10, tzinfo=datetime_timezone.utc)
        publication = cutoff - timedelta(days=5)
        campagne_disponible = self._campagne(
            "Campagne déjà publiée",
            debut=date(2027, 7, 1),
            fin=date(2027, 7, 30),
        )
        campagne_future = self._campagne(
            "Campagne publiée plus tard",
            debut=date(2027, 7, 1),
            fin=date(2027, 7, 30),
        )
        campagne_modifiee = self._campagne(
            "Campagne modifiée plus tard",
            debut=date(2027, 7, 1),
            fin=date(2027, 7, 30),
        )
        evenement_disponible = self._evenement("Événement déjà publié")
        evenement_avec_demande = self._evenement("Événement avec demande")

        Campagne.objects.filter(pk=campagne_disponible.pk).update(
            date_publication=publication,
            modifie_le=publication,
        )
        Campagne.objects.filter(pk=campagne_future.pk).update(
            date_publication=cutoff + timedelta(days=1),
            modifie_le=cutoff + timedelta(days=1),
        )
        Campagne.objects.filter(pk=campagne_modifiee.pk).update(
            date_publication=publication,
            modifie_le=cutoff + timedelta(seconds=1),
        )
        Evenement.objects.filter(pk=evenement_disponible.pk).update(
            date_publication=publication,
            modifie_le=publication,
        )
        Evenement.objects.filter(pk=evenement_avec_demande.pk).update(
            date_publication=publication,
            modifie_le=publication,
        )
        demande = DemandeParticipationEvenement.objects.create(
            utilisateur=self.utilisateur,
            evenement=evenement_avec_demande,
        )
        DemandeParticipationEvenement.objects.filter(pk=demande.pk).update(
            date_demande=cutoff - timedelta(hours=1),
        )

        result = self.adapter.load_historical_feature_catalog(cutoff)

        self.assertEqual(
            {item["id"] for item in result.items},
            {
                f"campagne:{campagne_disponible.pk}",
                f"evenement:{evenement_disponible.pk}",
            },
        )
        self.assertEqual(result.excluded_unverifiable, 3)

    def test_recommend_for_user_charge_artifact_et_classe_les_candidats(self):
        campagne_historique = self._campagne("Déjà demandée")
        campagne_candidate = self._campagne("Campagne candidate")
        evenement_candidate = self._evenement("Événement candidat")
        DemandeParticipationCampagne.objects.create(
            utilisateur=self.utilisateur,
            campagne=campagne_historique,
            statut=DemandeParticipationCampagne.Statut.ACCEPTEE,
        )
        reference = datetime(
            2027,
            3,
            2,
            12,
            tzinfo=datetime_timezone.utc,
        )
        interactions = self.adapter.load_positive_interactions(reference)
        items = self.adapter.load_feature_catalog()
        recommender = HybridRecommender(epochs=3).fit(
            items,
            interactions,
            [
                {
                    "utilisateur_id": str(self.utilisateur.pk),
                    "objet_positif_id": f"campagne:{campagne_historique.pk}",
                    "objet_negatif_id": f"evenement:{evenement_candidate.pk}",
                    "date_cible": reference,
                }
            ],
        )
        artifact = create_model_artifact(
            recommender.feature_builder,
            recommender.model,
            provenance=ModelProvenance.experimental(),
        )

        with tempfile.TemporaryDirectory() as dossier:
            path = Path(dossier) / "modele.json"
            save_model_artifact(artifact, path)
            recommendations = self.adapter.recommend_for_user(
                path,
                utilisateur_id=self.utilisateur.pk,
                as_of=reference,
                allow_experimental_model=True,
            )
            recommandations_sans_historique = self.adapter.recommend_for_user(
                path,
                utilisateur_id=self.autre_utilisateur.pk,
                as_of=reference,
                allow_experimental_model=True,
            )

        ids = {result["objet_id"] for result in recommendations}
        self.assertIn(f"campagne:{campagne_candidate.pk}", ids)
        self.assertIn(f"evenement:{evenement_candidate.pk}", ids)
        self.assertNotIn(f"campagne:{campagne_historique.pk}", ids)
        self.assertTrue(
            all(
                set(result) == {"objet_id", "score"}
                for result in recommendations
            )
        )
        scores_sans_historique = {
            result["score"] for result in recommandations_sans_historique
        }
        self.assertGreaterEqual(len(recommandations_sans_historique), 2)
        self.assertEqual(len(scores_sans_historique), 1)

    def test_candidate_absent_du_catalogue_est_ajoute_avec_add_items(self):
        items = [
            {
                "id": "campagne:historique",
                "type_objet": "campagne",
                "titre": "Ateliers solidaires",
                "description": "Partage et entraide",
                "theme": "solidarite",
                "ville": "tunis",
                "periode": "printemps",
            },
            {
                "id": "evenement:negatif",
                "type_objet": "evenement",
                "titre": "Rencontre locale",
                "description": "Échange collectif",
                "theme": "solidarite",
                "ville": "tunis",
                "periode": "ete",
            },
        ]
        interactions = [
            {
                "utilisateur_id": "ancien-utilisateur",
                "objet_id": "campagne:historique",
                "date_interaction": "2027-03-01T10:00:00+00:00",
                "label": 1,
                "force_signal": "demande_positive",
            }
        ]
        recommender = HybridRecommender(epochs=1).fit(
            items,
            interactions,
            [
                {
                    "utilisateur_id": "ancien-utilisateur",
                    "objet_positif_id": "campagne:historique",
                    "objet_negatif_id": "evenement:negatif",
                    "date_cible": "2027-03-02T10:00:00+00:00",
                }
            ],
        )
        recommender.artifact_provenance_ = {
            "origin": "experimental",
            "stage": "experimental",
        }
        nouvel_objet = {
            "id": "evenement:nouveau",
            "type_objet": "evenement",
            "titre": "Motifs inconnus qzxvplm",
            "description": "Contenu absent du vocabulaire wkjhgfds",
            "theme": "solidarite",
            "ville": "tunis",
            "periode": "ete",
        }
        ancien_vocabulaire = dict(
            recommender.feature_builder.text_encoder.vocabulary_
        )
        anciens_idf = (
            recommender.feature_builder.text_encoder.idf_.copy()
        )
        with (
            mock.patch.object(
                self.adapter,
                "load_recommender",
                return_value=recommender,
            ),
            mock.patch.object(
                self.adapter,
                "load_candidate_items",
                return_value=[nouvel_objet],
            ),
        ):
            recommendations = self.adapter.recommend_for_user(
                "model.json",
                utilisateur_id=self.utilisateur.pk,
                allow_experimental_model=True,
            )

        self.assertEqual(recommendations[0]["objet_id"], "evenement:nouveau")
        self.assertIn("evenement:nouveau", recommender.feature_builder.items_)
        self.assertEqual(
            recommender.feature_builder.text_encoder.vocabulary_,
            ancien_vocabulaire,
        )
        np.testing.assert_array_equal(
            recommender.feature_builder.text_encoder.idf_,
            anciens_idf,
        )

    def test_artifact_synthetique_est_bloque_sauf_option_explicite(self):
        items = [
            {
                "id": "campagne:historique",
                "type_objet": "campagne",
                "titre": "Ateliers solidaires",
                "description": "Partage et entraide",
                "theme": "solidarite",
                "ville": "tunis",
                "periode": "printemps",
            },
            {
                "id": "evenement:candidat",
                "type_objet": "evenement",
                "titre": "Rencontre locale",
                "description": "Échange collectif",
                "theme": "solidarite",
                "ville": "tunis",
                "periode": "ete",
            },
        ]
        interactions = [
            {
                "utilisateur_id": str(self.utilisateur.pk),
                "objet_id": "campagne:historique",
                "date_interaction": "2027-03-01T10:00:00+00:00",
                "label": 1,
                "force_signal": "demande_positive",
            }
        ]
        recommender = HybridRecommender(epochs=1).fit(
            items,
            interactions,
            [
                {
                    "utilisateur_id": str(self.utilisateur.pk),
                    "objet_positif_id": "campagne:historique",
                    "objet_negatif_id": "evenement:candidat",
                    "date_cible": "2027-03-02T10:00:00+00:00",
                }
            ],
        )
        recommender.artifact_provenance_ = {
            "origin": "synthetic",
            "stage": "experimental",
        }

        with (
            mock.patch.object(
                self.adapter,
                "load_recommender",
                return_value=recommender,
            ),
            mock.patch.object(self.adapter, "load_candidate_items", return_value=[]),
        ):
            with self.assertRaisesRegex(ValueError, "provenance Django validée"):
                self.adapter.recommend_for_user("model.json", self.utilisateur.pk)
            self.assertEqual(
                self.adapter.recommend_for_user(
                    "model.json",
                    self.utilisateur.pk,
                    allow_synthetic_model=True,
                ),
                [],
            )
