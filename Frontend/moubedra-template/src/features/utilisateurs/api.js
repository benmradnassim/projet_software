/**
 * API du module Utilisateurs (compte, tableau de bord citoyen, demandes organisateur, admin utilisateurs).
 *
 * Branché sur le back (backend/api/components/utilisateur) quand VITE_DEMO=false :
 *   PATCH /api/utilisateurs/moi/                 profil (US-UTIL-04/05)
 *   POST  /api/utilisateurs/moi/mot-de-passe/    mot de passe (US-UTIL-06)
 *   POST  /api/utilisateurs/moi/2fa/configurer|activer|desactiver/   double authentification (TOTP)
 *   GET   /api/utilisateurs/moi/connexions/      activité de connexion (score de risque IA)
 *   POST|DELETE /api/utilisateurs/moi/visage/    activer / supprimer la connexion par le visage
 *   GET   /api/utilisateurs/connexions-suspectes/   connexions suspectes, tous comptes (admin)
 *   /api/demandes-organisateur/ : dépôt (multipart), suivi, complément, annulation ; admin : traiter, analyse IA, justificatif
 *   GET   /api/utilisateurs/?role=&statut=&search=   liste admin (US-UTIL-16/17)
 *   POST  /api/utilisateurs/<id>/statut/         actif | suspendu | desactive (US-UTIL-18)
 * Avec VITE_DEMO=true, les mêmes fonctions renvoient les données fictives de mockData.js.
 */
import { API_URL, ApiError, IS_DEMO, api, getTokens, unwrapList } from '../../lib/api';
import { mockError, mockResponse, nextId } from '../../lib/mock';
import { CONNEXIONS, CONNEXIONS_SUSPECTES, DEMANDES_ORGANISATEUR, PREFERENCES, RESUME_UTILISATEURS, TABLEAU_DE_BORD, UTILISATEURS } from './mockData';

let utilisateurs = [...UTILISATEURS];
let demandes = [...DEMANDES_ORGANISATEUR];

/** Statuts d'un compte (Utilisateur.Statut côté back). */
export const STATUTS_COMPTE = {
  en_attente: { label: 'E-mail non vérifié', tone: 'wait' },
  actif: { label: 'Actif', tone: 'ok' },
  suspendu: { label: 'Suspendu', tone: 'no' },
  desactive: { label: 'Désactivé', tone: 'grey' },
};

/** Ajoute les champs d'affichage absents du serializer. */
const versUI = (u) => ({
  ...u,
  nom_complet: u.nom_complet || [u.prenom || u.first_name, u.nom || u.last_name].filter(Boolean).join(' ') || u.email,
  activite: u.activite ?? '',
});

/* ---------- citoyen ---------- */
export function getTableauDeBord() {
  // TODO(API): agrégats à calculer depuis GET /api/dons/ et /api/participations/evenements/ — pas d'endpoint dédié
  return mockResponse(TABLEAU_DE_BORD);
}

/**
 * Mise à jour du profil courant.
 * patch : prenom, nom, email, telephone, ville, adresse, date_naissance (rôle et statut non modifiables).
 * Renvoie l'utilisateur à jour. En cas d'erreur de validation : ApiError avec `fields`.
 */
export async function modifierProfil(id, patch) {
  if (IS_DEMO) return mockResponse({ id, ...patch }, 400);
  const body = { ...patch, date_naissance: patch.date_naissance || null };
  const data = await api.patch('/utilisateurs/moi/', body);
  return data.utilisateur;
}

/** { ancien_mot_de_passe, nouveau_mot_de_passe, confirmation } */
export function changerMotDePasse(payload) {
  if (IS_DEMO) {
    if (payload.nouveau_mot_de_passe !== payload.confirmation) {
      return mockError('La confirmation ne correspond pas au nouveau mot de passe.');
    }
    return mockResponse({ message: 'Mot de passe modifié avec succès.' }, 600);
  }
  return api.post('/utilisateurs/moi/mot-de-passe/', payload);
}

/* ---------- double authentification (TOTP) ---------- */

/** Génère un secret : -> { secret, otpauth_uri } (le QR code est dessiné à partir de otpauth_uri). */
export function configurer2fa() {
  if (IS_DEMO) return mockResponse({ secret: 'JBSWY3DPEHPK3PXP', otpauth_uri: 'otpauth://totp/moubedra:demo%40moubedra.tn?secret=JBSWY3DPEHPK3PXP&issuer=moubedra' }, 400);
  return api.post('/utilisateurs/moi/2fa/configurer/');
}

/** Confirme le secret avec un premier code : { code } -> { message, utilisateur } */
export function activer2fa(code) {
  if (IS_DEMO) return mockResponse({ message: 'Double authentification activée.', utilisateur: { totp_actif: true } }, 500);
  return api.post('/utilisateurs/moi/2fa/activer/', { code });
}

