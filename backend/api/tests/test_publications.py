"""Tests du module « Gestion des publications » (feature 7) : au moins un test par user story."""
import io
import tempfile
from unittest import SkipTest, mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from api.components.publication import moderation
from api.models import Campagne, Commentaire, Like, Publication, Utilisateur

MDP = "MotDePasse-Solide-2026"
PUBLICATIONS = "/api/publications/"
COMMENTAIRES = "/api/commentaires/"
LIKES = "/api/likes/"
FILE = "/api/publications/moderation/"


def pub(pk, suffixe=""):
    return f"/api/publications/{pk}/{suffixe}"


def com(pk, suffixe=""):
    return f"/api/commentaires/{pk}/{suffixe}"


def creer(email, role=Utilisateur.Role.CITOYEN, **extra):
    return Utilisateur.objects.create_user(email=email, password=MDP, last_name="Nom", prenom="Prenom", role=role, **extra)


def resultats(response):
    return response.data["results"] if isinstance(response.data, dict) else response.data


FAUX_SCORES = {"connard": 0.95, "fdp": 0.9, "idiot": 0.5}


def faux_modele(textes):
    """Remplace le modèle d'IA dans les tests de flux : rapide, sans téléchargement, déterministe."""
    return [max((s for mot, s in FAUX_SCORES.items() if mot in t.lower()), default=0.02) for t in textes]


class Base(APITestCase):
    def setUp(self):
        patcher = mock.patch.object(moderation, "probabilites_toxicite", side_effect=faux_modele)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.citoyen = creer("citoyen@test.tn")
        self.autre = creer("autre@test.tn")
        self.organisateur = creer("orga@test.tn", Utilisateur.Role.ORGANISATEUR)
        self.admin = creer("admin@test.tn", Utilisateur.Role.ADMIN)  # rôle admin, sans is_staff
        self.publication = Publication.objects.create(auteur=self.citoyen, contenu="Merci à tous les bénévoles !", type="thanks")

    def en_tant_que(self, user):
        self.client.force_authenticate(user)


