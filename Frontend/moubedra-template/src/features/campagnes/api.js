/**
 * API du module Campagnes.
 *
 * Branché sur le back (backend/api/components/campagne) quand VITE_DEMO=false :
 *   GET    /api/campagnes/                 liste (publique : campagnes en cours)
 *   GET    /api/campagnes/<id>/            détail
 *   GET    /api/campagnes/mes-campagnes/   campagnes de l'organisateur connecté
 *   POST   /api/campagnes/                 création (brouillon)
 *   PATCH  /api/campagnes/<id>/            modification
 *   DELETE /api/campagnes/<id>/            suppression
 *   POST   /api/campagnes/<id>/publier/    brouillon -> en cours
 *   POST   /api/campagnes/<id>/cloturer/   en cours -> clôturée
 *   POST   /api/campagnes/<id>/photo/      envoi de la photo (multipart, champ `photo`)
 * Avec VITE_DEMO=true, les mêmes fonctions travaillent sur une copie des données fictives (mockData.js).
 * Les participations aux campagnes sont branchées sur /api/participations/campagnes/.
 */
import { api, IS_DEMO, unwrapList } from '../../lib/api';
import { daysLeft } from '../../lib/format';
import { mockResponse, nextId } from '../../lib/mock';
import { BESOINS, CAMPAGNES, CAMPAGNES_EN_REVUE, CATEGORIES, DETAILS, FAVORIS, MES_CAMPAGNES, ORG_DASHBOARD, POINTS_DE_CONTROLE } from './mockData';

const favoris = new Set(FAVORIS);
let enRevue = [...CAMPAGNES_EN_REVUE];

// Prédiction du succès par Machine Learning
export async function predireSucces(id, taux) {
  if (IS_DEMO) {
    throw new Error(
      'La prédiction IA nécessite une connexion au backend.'
    );
  }

  return api.post(
    `/campagnes/${id}/prediction-succes/`,
    {
      tnd_par_usd: taux,
    }
  );
}


// ========================================
// Classification automatique des campagnes
// Réservée à l'administration
// ========================================

export async function classerCampagne(
  titre,
  description
) {

  if (IS_DEMO) {

    throw new Error(
      'La classification nécessite le backend.'
    );

  }

  return api.post(

    '/campagnes/classer-campagne/',

    {
      titre,
      description,
    }

  );

}










/* ---------- données de démo modifiables (VITE_DEMO=true) ---------- */
let campagnes = CAMPAGNES.map((c) => ({ ...c }));
let mesCampagnes = MES_CAMPAGNES.map((o) => (o.etat === 'live' ? { ...CAMPAGNES.find((c) => c.id === o.id), etat: 'live' } : { ...o }));
let demoCampaignParticipations = [{
  id: 7001,
  utilisateur: 1,
  campagne: 1,
  date_demande: '2026-12-01T10:00:00+01:00',
  type: 'benevole',
  motif: 'Disponible pour aider à la distribution.',
  nom: 'Saada',
  prenom: 'Nour',
  statut: 'acceptee',
  code_qr: '3e42d906-67e8-47e1-a463-30f17dbec687',
  presence_validee: false,
  date_arrivee: null,
}];

const trouver = (id) => campagnes.find((c) => c.id === Number(id)) || mesCampagnes.find((c) => c.id === Number(id)) || null;
const majDemo = (id, patch) => {
  const maj = (c) => (c.id === Number(id) ? { ...c, ...patch } : c);
  campagnes = campagnes.map(maj);
  mesCampagnes = mesCampagnes.map(maj);
  return trouver(id);
};

/**
 * Complète une campagne du back avec les champs d'affichage absents du serializer.
 * `image` n'est volontairement pas modifiée : les pages d'édition la renvoient telle quelle au back.
 */
export const versUI = (c) =>
  c && {
    ...c,
    organisation: c.organisation || c.organisateur_nom,
    nb_donateurs: c.nb_donateurs ?? 0,
    jours_restants: c.jours_restants ?? (c.date_fin ? daysLeft(c.date_fin) : null),
    ville: c.ville ?? '',
    image_position: c.image_position || 'center',
  };