/** { mot_de_passe, code } -> { message, utilisateur } */
export function desactiver2fa(payload) {
  if (IS_DEMO) return mockResponse({ message: 'Double authentification désactivée.', utilisateur: { totp_actif: false } }, 500);
  return api.post('/utilisateurs/moi/2fa/desactiver/', payload);
}

/* ---------- connexion par le visage ---------- */

/**
 * Active la connexion par le visage : { mot_de_passe, consentement: true, images: [3 images de face] }
 *   -> { actif, date_activation, derniere_utilisation, nombre_connexions, message }.
 * Seule l'empreinte chiffrée du visage est enregistrée, jamais les images.
 */
export function activerVisage(payload) {
  if (IS_DEMO) {
    if (payload.mot_de_passe.length < 8) return mockError('Mot de passe incorrect.', 400);
    return mockResponse({ actif: true, date_activation: new Date().toISOString(), derniere_utilisation: null, nombre_connexions: 0, message: 'Connexion par le visage activée.' }, 1200);
  }
  return api.post('/utilisateurs/moi/visage/', payload);
}

/** Supprime l'empreinte du visage : DELETE /api/utilisateurs/moi/visage/ -> { actif: false, message } */
export function supprimerVisage() {
  if (IS_DEMO) return mockResponse({ actif: false, message: 'Connexion par le visage désactivée : l’empreinte de votre visage a été supprimée.' }, 500);
  return api.delete('/utilisateurs/moi/visage/');
}

/* ---------- connexions suspectes (IA) ---------- */

/**
 * 20 dernières tentatives de connexion du compte courant :
 * [{ id, date, ip, appareil, methode ('mot_de_passe' | 'visage'), resultat, resultat_label, score_risque (0-1 ou null), suspecte, motifs: [] }]
 */
export function getMesConnexions() {
  if (IS_DEMO) return mockResponse(CONNEXIONS);
  return api.get('/utilisateurs/moi/connexions/');
}

/** Connexions jugées suspectes par l'IA, tous comptes confondus (admin) : mêmes champs + utilisateur { id, email, nom_complet, statut }. */
export async function listConnexionsSuspectes(params = {}) {
  if (IS_DEMO) return mockResponse(CONNEXIONS_SUSPECTES);
  return unwrapList(await api.get('/utilisateurs/connexions-suspectes/', { params }));
}

export function getPreferences() {
  // TODO(API): pas encore de champs de préférences côté back
  return mockResponse(PREFERENCES, 50);
}

/* ---------- demandes organisateur (demandeur) ---------- */

/** Statuts d'une demande (DemandeOrganisateur.Statut côté back) : [ton du badge, libellé]. */
export const ETATS_DEMANDE = { en_attente: ['wait', 'À vérifier'], infos: ['info', 'Infos demandées'], acceptee: ['ok', 'Validée'], refusee: ['no', 'Refusée'] };

/** Formats acceptés pour le justificatif (vérifiés aussi côté back, 5 Mo max). */
export const JUSTIFICATIF_ACCEPT = '.pdf,.png,.jpg,.jpeg,.webp';
export const JUSTIFICATIF_MAX_MO = 5;

let maDemande = null; // démo

const formulaire = ({ nom_structure, motif, justificatif }) => {
  const form = new FormData();
  if (nom_structure !== undefined) form.append('nom_structure', nom_structure);
  if (motif !== undefined) form.append('motif', motif);
  if (justificatif) form.append('justificatif', justificatif);
  return form;
};

/** Ma dernière demande (active ou non), ou null. */
export async function getMaDemande() {
  if (IS_DEMO) return mockResponse(maDemande, 300);
  return unwrapList(await api.get('/demandes-organisateur/'))[0] ?? null;
}

/** Dépose une demande : { nom_structure, motif, justificatif?: File }. Erreurs de validation : ApiError avec `fields`. */
export function demanderOrganisateur(payload) {
  if (IS_DEMO) {
    maDemande = { id: nextId(), nom_structure: payload.nom_structure, motif: payload.motif, justificatif_nom: payload.justificatif?.name ?? null, statut: 'en_attente', statut_label: 'En attente', date_demande: new Date().toISOString(), message_admin: '' };
    return mockResponse(maDemande, 900);
  }
  return api.post('/demandes-organisateur/', formulaire(payload));
}

/** Complète une demande active (après « Infos demandées » : elle repasse en attente). */
export function completerDemande(id, payload) {
  if (IS_DEMO) {
    maDemande = { ...maDemande, ...payload, justificatif: undefined, justificatif_nom: payload.justificatif?.name ?? maDemande.justificatif_nom, statut: 'en_attente', statut_label: 'En attente' };
    return mockResponse(maDemande, 700);
  }
  return api.patch(`/demandes-organisateur/${id}/`, formulaire(payload));
}

