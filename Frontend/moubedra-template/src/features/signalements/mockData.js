/**
 * Données fictives — signalements.
 * Forme : SignalementSerializer (backend/api/serializers/signalement.py)
 *   id, declarant, publication, commentaire, campagne, evenement, type ('publication'|'commentaire'|'campagne'|'evenement'|'autre'),
 *   description, localisation, date_signalement, statut ('en_attente'|'en_cours'|'resolu'|'rejete'), traite_par, date_traitement,
 *   reponse_organisateur, date_reponse, categorie, score_ia, a_verifier
 * Champs « UI » : type_label, motif, extrait, reponse, nb_signalants, priorite, auteur_nom, resultat, a_traiter, quand.
 */

export const MOTIFS = ['Contenu trompeur', 'Propos haineux', 'Photo d’enfant identifiable', 'Spam', 'Usurpation possible', 'Autre'];

/** Signalements envoyés par l'utilisateur connecté. */
export const MES_SIGNALEMENTS = [
  { id: 1, declarant: 1, publication: 102, type: 'publication', type_label: 'Publication', description: 'Demande de virement direct hors plateforme.', localisation: '', date_signalement: '2026-11-21T10:00:00+01:00', statut: 'en_cours', traite_par: null, date_traitement: null, motif: 'Contenu trompeur', extrait: '« Don urgent, envoyez par virement à ce RIB… »', reponse: 'Notre équipe vérifie la publication. Délai habituel : 24 h.', resultat: 'En cours d’examen', quand: 'il y a 2 jours' },
  { id: 2, declarant: 1, commentaire: 101, type: 'commentaire', type_label: 'Commentaire', description: '', localisation: '', date_signalement: '2026-11-12T10:00:00+01:00', statut: 'resolu', traite_par: 3, date_traitement: '2026-11-12T18:00:00+01:00', motif: 'Propos haineux', extrait: 'Commentaire insultant sous « Repas chauds »', reponse: 'Merci ! Le commentaire a été supprimé et l’auteur averti.', resultat: 'Traité · retiré', quand: '12 nov.' },
  { id: 3, declarant: 1, publication: 6, type: 'publication', type_label: 'Publication', description: '', localisation: '', date_signalement: '2026-11-03T10:00:00+01:00', statut: 'rejete', traite_par: 3, date_traitement: '2026-11-04T10:00:00+01:00', motif: 'Autre', extrait: 'Photo floue d’un événement', reponse: 'La publication respecte les règles de la communauté.', resultat: 'Classé sans suite', quand: '3 nov.' },
  // En attente : permet de tester le bouton « Annuler mon signalement »
  { id: 4, declarant: 1, evenement: 8, type: 'evenement', type_label: 'Événement', description: 'La date annoncée pour la collecte est fausse.', localisation: 'Radès', date_signalement: '2026-12-28T09:15:00+01:00', statut: 'en_attente', traite_par: null, date_traitement: null, motif: 'Contenu trompeur', extrait: 'Collecte de vêtements', resultat: 'En attente', quand: 'il y a 2 jours' },
];

/** Signalements visant les contenus de l'organisatrice. */
export const SIGNALEMENTS_ORGANISATEUR = [
  // Publication à traiter : réponse à la modération + remplacement de photo
  { id: 11, publication: 1, type: 'publication', type_label: 'Publication', statut: 'en_attente', motif: 'Photo d’enfant identifiable', description: 'Un visage d’enfant est reconnaissable sur la photo.', extrait: '« 32 cartables distribués… »', reponse: 'Floutez le visage ou remplacez la photo pour garder la publication.', reponse_organisateur: '', date_signalement: '2026-12-27T14:00:00+01:00', resultat: 'En attente', a_traiter: true, quand: '27 déc.' },
  { id: 12, commentaire: 7, type: 'commentaire', type_label: 'Commentaire', statut: 'resolu', motif: 'Spam', description: 'Lien publicitaire répété.', extrait: 'Sous « Un cartable pour chaque rêve »', reponse: 'Le commentaire a été retiré par la modération.', reponse_organisateur: 'Nous avons aussi bloqué ce compte.', date_reponse: '2026-12-11T09:00:00+01:00', date_signalement: '2026-12-10T11:00:00+01:00', date_traitement: '2026-12-11T16:00:00+01:00', resultat: 'Traité · retiré', a_traiter: false, quand: '10 déc.' },
];