export const categorieCode = (label) => CATEGORIES.find((c) => c.label === label)?.code || 'sol';
export const getCategories = () => CATEGORIES;
export const getPointsDeControle = () => POINTS_DE_CONTROLE;

/** Liste publique des campagnes publiées (statut « en cours »). */
export async function listCampagnes() {
  
  // TODO(équipe): les campagnes clôturées (« Objectif atteint ») sont exclues de la liste publique — à confirmer
   if (IS_DEMO) return mockResponse(campagnes);

  const catalogue = new Map();
  let page = 1;
  let data;

  do {
    data = await api.get('/campagnes/', { params: { page } });

    for (const campagne of unwrapList(data)) {
      if (campagne.statut === 'en_cours') {
        catalogue.set(campagne.id, versUI(campagne));
      }
    }

    page += 1;
  } while (data?.next);

  return [...catalogue.values()];
}
export function suggererBesoins(data) {
  return api.post('/campagnes/suggerer-besoins/', data);
}



export function comparerCampagne(data) {
  return api.post('/campagnes/comparer/', data);
}
/** Détail d'une campagne (null si introuvable). */
export async function getCampagne(id) {
  if (IS_DEMO) return mockResponse(trouver(id));
  try {
    return versUI(await api.get(`/campagnes/${id}/`));
  } catch (err) {
    if (err.status === 404) return null;
    throw err;
  }
}

/**
 * Identifiant Django d'une campagne pour les participations.
 * Les campagnes viennent maintenant du back : l'identifiant affiché est déjà le bon.
 */
async function resolveCampagneId(campagneId) {
  return Number(campagneId);
}

/** Onglets Histoire / Nouvelles / Utilisation des fonds du détail (UI). */
export function getCampagneDetails(id) {
  // TODO(API): pas encore d'endpoint — les nouvelles viendront de GET /api/publications/?campagne=<id>
  //   (voir backend/api/components/publication) ; les fonds nécessitent un modèle côté back.
  return mockResponse({ campagne: Number(id), ...DETAILS });
}
function convertirBesoins(campagne) {
  if (!Array.isArray(campagne?.besoins)) return null;

  const items = campagne.besoins
    .filter(Array.isArray)
    .map(([nom, quantite]) => ({
      libelle: typeof nom === 'string' ? nom.trim() : '',
      objectif: Number(quantite),
      recu: 0,
      icone: 'package',
    }))
    .filter(({ libelle, objectif }) =>
      libelle && Number.isSafeInteger(objectif) && objectif > 0
    );

  if (!items.length) return null;

  return {
    items,
    point_collecte: campagne.point_collecte?.trim() || '',
    horaires: '',
    suiviReceptions: false,
  };
}


/** Besoins matériels d'une campagne (null si la campagne n'accepte pas de matériel). */
export async function getBesoins(id) {
  // TODO(API): le back stocke `besoins` sur la campagne ([libellé, quantité]) ; le format de l'interface
  //   (reçus, objectif, icône, point de collecte) reste à aligner — voir backend/api/components/campagne
 
  if (IS_DEMO) return mockResponse(BESOINS[Number(id)] || null, 120);
  return convertirBesoins(await getCampagne(id));
}

/* ---------- participations aux campagnes ---------- */
export function demanderParticipationCampagne(campagneId, formulaire) {
  if (!IS_DEMO) {
    return resolveCampagneId(campagneId).then((storedCampaignId) => api.post('/participations/campagnes/', {
      campagne: storedCampaignId,
      type: formulaire.type,
      motif: formulaire.motif,
      nom: formulaire.nom,
      prenom: formulaire.prenom,
      telephone: formulaire.telephone,
      cin: formulaire.cin,
      adresse: formulaire.adresse,
    }));
  }
  const participation = {
    id: nextId(),
    utilisateur: 1,
    campagne: Number(campagneId),
    date_demande: new Date().toISOString(),
    type: formulaire.type,
    motif: formulaire.motif,
    nom: formulaire.nom,
    prenom: formulaire.prenom,
    telephone: formulaire.telephone,
    cin: formulaire.cin,
    adresse: formulaire.adresse,
    statut: 'en_attente',
    code_qr: null,
    presence_validee: false,
    date_arrivee: null,
  };
  demoCampaignParticipations = [participation, ...demoCampaignParticipations];
  return mockResponse(participation, 700);
}