export function annulerDemande(id) {
  if (IS_DEMO) {
    maDemande = null;
    return mockResponse(null, 300);
  }
  return api.delete(`/demandes-organisateur/${id}/`);
}

/**
 * Ouvre le justificatif dans un nouvel onglet. Il n'a pas d'URL publique (document personnel) :
 * on le télécharge avec le jeton de connexion puis on l'affiche depuis la mémoire du navigateur.
 */
export async function ouvrirJustificatif(id) {
  if (IS_DEMO) throw new ApiError('Aperçu du justificatif indisponible en mode démo.', 400);
  const onglet = window.open('', '_blank'); // ouvert tout de suite : sinon bloqué comme pop-up
  const res = await fetch(`${API_URL}/demandes-organisateur/${id}/justificatif/`, { headers: { Authorization: `Bearer ${getTokens()?.access}` } });
  if (!res.ok) {
    onglet?.close();
    throw new ApiError(res.status === 404 ? 'Justificatif introuvable.' : 'Impossible d’ouvrir le justificatif.', res.status);
  }
  const url = URL.createObjectURL(await res.blob());
  if (onglet) onglet.location.href = url;
  else window.location.assign(url);
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/* ---------- admin ---------- */

/** params : { role, statut, search } */
export async function listUtilisateurs(params = {}) {
  if (IS_DEMO) return mockResponse(utilisateurs);
  // TODO(API): la liste est paginée (20 par page) : ajouter une pagination si l'équipe dépasse 20 comptes de test
  const data = await api.get('/utilisateurs/', { params });
  return unwrapList(data).map(versUI);
}

export async function getResumeUtilisateurs() {
  if (IS_DEMO) return mockResponse(RESUME_UTILISATEURS, 50);
  const semaine = new Date(Date.now() - 7 * 86400 * 1000).toISOString();
  const [tous, nouveaux] = await Promise.all([
    api.get('/utilisateurs/'),
    api.get('/utilisateurs/', { params: { date_inscription__gte: semaine } }),
  ]);
  return { total: tous?.count ?? unwrapList(tous).length, nouveaux_semaine: nouveaux?.count ?? null };
}

/**
 * statut : 'actif' | 'suspendu' | 'desactive'.
 * La suspension exige `confirmation: true` (US-UTIL-18) ; un admin ne peut pas changer son propre statut.
 */
export async function changerStatutUtilisateur(id, statut, confirmation = false) {
  if (IS_DEMO) {
    utilisateurs = utilisateurs.map((u) => (u.id === id ? { ...u, statut } : u));
    return mockResponse({ message: 'ok', utilisateur: utilisateurs.find((u) => u.id === id) }, 150);
  }
  const data = await api.post(`/utilisateurs/${id}/statut/`, { statut, confirmation });
  return { ...data, utilisateur: versUI(data.utilisateur) };
}

/**
 * Demandes organisateur vues par l'admin, avec l'analyse IA :
 * { id, nom_structure, motif, statut, date_demande, message_admin, a_justificatif, justificatif_nom, traite_par_nom,
 *   utilisateur: { id, email, nom_complet, ville, date_inscription, totp_actif },
 *   score_ia, analyse: null (en cours) | { score, recommandation, verifications, presentation, similaires, justificatif } }
 * params : { statut }
 */
export async function listDemandesOrganisateur(params = {}) {
  if (IS_DEMO) return mockResponse(params.statut ? demandes.filter((d) => d.statut === params.statut) : demandes);
  return unwrapList(await api.get('/demandes-organisateur/', { params }));
}

export async function getDemandeOrganisateur(id) {
  if (IS_DEMO) return mockResponse(demandes.find((d) => d.id === id), 100);
  return api.get(`/demandes-organisateur/${id}/`);
}

/** decision : 'acceptee' | 'refusee' | 'infos' ; message obligatoire pour refuser ou demander des infos. -> { message, demande } */
export async function traiterDemandeOrganisateur(id, decision, message = '') {
  if (IS_DEMO) {
    if (decision !== 'acceptee' && !message.trim()) return mockError('Expliquez votre décision au demandeur.', 400);
    demandes = demandes.map((d) => (d.id === id ? { ...d, statut: decision, message_admin: message } : d));
    return mockResponse({ message: 'ok', demande: demandes.find((d) => d.id === id) }, 300);
  }
  return api.post(`/demandes-organisateur/${id}/traiter/`, { decision, message });
}

/** Relance l'analyse IA ; la demande revient avec analyse = null (en cours). */
export function relancerAnalyse(id) {
  if (IS_DEMO) return mockResponse(demandes.find((d) => d.id === id), 300);
  return api.post(`/demandes-organisateur/${id}/analyser/`);
}
