/**
 * API du module Dons (argent + matériel).
 * Le mode démo garde des exemples modifiables; sinon les dons sont persistés par l'API.
 */
import { api, IS_DEMO, unwrapList } from '../../lib/api';
import { mockResponse, nextId } from '../../lib/mock';
import { BESOINS, CAMPAGNES } from '../campagnes/mockData';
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
let depots = [...DEPOTS_ATTENDUS];

export const getModesPaiement = () => MODES_PAIEMENT;
export const getCreneaux = () => CRENEAUX;

async function chargerToutesLesPages(path, params = {}) {
  const rows = [];
  let page = 1;
  let hasNext = true;
  while (hasNext) {
    const response = await api.get(path, { params: { ...params, page } });
    rows.push(...unwrapList(response));
    hasNext = Boolean(response?.next);
    page += 1;
  }
  return rows;
}

const dateISO = (value) => String(value || '').slice(0, 10);
const parEcheance = (a, b) => a.date_fin.localeCompare(b.date_fin) || a.id - b.id;
const allocationMessage = (campaign) => campaign
  ? `Don affecté à la campagne « ${campaign.titre} ».`
  : 'Aucune campagne prioritaire ne répond actuellement aux besoins; don conservé en attente.';

function campagneArgentPrioritaire(montant) {
  const today = dateISO(new Date().toISOString());
  return CAMPAGNES
    .filter((campaign) => campaign.statut === 'en_cours'
      && campaign.date_fin >= today
      && Number(campaign.objectif_montant) > Number(campaign.montant_collecte)
      && Number(campaign.objectif_montant) - Number(campaign.montant_collecte) >= Number(montant))
    .sort(parEcheance)[0] || null;
}

function campagneMaterielPrioritaire(articles) {
  const today = dateISO(new Date().toISOString());
  return CAMPAGNES
    .filter((campaign) => campaign.statut === 'en_cours' && campaign.date_fin >= today)
    .sort(parEcheance)
    .find((campaign) => {
      const needs = BESOINS[campaign.id]?.items || [];
      return articles.every((line) => {
        const need = needs.find((item) => item.libelle.trim().toLocaleLowerCase('fr') === line.article.trim().toLocaleLowerCase('fr'));
        return need && Number(need.objectif) - Number(need.recu) >= line.quantite;
      });
    }) || null;
}

function versDepot(don) {
  const lignes = don.articles || [];
  return {
    ...don,
    donateur_nom: don.donateur_nom || 'Vous',
    articles: lignes.map((row) => `${row.quantite} ${row.article}`).join(', '),
    articles_lignes: lignes,
    quand: don.date_don ? new Date(don.date_don).toLocaleDateString('fr-FR') : don.creneau || '',
    date_depot: dateISO(don.date_don),
    reference: don.code,
    code: don.code,
    recu: don.statut === 'confirme',
    quantite: don.quantite ?? don.quantite_total ?? lignes.reduce((total, row) => total + Number(row.quantite || 0), 0),
  };
}

/* ---------- don en argent ---------- */

/** payload : { campagne, montant, mode_paiement, affectation_automatique, anonyme, recurrent, frais } */
export async function creerDon(payload) {
  if (!IS_DEMO) {
    return api.post('/dons/', {
      campagne: payload.affectation_automatique ? null : payload.campagne,
      montant: Number(payload.montant).toFixed(3),
      mode_paiement: payload.mode_paiement,
      affectation_automatique: !!payload.affectation_automatique,
    });
  }

  const campaign = payload.affectation_automatique
    ? campagneArgentPrioritaire(payload.montant)
    : CAMPAGNES.find((item) => Number(item.id) === Number(payload.campagne));
  const don = {
    id: nextId(),
    donateur: 1,
    campagne: campaign?.id ?? null,
    campagne_titre: campaign?.titre || null,
    categorie: campaign?.categorie || null,
    affectation_automatique: !!payload.affectation_automatique,
    affectation_message: payload.affectation_automatique ? allocationMessage(campaign) : '',
    montant: Number(payload.montant).toFixed(3),
    date_don: new Date().toISOString(),
    mode_paiement: payload.mode_paiement,
    statut: payload.mode_paiement === 'carte' && campaign ? 'confirme' : 'en_attente',
    reference_paiement: `MBD-${Date.now()}`,
    recurrent: !!payload.recurrent,
  };
  mesDons = [don, ...mesDons];
  if (campaign) {
    donsRecus = [{
      ...don,
      donateur_nom: 'Nour S.',
    }, ...donsRecus];
  }
  return mockResponse(don, 600);
}