/** File des signalements côté admin. */
export const SIGNALEMENTS_ADMIN = [
  { id: 21, publication: 102, type: 'publication', type_label: 'Publication', statut: 'en_attente', extrait: '« Don urgent, envoyez par virement… »', description: 'Demande de virement direct hors plateforme.', motif: 'Contenu trompeur', nb_signalants: 5, priorite: 'haute', auteur_nom: 'Anonyme', categorie: 'autre', score_ia: 0.62, a_verifier: false, date_signalement: '2026-12-29T10:00:00+01:00' },
  { id: 22, publication: 1, type: 'publication', type_label: 'Publication', statut: 'en_attente', extrait: 'Photo de la distribution de cartables', description: 'Un visage d’enfant est reconnaissable.', motif: 'Photo d’enfant identifiable', nb_signalants: 2, priorite: 'haute', auteur_nom: 'Main dans la Main', regle: '4.2', categorie: 'autre', score_ia: 0.81, a_verifier: false, date_signalement: '2026-12-27T14:00:00+01:00' },
  { id: 23, commentaire: 55, type: 'commentaire', type_label: 'Commentaire', statut: 'en_attente', extrait: '« Ces associations volent… »', description: 'Commentaire haineux contre les associations.', motif: 'Propos haineux', nb_signalants: 3, priorite: 'haute', auteur_nom: 'Youssef B.', categorie: 'discours_haineux', score_ia: 0.47, a_verifier: true, date_signalement: '2026-12-26T18:30:00+01:00' },
  { id: 24, type: 'autre', type_label: 'Profil', statut: 'en_attente', extrait: 'Compte « don_rapide_tn »', description: 'Ce compte semble usurper une association.', motif: 'Usurpation possible', nb_signalants: 1, priorite: 'normale', auteur_nom: 'don_rapide_tn', categorie: 'autre', score_ia: 0.55, a_verifier: false, date_signalement: '2026-12-25T08:00:00+01:00' },
  { id: 25, commentaire: 60, type: 'commentaire', type_label: 'Commentaire', statut: 'en_attente', extrait: '« Je vais te retrouver… »', description: 'Il me menace dans les commentaires.', motif: 'Propos haineux', nb_signalants: 4, priorite: 'haute', auteur_nom: 'Sami K.', categorie: 'menaces', score_ia: 0.91, a_verifier: true, date_signalement: '2026-12-24T21:10:00+01:00' },
  { id: 26, commentaire: 61, type: 'commentaire', type_label: 'Commentaire', statut: 'en_cours', extrait: '« Espèce d’abruti… »', description: 'La publication contient des insultes.', motif: 'Propos haineux', nb_signalants: 2, priorite: 'normale', auteur_nom: 'Ines M.', categorie: 'insultes', score_ia: 0.79, a_verifier: false, date_signalement: '2026-12-23T12:00:00+01:00' },
  { id: 27, commentaire: 62, type: 'commentaire', type_label: 'Commentaire', statut: 'resolu', extrait: '« Putain de retard… »', description: 'Grossièretés sous l’annonce.', motif: 'Autre', nb_signalants: 1, priorite: 'normale', auteur_nom: 'Ali T.', categorie: 'expressions_vulgaires', score_ia: 0.68, a_verifier: false, date_signalement: '2026-12-22T09:00:00+01:00', date_traitement: '2026-12-22T15:00:00+01:00', resultat: 'Traité · retiré' },
  { id: 28, publication: 70, type: 'publication', type_label: 'Publication', statut: 'rejete', extrait: '« Atelier réservé aux… »', description: 'Exclusion de certaines personnes.', motif: 'Propos haineux', nb_signalants: 2, priorite: 'normale', auteur_nom: 'Nour H.', categorie: 'discrimination', score_ia: 0.44, a_verifier: true, date_signalement: '2026-12-21T17:00:00+01:00', date_traitement: '2026-12-22T10:00:00+01:00', resultat: 'Classé sans suite' },
  { id: 29, commentaire: 63, type: 'commentaire', type_label: 'Commentaire', statut: 'en_attente', extrait: '« Encore toi, personne ne veut de toi »', description: 'Il commente chacune de mes publications pour se moquer.', motif: 'Propos haineux', nb_signalants: 3, priorite: 'normale', auteur_nom: 'Rim S.', categorie: 'harcelement', score_ia: 0.73, a_verifier: false, date_signalement: '2026-12-20T13:00:00+01:00' },
  { id: 30, evenement: 8, type: 'evenement', type_label: 'Événement', statut: 'en_attente', extrait: 'Collecte de vêtements', description: 'La date annoncée est fausse.', motif: 'Contenu trompeur', nb_signalants: 1, priorite: 'normale', auteur_nom: 'Mariem A.', categorie: 'autre', score_ia: 0.88, a_verifier: false, date_signalement: '2026-12-19T10:00:00+01:00' },
  // Ancien signalement sans analyse IA : affiche « Non analysé »
  { id: 31, campagne: 4, type: 'campagne', type_label: 'Campagne', statut: 'en_attente', extrait: 'Campagne « Hiver solidaire »', description: 'Objectif de collecte peu clair.', motif: 'Autre', nb_signalants: 1, priorite: 'normale', auteur_nom: 'Hedi Z.', categorie: '', score_ia: null, a_verifier: false, date_signalement: '2026-11-15T10:00:00+01:00' },
];

/** Statistiques calculées à partir des données admin (mode démo). */
export function calculerStatistiques() {
  const ouverts = SIGNALEMENTS_ADMIN.filter((s) => ['en_attente', 'en_cours'].includes(s.statut));
  const compte = {};
  SIGNALEMENTS_ADMIN.forEach((s) => {
    compte[s.categorie] = (compte[s.categorie] || 0) + 1;
  });

  return {
    total: SIGNALEMENTS_ADMIN.length,
    en_attente: ouverts.length,
    traites: SIGNALEMENTS_ADMIN.length - ouverts.length,
    a_verifier: ouverts.filter((s) => s.a_verifier).length,
    par_categorie: Object.entries(compte)
      .map(([categorie, nombre]) => ({ categorie, nombre }))
      .sort((a, b) => b.nombre - a.nombre),
  };
}

export const REGLE_42 = {
  titre: 'Règle 4.2 · Protection des mineurs',
  texte:
    'Pas de visage d’enfant reconnaissable sans accord écrit des parents. Les photos sont floutées ou remplacées avant publication. Les mains, le dos ou les objets sont toujours acceptés.',
};