export function getMaParticipationCampagne(campagneId) {
  if (!IS_DEMO) {
    return resolveCampagneId(campagneId).then((storedCampaignId) => api.get('/participations/campagnes/', {
      params: { campagne: storedCampaignId },
    }).then((data) => unwrapList(data).find((p) => p.statut !== 'annulee') || null));
  }
  return mockResponse(demoCampaignParticipations.find((p) => p.campagne === Number(campagneId) && p.statut !== 'annulee') || null, 80);
}

export function annulerParticipationCampagne(id) {
  if (!IS_DEMO) {
    return api.post(`/participations/campagnes/${id}/annuler/`);
  }
  return mockResponse({ id, statut: 'annulee' }, 300);
}

export function modifierParticipationCampagne(id, formulaire) {
  if (!IS_DEMO) {
    return api.patch(`/participations/campagnes/${id}/`, formulaire);
  }
  return mockResponse({ id, ...formulaire }, 300);
}

export function listMesParticipationsCampagnes() {
  if (!IS_DEMO) {
    return api.get('/participations/campagnes/').then(async (data) => {
      const rows = unwrapList(data);
      return Promise.all(rows.map(async (p) => {
        try {
          const campagne = await api.get(`/campagnes/${p.campagne}/`);
          return { ...p, type_liste: 'campagne', evenement_detail: {
            id: campagne.id,
            titre: campagne.titre,
            lieu: campagne.ville || 'Lieu à confirmer',
            date_evenement: campagne.date_fin,
            statut: campagne.statut,
          } };
        } catch {
          return { ...p, type_liste: 'campagne' };
        }
      }));
    });
  }
  return mockResponse(demoCampaignParticipations.map((p) => {
    const campagne = trouver(p.campagne);
    return {
      ...p,
      type_liste: 'campagne',
      evenement_detail: campagne ? {
        id: campagne.id,
        titre: campagne.titre,
        lieu: campagne.ville || 'Lieu à confirmer',
        date_evenement: campagne.date_fin,
        statut: campagne.statut,
      } : undefined,
    };
  }));
}

/** Organisateur : demandes de participation reçues sur ses campagnes, filtrables par statut et date. */
export function listDemandesRecuesCampagnes(params = {}) {
  if (IS_DEMO) return mockResponse(demoCampaignParticipations
    .filter((p) => !params.statut || p.statut === params.statut)
    .filter((p) => !params.date_demande__date__gte || p.date_demande.slice(0, 10) >= params.date_demande__date__gte)
    .filter((p) => !params.date_demande__date__lte || p.date_demande.slice(0, 10) <= params.date_demande__date__lte)
    .map((p) => ({ ...p, type_liste: 'campagne', id_liste: `campagne-${p.id}`, campagne_detail: trouver(p.campagne) })));
  return api.get('/participations/campagnes/', { params }).then((data) =>
    Promise.all(unwrapList(data).map(async (p) => {
      try {
        return { ...p, type_liste: 'campagne', campagne_detail: await api.get(`/campagnes/${p.campagne}/`) };
      } catch {
        return { ...p, type_liste: 'campagne' };
      }
    })),
  );
}

/** decision : 'acceptee' | 'refusee' */
export function traiterParticipationCampagne(id, decision) {
  if (IS_DEMO) {
    demoCampaignParticipations = demoCampaignParticipations.map((p) => (
      p.id === Number(id)
        ? { ...p, statut: decision, code_qr: decision === 'acceptee' ? (p.code_qr || crypto.randomUUID()) : null }
        : p
    ));
    return mockResponse(demoCampaignParticipations.find((p) => p.id === Number(id)) || { id, statut: decision }, 200);
  }
  return api.post(`/participations/campagnes/${id}/traiter/`, { statut: decision });
}