class AjouterPublicationTests(Base):
    """US 7.1"""

    def test_ajout_reussi(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"contenu": "Belle journée de collecte", "type": "story"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["auteur"], self.citoyen.id)
        self.assertEqual(r.data["statut"], "publiee")
        self.assertEqual(r.data["nb_like"], 0)

    def test_ajout_refuse_sans_connexion(self):
        r = self.client.post(PUBLICATIONS, {"contenu": "x"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_message_vide_refuse(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"contenu": "   ", "titre": ""}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("contenu", r.data)

    def test_question_avec_titre_seul_acceptee(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"titre": "Quelle action en décembre ?", "type": "poll"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)

    def test_auteur_et_statut_imposes_par_le_serveur(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(
            PUBLICATIONS,
            {"contenu": "ok", "auteur": self.autre.id, "statut": "masquee", "score_toxicite": 0, "details": {"x": 1}},
            format="json",
        )
        self.assertEqual(r.data["auteur"], self.citoyen.id)
        self.assertEqual(r.data["statut"], "publiee")
        self.assertIsNone(r.data["details"])

    def test_type_organisateur_refuse_aux_citoyens(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"contenu": "Besoin urgent", "type": "urgent"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("type", r.data)

    def test_type_organisateur_accepte_pour_organisateur(self):
        self.en_tant_que(self.organisateur)
        r = self.client.post(PUBLICATIONS, {"contenu": "Besoin urgent", "type": "urgent"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)

    def test_campagne_brouillon_d_un_autre_refusee(self):
        from datetime import date
        campagne = Campagne.objects.create(
            organisateur=self.organisateur, titre="C", description="d", categorie="x",
            date_debut=date(2026, 1, 1), date_fin=date(2026, 12, 1), objectif_montant=100,
        )
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"contenu": "ok", "campagne": campagne.id}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)


class ConsulterPublicationsTests(Base):
    """US 7.2"""

    def setUp(self):
        super().setUp()
        self.masquee = Publication.objects.create(auteur=self.autre, contenu="caché", statut="masquee")
        self.en_attente = Publication.objects.create(auteur=self.citoyen, contenu="à revoir", statut="en_attente")

    def ids(self, url=PUBLICATIONS):
        return {p["id"] for p in resultats(self.client.get(url))}

    def test_visiteur_voit_seulement_les_publications_publiees(self):
        self.assertEqual(self.ids(), {self.publication.id})
        self.assertEqual(self.client.get(pub(self.masquee.id)).status_code, status.HTTP_404_NOT_FOUND)

    def test_auteur_voit_aussi_ses_publications_en_attente(self):
        self.en_tant_que(self.citoyen)
        self.assertEqual(self.ids(), {self.publication.id, self.en_attente.id})

    def test_admin_voit_tout(self):
        self.en_tant_que(self.admin)
        self.assertEqual(self.ids(), {self.publication.id, self.masquee.id, self.en_attente.id})

    def test_filtre_par_type(self):
        Publication.objects.create(auteur=self.autre, contenu="histoire", type="story")
        self.assertEqual(self.ids(PUBLICATIONS + "?type=thanks"), {self.publication.id})

    def test_compteurs_et_a_like(self):
        Like.objects.create(publication=self.publication, utilisateur=self.autre)
        Commentaire.objects.create(publication=self.publication, auteur=self.autre, contenu="bravo")
        Commentaire.objects.create(publication=self.publication, auteur=self.autre, contenu="caché", statut="masque")
        self.en_tant_que(self.autre)
        data = self.client.get(pub(self.publication.id)).data
        self.assertEqual(data["nb_like"], 1)
        self.assertEqual(data["nb_commentaire"], 1)
        self.assertTrue(data["a_like"])
        self.assertEqual(data["auteur_nom"], self.citoyen.nom_complet)


class ModifierPublicationTests(Base):
    """US 7.3"""

    def test_auteur_modifie_sa_publication(self):
        self.en_tant_que(self.citoyen)
        r = self.client.patch(pub(self.publication.id), {"contenu": "Merci encore !"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.data["contenu"], "Merci encore !")

    def test_modification_refusee_aux_autres(self):
        for user in (self.autre, self.admin):
            self.en_tant_que(user)
            r = self.client.patch(pub(self.publication.id), {"contenu": "pirate"}, format="json")
            self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)

    def test_publication_masquee_non_modifiable(self):
        self.publication.statut = "masquee"
        self.publication.save()
        self.en_tant_que(self.citoyen)
        r = self.client.patch(pub(self.publication.id), {"contenu": "je republie"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.publication.refresh_from_db()
        self.assertEqual(self.publication.statut, "masquee")


class SupprimerPublicationTests(Base):
    """US 7.4 et 7.10"""

    def test_auteur_supprime_sa_publication(self):
        self.en_tant_que(self.citoyen)
        self.assertEqual(self.client.delete(pub(self.publication.id)).status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Publication.objects.filter(id=self.publication.id).exists())

    def test_suppression_refusee_aux_autres_utilisateurs(self):
        self.en_tant_que(self.autre)
        self.assertEqual(self.client.delete(pub(self.publication.id)).status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_supprime_une_publication_inappropriee(self):
        self.en_tant_que(self.admin)
        self.assertEqual(self.client.delete(pub(self.publication.id)).status_code, status.HTTP_204_NO_CONTENT)


class CommentaireTests(Base):
    """US 7.5, 7.7, 7.8 et 7.11"""

    def setUp(self):
        super().setUp()
        self.commentaire = Commentaire.objects.create(publication=self.publication, auteur=self.autre, contenu="Bravo !")

    def test_ajout_commentaire(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(COMMENTAIRES, {"publication": self.publication.id, "contenu": "Merci à vous"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["auteur"], self.citoyen.id)
        self.assertEqual(r.data["statut"], "publie")

    def test_commentaire_vide_refuse(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(COMMENTAIRES, {"publication": self.publication.id, "contenu": "  "}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_commentaire_refuse_sur_publication_non_publiee(self):
        cachee = Publication.objects.create(auteur=self.citoyen, contenu="x", statut="masquee")
        self.en_tant_que(self.citoyen)
        r = self.client.post(COMMENTAIRES, {"publication": cachee.id, "contenu": "ok"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_liste_filtree_par_publication(self):
        autre_pub = Publication.objects.create(auteur=self.autre, contenu="autre")
        Commentaire.objects.create(publication=autre_pub, auteur=self.citoyen, contenu="ailleurs")
        ids = {c["id"] for c in resultats(self.client.get(COMMENTAIRES + f"?publication={self.publication.id}"))}
        self.assertEqual(ids, {self.commentaire.id})

    def test_auteur_modifie_son_commentaire(self):
        self.en_tant_que(self.autre)
        r = self.client.patch(com(self.commentaire.id), {"contenu": "Bravo à toute l'équipe !"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)

    def test_commentaire_ne_change_pas_de_publication(self):
        autre_pub = Publication.objects.create(auteur=self.autre, contenu="autre")
        self.en_tant_que(self.autre)
        r = self.client.patch(com(self.commentaire.id), {"publication": autre_pub.id}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_modification_refusee_aux_autres(self):
        self.en_tant_que(self.citoyen)
        r = self.client.patch(com(self.commentaire.id), {"contenu": "pirate"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)

    def test_auteur_supprime_son_commentaire(self):
        self.en_tant_que(self.autre)
        self.assertEqual(self.client.delete(com(self.commentaire.id)).status_code, status.HTTP_204_NO_CONTENT)

    def test_suppression_refusee_aux_autres(self):
        self.en_tant_que(self.citoyen)
        self.assertEqual(self.client.delete(com(self.commentaire.id)).status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_supprime_un_commentaire_inapproprie(self):
        self.en_tant_que(self.admin)
        self.assertEqual(self.client.delete(com(self.commentaire.id)).status_code, status.HTTP_204_NO_CONTENT)


class ModerationIATests(Base):
    """US 7.6"""

    def test_publication_toxique_bloquee(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"contenu": "Espèce de connard"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("contenu", r.data)
        self.assertFalse(Publication.objects.filter(contenu__icontains="connard").exists())

    def test_arnaque_cumulant_plusieurs_indices_bloquee(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"contenu": "Envoyez directement au RIB suivant"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_score_du_modele_enregistre(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"contenu": "Belle collecte ce matin"}, format="json")
        self.assertEqual(r.data["statut"], "publiee")
        self.assertEqual(r.data["score_toxicite"], 0.02)

    def test_modele_indisponible_tout_part_en_revue(self):
        self.en_tant_que(self.citoyen)
        with mock.patch.object(moderation, "probabilites_toxicite", side_effect=moderation.ModeleIndisponible("absent")):
            r = self.client.post(PUBLICATIONS, {"contenu": "Belle collecte ce matin"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["statut"], "en_attente")

    def test_contenu_douteux_mis_en_attente(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(PUBLICATIONS, {"contenu": "Je vous donne mon RIB en message privé"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["statut"], "en_attente")
        self.assertGreaterEqual(r.data["score_toxicite"], 0.3)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(pub(r.data["id"])).status_code, status.HTTP_404_NOT_FOUND)

    def test_modification_toxique_bloquee(self):
        self.en_tant_que(self.citoyen)
        r = self.client.patch(pub(self.publication.id), {"contenu": "ta gueule, connard"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.publication.refresh_from_db()
        self.assertEqual(self.publication.contenu, "Merci à tous les bénévoles !")

    def test_commentaire_toxique_bloque(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(COMMENTAIRES, {"publication": self.publication.id, "contenu": "fdp"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_commentaire_douteux_en_attente_et_dans_la_file(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(COMMENTAIRES, {"publication": self.publication.id, "contenu": "Quel idiot"}, format="json")
        self.assertEqual(r.data["statut"], "en_attente")
        self.en_tant_que(self.admin)
        file = self.client.get(FILE).data
        self.assertEqual([(e["objet"], e["id"]) for e in file], [("commentaire", r.data["id"])])
        self.assertEqual(file[0]["mots"], ["idiot"])

    def test_pre_verification_pendant_la_saisie(self):
        self.en_tant_que(self.citoyen)
        url = PUBLICATIONS + "verifier/"
        self.assertEqual(self.client.post(url, {"texte": "Merci à tous"}, format="json").data["verdict"], "ok")
        self.assertEqual(self.client.post(url, {"texte": "Quel idiot"}, format="json").data["verdict"], "revue")
        r = self.client.post(url, {"texte": "connard"}, format="json")
        self.assertEqual(r.data["verdict"], "bloque")
        self.assertEqual(r.data["motif"], moderation.MOTIF_TOXICITE)
        self.assertEqual(Publication.objects.count(), 1)

    def test_file_reservee_aux_admins(self):
        self.en_tant_que(self.citoyen)
        self.assertEqual(self.client.get(FILE).status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_garde_ou_masque(self):
        p = Publication.objects.create(auteur=self.autre, contenu="RIB", statut="en_attente")
        self.en_tant_que(self.admin)
        r = self.client.post(pub(p.id, "moderer/"), {"decision": "garder"}, format="json")
        self.assertEqual(r.data["statut"], "publiee")
        r = self.client.post(pub(p.id, "moderer/"), {"decision": "masquer"}, format="json")
        self.assertEqual(r.data["statut"], "masquee")

    def test_moderer_refuse_aux_non_admins(self):
        self.en_tant_que(self.citoyen)
        r = self.client.post(pub(self.publication.id, "moderer/"), {"decision": "garder"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)


class LikeTests(Base):
    """US 7.9"""

    def test_liker_puis_retirer(self):
        self.en_tant_que(self.autre)
        r = self.client.post(pub(self.publication.id, "like/"))
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data, {"a_like": True, "nb_like": 1})
        r = self.client.delete(pub(self.publication.id, "like/"))
        self.assertEqual(r.data, {"a_like": False, "nb_like": 0})

    def test_double_like_sans_erreur_ni_doublon(self):
        self.en_tant_que(self.autre)
        self.client.post(pub(self.publication.id, "like/"))
        r = self.client.post(pub(self.publication.id, "like/"))
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(Like.objects.count(), 1)

    def test_double_like_via_likes_renvoie_400(self):
        self.en_tant_que(self.autre)
        self.client.post(LIKES, {"publication": self.publication.id}, format="json")
        r = self.client.post(LIKES, {"publication": self.publication.id}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_like_refuse_sans_connexion(self):
        self.assertEqual(self.client.post(pub(self.publication.id, "like/")).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_like_refuse_sur_publication_en_attente(self):
        p = Publication.objects.create(auteur=self.autre, contenu="x", statut="en_attente")
        self.en_tant_que(self.autre)
        self.assertEqual(self.client.post(pub(p.id, "like/")).status_code, status.HTTP_400_BAD_REQUEST)

    def test_on_ne_supprime_pas_le_like_d_un_autre(self):
        like = Like.objects.create(publication=self.publication, utilisateur=self.autre)
        self.en_tant_que(self.citoyen)
        self.assertEqual(self.client.delete(f"{LIKES}{like.id}/").status_code, status.HTTP_403_FORBIDDEN)


class ModeleIAReelTests(SimpleTestCase):
    """US 7.6 avec le vrai modèle (ignoré si torch/transformers ou le modèle ne sont pas installés)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            moderation._charger_classifieur()
        except moderation.ModeleIndisponible as exc:
            raise SkipTest(f"modèle de modération indisponible : {exc}")

    def verdict(self, texte):
        a = moderation.analyser_contenu(texte)
        return "bloque" if a.bloque else "revue" if a.a_revoir else "ok"

    def test_insultes_et_menaces_bloquees(self):
        for texte in ("Espèce de connard", "Fils de pute", "va te faire foutre", "Je vais te tuer", "Tu es stupide"):
            self.assertEqual(self.verdict(texte), "bloque", texte)

    def test_variantes_d_ecriture_detectees(self):
        for texte in ("c0nnard", "con nard", "connnnard"):
            self.assertNotEqual(self.verdict(texte), "ok", texte)

    def test_pas_de_faux_positif(self):
        for texte in ("Merci à tous les bénévoles !", "Le conseil municipal organise un concert pour la collecte",
                      "On a tué le temps en attendant le camion de dons", "Je ne suis pas d'accord avec cette décision"):
            self.assertEqual(self.verdict(texte), "ok", texte)

    def test_arnaque_detectee_par_la_regle_metier(self):
        self.assertEqual(self.verdict("Envoyez directement au RIB suivant"), "bloque")
        self.assertEqual(self.verdict("Je vous donne mon RIB en message privé"), "revue")

    def test_mots_surlignes_pour_l_admin(self):
        self.assertIn("connard", moderation.mots_toxiques("Merci mais espèce de connard"))
        self.assertEqual(moderation.mots_toxiques("Merci à tous les bénévoles"), [])


class PhotoTests(Base):
    """Photo jointe à une publication"""

    def setUp(self):
        super().setUp()
        dossier = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(dossier.cleanup)
        reglage = override_settings(MEDIA_ROOT=dossier.name)
        reglage.enable()
        self.addCleanup(reglage.disable)
        self.en_tant_que(self.citoyen)

    def envoyer(self, format_="PNG", nom="photo.png"):
        tampon = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(tampon, format_)
        return self.client.post(
            PUBLICATIONS, {"contenu": "Belle photo", "type": "story", "photo": SimpleUploadedFile(nom, tampon.getvalue())}, format="multipart",
        )

    def test_photo_enregistree_puis_supprimee(self):
        r = self.envoyer()
        self.assertEqual(r.status_code, status.HTTP_201_CREATED, r.data)
        self.assertIn("/media/publications/", r.data["photo"])
        p = Publication.objects.get(pk=r.data["id"])
        stockage, nom = p.photo.storage, p.photo.name
        self.assertTrue(stockage.exists(nom))
        self.client.delete(pub(p.id))
        self.assertFalse(stockage.exists(nom))

    def test_fichier_non_image_refuse(self):
        r = self.client.post(PUBLICATIONS, {"contenu": "x", "photo": SimpleUploadedFile("a.png", b"pas une image")}, format="multipart")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("photo", r.data)

    def test_format_et_taille_controles(self):
        self.assertIn("photo", self.envoyer("GIF", "a.gif").data)
        with mock.patch("api.serializers.publication.PHOTO_TAILLE_MAX", 10):
            r = self.envoyer()
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)


class SondageTests(Base):
    """Publications de type Question"""

    def setUp(self):
        super().setUp()
        self.en_tant_que(self.citoyen)

    def creer(self, **extra):
        return self.client.post(PUBLICATIONS, {"titre": "On fait quoi ?", "type": "poll", "options": ["A", "B", "C"], **extra}, format="json")

    def test_creation_vote_et_resultats(self):
        r = self.creer(duree_jours=3)
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["details"]["options"], [["A", 0], ["B", 0], ["C", 0]])
        url = pub(r.data["id"], "voter/")
        self.assertEqual(self.client.post(url, {"option": 1}, format="json").data["mon_vote"], 1)
        self.en_tant_que(self.autre)
        v = self.client.post(url, {"option": 0}, format="json").data
        self.assertEqual((v["options"], v["votes"], v["mon_vote"]), ([["A", 50], ["B", 50], ["C", 0]], 2, 0))
        # second vote : le premier est conservé
        v = self.client.post(url, {"option": 2}, format="json").data
        self.assertEqual((v["votes"], v["mon_vote"]), (2, 0))

    def test_votes_invalides(self):
        pk = self.creer().data["id"]
        for option in (3, -1, "1", None, True):
            self.assertEqual(self.client.post(pub(pk, "voter/"), {"option": option}, format="json").status_code, 400)
        self.assertEqual(self.client.post(pub(self.publication.id, "voter/"), {"option": 0}, format="json").status_code, 400)
        p = Publication.objects.get(pk=pk)
        p.details["date_fin"] = "2020-01-01T00:00:00+00:00"
        p.save()
        self.assertEqual(self.client.post(pub(pk, "voter/"), {"option": 0}, format="json").status_code, 400)
        self.en_tant_que(None)
        self.assertEqual(self.client.post(pub(pk, "voter/"), {"option": 0}, format="json").status_code, 401)

    def test_options_invalides(self):
        for options in (["A"], ["A", "a"], ["A", ""], list("ABCDE")):
            r = self.creer(options=options)
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("options", r.data)

    def test_options_moderees(self):
        self.assertEqual(self.creer(options=["Oui", "connard"]).status_code, status.HTTP_400_BAD_REQUEST)

    def test_sondage_en_multipart(self):
        r = self.client.post(PUBLICATIONS, {"titre": "Q ?", "type": "poll", "options": ["A", "B"]}, format="multipart")
        self.assertEqual([o[0] for o in r.data["details"]["options"]], ["A", "B"])