export async function listMesDons() {
  if (IS_DEMO) return mockResponse(mesDons);
  return chargerToutesLesPages('/dons/');
}

export function getResumeMesDons() {
  return mockResponse(RESUME_MES_DONS, 80);
}

/** Derniers donateurs d'une campagne. */
export function listDonateursCampagne(campagneId) { // eslint-disable-line no-unused-vars
  return mockResponse(DONATEURS_CAMPAGNE);
}

/* ---------- don matériel ---------- */

export async function creerDonMateriel(payload) {
  const articles = payload.articles || (payload.quantites || [])
    .map((quantite, index) => ({ article: payload.besoins?.[index]?.libelle, quantite }))
    .filter((line) => line.article && line.quantite > 0);

  if (!IS_DEMO) {
    return api.post('/dons-materiels/', {
      campagne: payload.affectation_automatique ? null : payload.campagne,
      articles,
      etat: payload.etat,
      remise: payload.remise,
      creneau: payload.creneau,
      affectation_automatique: !!payload.affectation_automatique,
    });
  }

  const campaign = payload.affectation_automatique
    ? campagneMaterielPrioritaire(articles)
    : CAMPAGNES.find((item) => Number(item.id) === Number(payload.campagne));
  const don = {
    id: nextId(),
    donateur: 1,
    campagne: campaign?.id ?? null,
    campagne_titre: campaign?.titre || null,
    categorie: campaign?.categorie || null,
    articles,
    quantites: payload.quantites || [],
    etat: payload.etat,
    remise: payload.remise,
    creneau: payload.creneau,
    date_don: new Date().toISOString(),
    statut: 'en_attente',
    etape: 0,
    code: `MAT-${Date.now().toString(36).toUpperCase()}`,
    affectation_automatique: !!payload.affectation_automatique,
    affectation_message: payload.affectation_automatique ? allocationMessage(campaign) : '',
  };
  mesDonsMateriels = [don, ...mesDonsMateriels];
  depots = [versDepot(don), ...depots];
  return mockResponse(don, 600);
}

export async function listMesDonsMateriels() {
  if (IS_DEMO) return mockResponse(mesDonsMateriels);
  const rows = await chargerToutesLesPages('/dons-materiels/');
  return rows.map((don) => {
    const needs = BESOINS[don.campagne]?.items || [];
    return {
      ...don,
      etape: don.statut === 'confirme' ? 1 : 0,
      quantites: needs.map((need) => don.articles
        .filter((line) => line.article.toLocaleLowerCase('fr') === need.libelle.toLocaleLowerCase('fr'))
        .reduce((total, line) => total + line.quantite, 0)),
    };
  });
}

/* ---------- espace organisateur ---------- */

export async function listDonsRecus(filters = {}) {
  if (IS_DEMO) return mockResponse(donsRecus);
  return chargerToutesLesPages('/dons/', filters);
}

export async function getResumeDonsRecus() {
  if (IS_DEMO) return mockResponse(RESUME_DONS_RECUS, 80);
  const [cash, material] = await Promise.all([
    chargerToutesLesPages('/dons/'),
    chargerToutesLesPages('/dons-materiels/'),
  ]);
  return {
    collecte: cash
      .filter((don) => don.statut === 'confirme')
      .reduce((total, don) => total + Number(don.montant), 0),
    d17_a_verifier: cash.filter((don) => don.statut === 'en_attente' && don.mode_paiement === 'd17').length,
    articles_recus: material
      .filter((don) => don.statut === 'confirme')
      .reduce((total, don) => total + Number(don.quantite_total || 0), 0),
    depots_attendus: material.filter((don) => don.statut === 'en_attente').length,
  };
}

export async function confirmerDon(id, commentaire = '') {
  if (!IS_DEMO) return api.post(`/dons/${id}/verifier/`, { conforme: true, commentaire });
  donsRecus = donsRecus.map((don) => (don.id === id ? { ...don, statut: 'confirme' } : don));
  return mockResponse({ id, statut: 'confirme' }, 300);
}

export async function listDepotsAttendus(filters = {}) {
  if (IS_DEMO) return mockResponse(depots);
  return (await chargerToutesLesPages('/dons-materiels/', filters)).map(versDepot);
}

export async function receptionnerDepot(id, commentaire = '') {
  if (!IS_DEMO) return api.post(`/dons-materiels/${id}/verifier/`, { conforme: true, commentaire });
  depots = depots.map((depot) => (depot.id === id ? { ...depot, recu: true } : depot));
  return mockResponse({ id, statut: 'confirme' }, 300);
}
