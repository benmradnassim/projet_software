import { ApiError, IS_DEMO, api, getTokens } from '../../lib/api';
import { mockResponse } from '../../lib/mock';
import { EMAIL_EXISTANT, GOUVERNORATS, PRES_DE_CHEZ_VOUS } from './mockData';

/**
 * Connexion JWT.
 * POST /api/auth/connexion/  { email, password }  ->  { access, refresh }
 * Voir backend/config/urls.py (TokenObtainPairView).
 */
export function connexion({ email, password }) {
  return api.post('/auth/connexion/', { email, password }, { auth: false });
}

const ROLE_SOUS_TITRE = { citoyen: 'Citoyen·ne', utilisateur: 'Citoyen·ne', organisateur: 'Organisateur', admin: 'Administrateur' };

/** Complète le profil renvoyé par le back avec les champs d'affichage de l'interface. */
export const profilVersUI = (u) => ({
  ...u,
  prenom: u.prenom || u.first_name,
  nom_complet: u.nom_complet || [u.prenom || u.first_name, u.nom || u.last_name].filter(Boolean).join(' ') || u.email,
  sous_titre: u.sous_titre || [u.nom_organisation || ROLE_SOUS_TITRE[u.role], u.ville].filter(Boolean).join(' · '),
});

/**
 * Profil de l'utilisateur connecté.
 * GET /api/utilisateurs/moi/ — voir backend/api/components/utilisateur (ProfilSerializer)
 */
export async function getProfil() {
  if (!getTokens()?.access) throw new ApiError('Session invalide.', 401);
  return profilVersUI(await api.get('/utilisateurs/moi/'));
}

/**
 * Inscription.
 * POST /api/auth/inscription/ { email, password, nom, prenom, telephone, ville }
 *   -> { message, utilisateur } ; e-mail déjà utilisé : erreur 400 sur le champ `email`.
 * Voir backend/api/views_common.py (register) et InscriptionSerializer.
 * Compte « Association » : `nom_structure` et `motif_organisateur` créent en plus la demande organisateur (analysée par l'IA).
 */
export function inscription(payload) {
  if (IS_DEMO) {
    // Démo : simule POST /api/auth/inscription/ (voir backend/api/views_common.py).
    if (payload.email?.toLowerCase() === EMAIL_EXISTANT) {
      return Promise.reject(new ApiError('Un compte existe déjà avec cet e-mail.', 400, { email: 'Un compte existe déjà avec cet e-mail.' }));
    }
    return mockResponse({ id: 99, email: payload.email, nom: payload.nom, prenom: payload.prenom, ville: payload.ville }, 1000);
  }
  return api.post('/auth/inscription/', payload, { auth: false });
}

/** Vérifie si un e-mail est déjà utilisé (démo uniquement ; le back renvoie l'erreur à l'inscription). */
export const emailDejaUtilise = (email) => email.toLowerCase() === EMAIL_EXISTANT;

/** Listes de référence pour les formulaires (statiques). */
export const getGouvernorats = () => GOUVERNORATS;
export const getPresDeChezVous = (ville) => PRES_DE_CHEZ_VOUS[ville];

/* ---------- sécurité du compte (voir backend/api/components/utilisateur/securite.py) ---------- */

/**
 * Connexion, étape 2 (si la double authentification est activée).
 * POST /api/auth/connexion/2fa/ { jeton_2fa, code } -> { access, refresh }
 */
export function connexion2fa({ jeton_2fa, code }) {
  return api.post('/auth/connexion/2fa/', { jeton_2fa, code }, { auth: false });
}

/** POST /api/auth/mot-de-passe-oublie/ { email } -> { message } (même réponse que le compte existe ou non). */
export function motDePasseOublie(email) {
  if (IS_DEMO) return mockResponse({ message: 'Si un compte correspond à cette adresse, un e-mail vient de lui être envoyé.' }, 700);
  return api.post('/auth/mot-de-passe-oublie/', { email }, { auth: false });
}

/** POST /api/auth/reinitialiser-mot-de-passe/ { uid, jeton, nouveau_mot_de_passe, confirmation } -> { message } */
export function reinitialiserMotDePasse(payload) {
  if (IS_DEMO) return mockResponse({ message: 'Mot de passe réinitialisé. Vous pouvez maintenant vous connecter.' }, 700);
  return api.post('/auth/reinitialiser-mot-de-passe/', payload, { auth: false });
}

/** POST /api/auth/verifier-email/ { jeton } -> { message } ; lien invalide ou expiré : erreur 400. */
export function verifierEmail(jeton) {
  if (IS_DEMO) return mockResponse({ message: 'Adresse e-mail vérifiée : votre compte est activé.' }, 700);
  return api.post('/auth/verifier-email/', { jeton }, { auth: false });
}

/** POST /api/auth/renvoyer-verification/ { email } -> { message } */
export function renvoyerVerification(email) {
  if (IS_DEMO) return mockResponse({ message: 'Si un compte correspond à cette adresse, un e-mail vient de lui être envoyé.' }, 700);
  return api.post('/auth/renvoyer-verification/', { email }, { auth: false });
}

/* ---------- connexion par le visage (voir backend/api/components/utilisateur/visage.py) ---------- */

/**
 * Étape 1 : défi. POST /api/utilisateurs/visage/defi/ { email } -> { jeton, direction: 'gauche'|'droite', duree }
 * La réponse est la même que l'adresse ait un compte ou non.
 */
export function defiVisage(email) {
  if (IS_DEMO) return mockResponse({ jeton: 'demo', direction: Math.random() < 0.5 ? 'gauche' : 'droite', duree: 120 }, 300);
  return api.post('/utilisateurs/visage/defi/', { email }, { auth: false });
}

/**
 * Étape 2 : POST /api/utilisateurs/visage/connexion/ { jeton, images: [de face, tête tournée] }
 *   -> { access, refresh } ou { 2fa_requise, jeton_2fa, methode: 'totp' }.
 * Codes d'erreur : visage_non_reconnu, defi_non_releve, defi_expire, visage_appareil_inconnu, aucun_visage…
 */
export function connexionVisage({ jeton, images }) {
  return api.post('/utilisateurs/visage/connexion/', { jeton, images }, { auth: false });
}
