/**
 * API du module Dons (argent + matériel).
 *
 * Dons en argent branchés sur le back quand VITE_DEMO=false (backend/api/components/don, travail de May) :
 *   POST /api/dons/                     { campagne, montant, mode_paiement } -> don « en attente »
 *   GET  /api/dons/?perimetre=mes       mes dons · ?perimetre=recus : dons reçus sur mes campagnes
 *   POST /api/dons/<id>/annuler/        le donateur annule un don en attente
 *   POST /api/dons/<id>/verifier/       { statut: 'confirme' | 'refuse' } par l'organisateur
 * Le don matériel n'a pas encore de modèle côté back : il reste en données fictives.
 */
import { IS_DEMO, api, unwrapList } from '../../lib/api';
import { mockResponse, nextId } from '../../lib/mock';
import {
  CRENEAUX,
  DEPOTS_ATTENDUS,
  DONATEURS_CAMPAGNE,
  DONS_RECUS,
  MES_DONS,
  MES_DONS_MATERIELS,
  MODES_PAIEMENT,
  RESUME_DONS_RECUS,
  RESUME_MES_DONS,
} from './mockData';

let mesDons = [...MES_DONS];
let mesDonsMateriels = [...MES_DONS_MATERIELS];
let donsRecus = [...DONS_RECUS];

export const getModesPaiement = () => MODES_PAIEMENT;
export const getCreneaux = () => CRENEAUX;

/* ---------- don en argent ---------- */

/** payload : { campagne, montant, mode_paiement, anonyme, recurrent, frais } */
export function creerDon(payload) {
  if (!IS_DEMO) {
    return api.post('/dons/', { campagne: payload.campagne, montant: Number(payload.montant).toFixed(3), mode_paiement: payload.mode_paiement });
  }
  const don = {
    id: nextId(),
    donateur: 1,
    campagne: payload.campagne,
    montant: Number(payload.montant).toFixed(3),
    date_don: new Date().toISOString(),
    mode_paiement: payload.mode_paiement,
    statut: payload.mode_paiement === 'carte' ? 'confirme' : 'en_attente',
    reference_paiement: 'MBD-2611-4821',
    recurrent: !!payload.recurrent,
  };
  mesDons = [don, ...mesDons];
  return mockResponse(don, 1100);
}

export async function listMesDons() {
  if (IS_DEMO) return mockResponse(mesDons);
  return unwrapList(await api.get('/dons/', { params: { perimetre: 'mes' } }));
}

/** Résumé calculé depuis mes dons : total confirmé de l'année, nombre de dons, de campagnes et de reçus. */
export async function getResumeMesDons() {
  if (IS_DEMO) return mockResponse(RESUME_MES_DONS, 80);
  const dons = await listMesDons();
  const annee = new Date().getFullYear();
  const confirmes = dons.filter((d) => d.statut === 'confirme');
  return {
    total_annee: confirmes.filter((d) => new Date(d.date_don).getFullYear() === annee).reduce((t, d) => t + Number(d.montant), 0),
    nb_dons: dons.filter((d) => d.statut !== 'annule').length,
    nb_campagnes: new Set(dons.map((d) => d.campagne)).size,
    nb_recus: confirmes.length,
  };
}

/** Le donateur annule un don encore en attente. */
export function annulerDon(id) {
  if (IS_DEMO) {
    mesDons = mesDons.map((d) => (d.id === id ? { ...d, statut: 'annule' } : d));
    return mockResponse({ id, statut: 'annule' }, 300);
  }
  return api.post(`/dons/${id}/annuler/`, {});
}

/** Derniers donateurs d'une campagne. */
export function listDonateursCampagne(campagneId) { // eslint-disable-line no-unused-vars
  // TODO(API): remplacer par GET /api/dons/?campagne=<id> — voir backend/api/components/don
  return mockResponse(DONATEURS_CAMPAGNE);
}

/* ---------- don matériel (UI) ---------- */

/** payload : { campagne, quantites, etat, remise, creneau } */
export function creerDonMateriel(payload) {
  // TODO(API): pas encore de modèle « don matériel » côté back (à créer dans backend/api/components/don)
  const don = { id: nextId(), campagne: payload.campagne, quantites: payload.quantites, remise: payload.remise, etape: 0, code: 'MAT-SFX-0482' };
  mesDonsMateriels = [don, ...mesDonsMateriels];
  return mockResponse(don, 900);
}

export function listMesDonsMateriels() {
  // TODO(API): pas encore d'endpoint — voir creerDonMateriel
  return mockResponse(mesDonsMateriels);
}

/* ---------- espace organisateur ---------- */

export async function listDonsRecus() {
  if (IS_DEMO) return mockResponse(donsRecus);
  return unwrapList(await api.get('/dons/', { params: { perimetre: 'recus' } }));
}

/** Collecte confirmée et dons à vérifier calculés depuis le back ; les chiffres matériels restent fictifs. */
export async function getResumeDonsRecus() {
  if (IS_DEMO) return mockResponse(RESUME_DONS_RECUS, 80);
  const dons = await listDonsRecus();
  return {
    ...RESUME_DONS_RECUS,
    collecte: dons.filter((d) => d.statut === 'confirme').reduce((t, d) => t + Number(d.montant), 0),
    d17_a_verifier: dons.filter((d) => d.statut === 'en_attente').length,
  };
}

/** L'organisateur confirme (décision 'confirme') ou refuse ('refuse') un don en attente. */
export function verifierDon(id, decision) {
  if (IS_DEMO) {
    donsRecus = donsRecus.map((d) => (d.id === id ? { ...d, statut: decision } : d));
    return mockResponse({ id, statut: decision }, 300);
  }
  return api.post(`/dons/${id}/verifier/`, { statut: decision });
}

/** Confirme un paiement reçu (raccourci de verifierDon). */
export const confirmerDon = (id) => verifierDon(id, 'confirme');

export function listDepotsAttendus() {
  // TODO(API): pas encore d'endpoint — voir creerDonMateriel
  return mockResponse(DEPOTS_ATTENDUS);
}

export function receptionnerDepot(id) {
  // TODO(API): pas encore d'endpoint — voir creerDonMateriel
  return mockResponse({ id }, 300);
}