export async function getParticipationQrCodeCampagne(id) {
  if (IS_DEMO) {
    const participation = demoCampaignParticipations.find((p) => p.id === Number(id));
    if (!participation || participation.statut !== 'acceptee') throw new Error('QR code indisponible.');
    const campagne = trouver(participation.campagne);
    return {
      code_qr: participation.code_qr,
      campagne: campagne?.titre,
      date_debut: campagne?.date_debut,
      date_fin: campagne?.date_fin,
      lieu: campagne?.point_collecte || campagne?.ville,
      participant: `${participation.prenom} ${participation.nom}`.trim(),
    };
  }
  return api.get(`/participations/campagnes/${id}/qr_code/`);
}

export async function verifyParticipationQrCampagne(code_qr) {
  if (IS_DEMO) {
    const participation = demoCampaignParticipations.find((p) => p.code_qr === String(code_qr));
    if (!participation) return { valide: false, detail: 'Code QR introuvable.' };
    if (participation.date_arrivee) return { valide: false, detail: 'La présence de ce participant a déjà été enregistrée.' };
    participation.date_arrivee = new Date().toISOString();
    participation.presence_validee = true;
    return {
      valide: true,
      participation: { ...participation },
      date_arrivee: participation.date_arrivee,
      message: `Présence confirmée pour ${participation.prenom} ${participation.nom}`,
    };
  }
  return api.post('/participations/campagnes/verify-qr/', { code_qr });
}

export async function listPresencesCampagnes(params = {}) {
  if (IS_DEMO) {
    return mockResponse(demoCampaignParticipations
      .filter((p) => p.date_arrivee && (!params.campagne || p.campagne === Number(params.campagne)))
      .map((p) => ({
        ...p,
        type_liste: 'campagne',
        participant_nom: `${p.prenom} ${p.nom}`.trim(),
        campagne_detail: trouver(p.campagne),
      })));
  }
  const data = await api.get('/participations/campagnes/presences/', { params });
  return Promise.all(unwrapList(data).map(async (p) => ({
    ...p,
    type_liste: 'campagne',
    participant_nom: p.utilisateur_nom || `${p.prenom} ${p.nom}`.trim(),
    campagne_detail: await api.get(`/campagnes/${p.campagne}/`),
  })));
}

/** Toutes les campagnes qui acceptent du matériel → { [id]: besoins } */
export  async function listBesoins() {
  // TODO(API): idem getBesoins
  if (IS_DEMO) return mockResponse(BESOINS, 120);

  const catalogue = await listCampagnes();

  return Object.fromEntries(
    catalogue
      .map((campagne) => [campagne.id, convertirBesoins(campagne)])
      .filter(([, besoins]) => besoins !== null)
  );
}

/* ---------- favoris (UI) ---------- */
export function listFavoris() {
  // TODO(API): pas encore d'endpoint favoris côté back
  return mockResponse([...favoris], 50);
}
export function toggleFavori(id) {
  // TODO(API): pas encore d'endpoint favoris côté back
  favoris.has(id) ? favoris.delete(id) : favoris.add(id);
  return mockResponse(favoris.has(id), 50);
}

/* ---------- espace organisateur ---------- */

/** Campagnes de l'organisateur connecté. */
export async function listMesCampagnes() {
  if (IS_DEMO) return mockResponse(mesCampagnes);

  const campagnes = new Map();
  let page = 1;
  let data;

  do {
    data = await api.get('/campagnes/mes-campagnes/', { params: { page } });

    for (const campagne of unwrapList(data)) {
      campagnes.set(campagne.id, versUI(campagne));
    }

    page += 1;
  } while (data?.next);

  return [...campagnes.values()];
}

/** Création d'une campagne (statut « brouillon »). data : champs du formulaire de l'assistant. */
export async function createCampagne(data) {
  if (IS_DEMO) {
    const creee = { ...data, id: nextId(), montant_collecte: '0.000', objectif_montant: String(data.objectif_montant), statut: 'brouillon', etat: 'draft', nb_donateurs: 0 };
    mesCampagnes = [creee, ...mesCampagnes];
    return mockResponse(creee, 900);
  }
  return api.post('/campagnes/', data);
}

export async function updateCampagne(id, data) {
  if (IS_DEMO) return mockResponse(majDemo(id, data), 500);
  return api.patch(`/campagnes/${id}/`, data);
}

/** Formats et taille acceptés pour la photo d'une campagne (mêmes règles que le back). */
export const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
export const PHOTO_TAILLE_MAX = 5 * 1024 * 1024;

/** Message d'erreur si le fichier ne convient pas, sinon ''. */
export function verifierPhoto(file) {
  if (!file) return 'Aucun fichier sélectionné.';
  if (!PHOTO_TYPES.includes(file.type)) return 'Formats acceptés : JPG, PNG ou WebP.';
  if (file.size > PHOTO_TAILLE_MAX) return 'La photo ne doit pas dépasser 5 Mo.';
  return '';
}

/** Envoie (ou remplace) la photo d'une campagne. Renvoie la campagne mise à jour (`image` = URL de la photo). */
export async function uploadPhotoCampagne(id, file) {
  if (IS_DEMO) return mockResponse(majDemo(id, { image: URL.createObjectURL(file) }), 700);
  const form = new FormData();
  form.append('photo', file);
  return api.post(`/campagnes/${id}/photo/`, form);
}

export async function deleteCampagne(id) {
  if (IS_DEMO) {
    campagnes = campagnes.filter((c) => c.id !== Number(id));
    mesCampagnes = mesCampagnes.filter((c) => c.id !== Number(id));
    return mockResponse(null, 300);
  }
  return api.delete(`/campagnes/${id}/`);
}

export async function publierCampagne(id) {
  if (IS_DEMO) return mockResponse(majDemo(id, { statut: 'en_cours' }), 300);
  return api.post(`/campagnes/${id}/publier/`, {});
}

export async function cloturerCampagne(id) {
  if (IS_DEMO) return mockResponse(majDemo(id, { statut: 'cloturee' }), 300);
  return api.post(`/campagnes/${id}/cloturer/`, {});
}

export function getOrgDashboard() {
  // TODO(API): agrégats à calculer depuis GET /api/dons/, /api/participations/evenements/ — pas d'endpoint dédié
  return mockResponse(ORG_DASHBOARD);
}

/* ---------- administration ---------- */

/** Toutes les campagnes, tous statuts confondus (page admin « Gestion des campagnes »). */
export async function listToutesCampagnes() {
  if (IS_DEMO) {
    const ids = new Set(campagnes.map((c) => c.id));
    return mockResponse([
      ...campagnes,
      ...mesCampagnes.filter((c) => !ids.has(c.id)),
    ]);
  }

  const catalogue = new Map();
  let page = 1;
  let data;

  do {
    data = await api.get('/campagnes/', { params: { page } });

    for (const campagne of unwrapList(data)) {
      catalogue.set(campagne.id, versUI(campagne));
    }

    page += 1;
  } while (data?.next);

  return [...catalogue.values()];
}

export function listCampagnesEnRevue() {
  // TODO(API): remplacer par GET /api/campagnes/?statut=brouillon — voir backend/api/components/campagne
  return mockResponse(enRevue);
}

/** decision : 'publier' | 'corriger' | 'refuser' */
export function deciderRevue(id, decision) {
  // TODO(API): remplacer par POST /api/campagnes/<id>/publier/ (publier) — voir backend/api/components/campagne
  enRevue = enRevue.filter((c) => c.id !== id);
  return mockResponse({ id, decision }, 400);
}



//pour le GPS 

export async function estimerTrajetCampagne(depart, destination, signal) {
  const points = [depart, destination]
    .map(([longitude, latitude]) => `${longitude},${latitude}`)
    .join(';');

  const reponse = await fetch(
    `https://routing.openstreetmap.de/routed-car/route/v1/driving/${points}?overview=false`,
    { signal, credentials: 'omit', referrerPolicy: 'no-referrer' }
  );

  if (!reponse.ok) {
    throw new Error('Le service de trajet est indisponible. Réessayez plus tard.');
  }

  const data = await reponse.json();
  const trajet = data.routes?.[0];

  if (!Number.isFinite(trajet?.duration) || !Number.isFinite(trajet?.distance)) {
    throw new Error('Aucun trajet en voiture trouvé entre ces deux points.');
  }

  return {
    secondes: trajet.duration,
    metres: trajet.distance,
  };
}


// ======================================================
// Jumeau numérique intelligent
// ======================================================

export function simulerCampagne(id, params) {

  return api.post(
    `/campagnes/${id}/simuler/`,
    params
  );

}