import { api, IS_DEMO, unwrapList } from "../../lib/api";
import { ago } from "../../lib/mock";
import {
  listDemandesRecuesCampagnes,
  listPresencesCampagnes,
  traiterParticipationCampagne,
  verifyParticipationQrCampagne,
} from "../campagnes";
import { DEMANDES_RECUES, EVENEMENTS, MES_PARTICIPATIONS } from "./mockData";

/* ---------- données de démo (VITE_DEMO=true) ---------- */
const DEMO_USER = 1; // Nour Saada par défaut dans les données fictives
const DEMO_ROLE_IDS = { citoyen: 1, organisateur: 2, admin: 3 };
const DEMO_ROLE_NAMES = {
  1: { nom: "Nour Saada", org: "" },
  2: { nom: "Marwa Ltifi", org: "Main dans la Main" },
  3: { nom: "Admin moubedra", org: "" },
};

function getCurrentDemoUser() {
  let role = "citoyen";
  try {
    role = localStorage.getItem("moubedra.demoRole") || "citoyen";
  } catch {
    /* stockage indisponible */
  }
  const id = DEMO_ROLE_IDS[role] || DEMO_USER;
  const info = DEMO_ROLE_NAMES[id] || DEMO_ROLE_NAMES[DEMO_USER];
  return { id, role, ...info };
}

const COORDS_DEMO = { telephone: "+216 22 333 444", cin: "12345678", adresse: "12 rue Habib Bourguiba, Tunis" };
const avecTitre = (p) => {
  const e = EVENEMENTS.find((x) => x.id === p.evenement);
  return { ...p, evenement_titre: e?.titre, evenement_date: e?.date_evenement, evenement_lieu: e?.lieu };
};
let demoEvents = EVENEMENTS.map((e) => ({ ...e, ma_participation: null }));
let demoParticipations = [
  ...MES_PARTICIPATIONS.map((p) => avecTitre({ ...p, utilisateur_nom: "Nour Saada", prenom: "Nour", nom: "Saada", ...COORDS_DEMO })),
  ...DEMANDES_RECUES.map((p, i) => {
    const [prenom, ...nom] = p.utilisateur_nom.split(" ");
    return avecTitre({ ...p, utilisateur: 100 + i, prenom, nom: nom.join(" "), date_demande: ago({ h: i + 1 }), motif: p.motif.replace(/[«»]/g, "").trim(), type: "benevole", code_qr: null, ...COORDS_DEMO });
  }),
];
let demoNextEventId = 1000;
let demoNextPartId = 5000;

function nowIso() { return new Date().toISOString(); }

function demoEventDetail(id) {
  const e = demoEvents.find((item) => item.id === Number(id));
  return e ? withDemoParticipation(e) : null;
}

function withDemoParticipation(event) {
  const u = getCurrentDemoUser();
  const mine = demoParticipations.find(
    (p) => p.evenement === event.id && p.utilisateur === u.id && p.statut !== "annulee"
  );
  return {
    ...event,
    ma_participation: mine
      ? {
          id: mine.id,
          statut: mine.statut,
          code_qr: mine.statut === "acceptee" ? mine.code_qr : null,
          raison: mine.raison || "",
        }
      : null,
  };
}

export async function listEvenements(params = {}) {
  if (IS_DEMO) {
    let list = demoEvents.map(withDemoParticipation);
    if (params.search) {
      const q = params.search.toLowerCase();
      list = list.filter((e) => [e.titre, e.description, e.lieu, e.ville].some((v) => (v || "").toLowerCase().includes(q)));
    }
    if (params.statut) list = list.filter((e) => e.statut === params.statut);
    if (params.ville) list = list.filter((e) => (e.ville || "").toLowerCase() === params.ville.toLowerCase());
    return list;
  }
  const data = await api.get("/evenements/", { params });
  return unwrapList(data);
}

export async function getEvenement(id) {
  if (IS_DEMO) return demoEventDetail(id);
  return api.get(`/evenements/${id}/`);
}

export async function createEvenement(formData) {
  if (IS_DEMO) {
    const obj = Object.fromEntries(formData.entries());
    const u = getCurrentDemoUser();
    const event = {
      id: demoNextEventId++,
      organisateur: obj.organisateur ? Number(obj.organisateur) : u.id,
      organisateur_nom: obj.organisateur_nom || u.org || u.nom || "Organisateur démo",
      campagne: obj.campagne || null,
      campagne_titre: null,
      titre: obj.titre || "",
      description: obj.description || "",
      date_evenement: obj.date_evenement,
      lieu: obj.lieu || "",
      ville: obj.ville || "",
      capacite: Number(obj.capacite || 0),
      image: obj.image instanceof File ? URL.createObjectURL(obj.image) : "",
      statut: "planifie",
      nb_participants: 0,
      ma_participation: null,
    };
    demoEvents = [event, ...demoEvents];
    return event;
  }
  return api.post("/evenements/", formData);
}

export async function updateEvenement(id, formData) {
  if (IS_DEMO) {
    demoEvents = demoEvents.map((e) => {
      if (e.id !== Number(id)) return e;
      const obj = Object.fromEntries(formData.entries());
      return {
        ...e,
        ...obj,
        capacite: obj.capacite ? Number(obj.capacite) : e.capacite,
        image: obj.image instanceof File ? URL.createObjectURL(obj.image) : e.image,
      };
    });
    return demoEventDetail(id);
  }
  return api.patch(`/evenements/${id}/`, formData);
}

export async function deleteEvenement(id) {
  if (IS_DEMO) {
    demoEvents = demoEvents.filter((e) => e.id !== Number(id));
    demoParticipations = demoParticipations.filter((p) => p.evenement !== Number(id));
    return null;
  }
  return api.delete(`/evenements/${id}/`);
}

export async function listParticipations(params = {}) {
  if (IS_DEMO) {
    const u = getCurrentDemoUser();
    let list = [...demoParticipations];
    if (params.perimetre === "mes") list = list.filter((p) => p.utilisateur === u.id);
    if (params.perimetre === "recues") {
      const myEventIds = new Set(demoEvents.filter((e) => Number(e.organisateur) === u.id).map((e) => e.id));
      list = list.filter((p) => myEventIds.has(p.evenement) && p.utilisateur !== u.id);
    }
    if (params.evenement) list = list.filter((p) => p.evenement === Number(params.evenement));
    if (params.statut) list = list.filter((p) => p.statut === params.statut);
    return list;
  }
  const data = await api.get("/participations/evenements/", { params });
  return unwrapList(data);
}

export async function getParticipation(id) {
  if (IS_DEMO) return demoParticipations.find((p) => p.id === Number(id)) || null;
  return api.get(`/participations/evenements/${id}/`);
}

export async function createParticipation(payload) {
  if (IS_DEMO) {
    const u = getCurrentDemoUser();
    const event = demoEventDetail(payload.evenement);
    if (!event) throw new Error("Événement introuvable.");
    const existing = demoParticipations.find(
      (p) => p.evenement === Number(payload.evenement) && p.utilisateur === u.id && p.statut !== "annulee"
    );
    if (existing) throw new Error("Vous avez déjà une demande pour cet événement.");
    const p = {
      id: demoNextPartId++,
      utilisateur: payload.utilisateur ?? u.id,
      utilisateur_nom: payload.utilisateur_nom ?? u.nom,
      evenement: Number(payload.evenement),
      evenement_titre: event.titre,
      evenement_date: event.date_evenement,
      evenement_lieu: event.lieu,
      date_demande: nowIso(),
      type: payload.type || "benevole",
      motif: payload.motif || "",
      nom: payload.nom || "",
      prenom: payload.prenom || "",
      telephone: payload.telephone || "",
      cin: payload.cin || "",
      adresse: payload.adresse || "",
      statut: "en_attente",
      code_qr: null,
    };
    demoParticipations = [p, ...demoParticipations];
    return p;
  }
  return api.post("/participations/evenements/", payload);
}

export async function cancelParticipation(id) {
  if (IS_DEMO) {
    demoParticipations = demoParticipations.map((p) => (p.id === Number(id) ? { ...p, statut: "annulee" } : p));
    return demoParticipations.find((p) => p.id === Number(id));
  }
  return api.delete(`/participations/evenements/${id}/`);
}

export async function traiterParticipation(id, action) {
  if (IS_DEMO) {
    demoParticipations = demoParticipations.map((p) => {
      if (p.id !== Number(id)) return p;
      if (action === "accepter") return { ...p, statut: "acceptee", code_qr: p.code_qr || crypto.randomUUID() };
      return { ...p, statut: "refusee" };
    });
    const p = demoParticipations.find((x) => x.id === Number(id));
    if (p && p.statut === "acceptee") {
      demoEvents = demoEvents.map((e) => e.id === p.evenement ? { ...e, nb_participants: (e.nb_participants || 0) + 1 } : e);
    }
    return p;
  }
  return api.post(`/participations/evenements/${id}/traiter/`, { action });
}

export async function getParticipationQrCode(id) {
  if (IS_DEMO) {
    const p = demoParticipations.find((x) => x.id === Number(id));
    if (!p || p.statut !== "acceptee") throw new Error("QR code indisponible.");
    const e = demoEventDetail(p.evenement);
    return { code_qr: p.code_qr, evenement: e?.titre, date_evenement: e?.date_evenement, lieu: e?.lieu, participant: p.utilisateur_nom };
  }
  return api.get(`/participations/evenements/${id}/qr_code/`);
}

export async function verifyParticipationQr(code_qr) {
  if (IS_DEMO) {
    const p = demoParticipations.find((x) => String(x.code_qr) === String(code_qr));
    if (!p) return verifyParticipationQrCampagne(code_qr);
    if (p.statut !== "acceptee") return { valide: false, detail: "Cette participation n'est pas acceptée." };
    if (p.date_arrivee) return { valide: false, detail: "La présence de ce participant a déjà été enregistrée." };
    p.date_arrivee = nowIso();
    p.presence_validee = true;
    return {
      valide: true,
      participation: { ...p },
      date_arrivee: p.date_arrivee,
      message: `Présence confirmée pour ${p.utilisateur_nom}`,
    };
  }
  try {
    return await api.post("/participations/evenements/verify-qr/", { code_qr });
  } catch (error) {
    if (error.status !== 404) throw error;
    return verifyParticipationQrCampagne(code_qr);
  }
}

export async function listPresenceHistory(params = {}) {
  const [evenements, campagnes] = await Promise.all([
    listPresencesEvenements(params),
    params.evenement ? Promise.resolve([]) : listPresencesCampagnes(params.campagne ? { campagne: params.campagne } : {}),
  ]);
  return [...evenements, ...campagnes].sort((a, b) => new Date(b.date_arrivee) - new Date(a.date_arrivee));
}

async function listPresencesEvenements(params = {}) {
  if (IS_DEMO) {
    return Promise.all(demoParticipations
      .filter((p) => p.date_arrivee && (!params.evenement || p.evenement === Number(params.evenement)))
      .map(avecEvenement));
  }
  const data = await api.get("/participations/evenements/presences/", {
    params: { perimetre: "recues", ...(params.evenement ? { evenement: params.evenement } : {}) },
  });
  return Promise.all(unwrapList(data).map(avecEvenement));
}

export function resetDemoEvents() {
  demoEvents = [];
  demoParticipations = [];
}

/* ---------- « Mes participations » et « Demandes reçues » (événements + campagnes) ---------- */

/** Ajoute `type_liste` et `evenement_detail` (titre, date, lieu, statut) à une participation. */
async function avecEvenement(p) {
  const repli = { id: p.evenement, titre: p.evenement_titre || `Événement #${p.evenement}`, date_evenement: p.evenement_date, lieu: p.evenement_lieu || "" };
  try {
    const e = await getEvenement(p.evenement);
    return { ...p, type_liste: "evenement", evenement_detail: e ? { ...repli, ...e } : repli };
  } catch {
    return { ...p, type_liste: "evenement", evenement_detail: repli };
  }
}

/** Mes demandes de participation aux événements (celles que j'ai envoyées). */
export async function listMesParticipations() {
  const rows = IS_DEMO
    ? demoParticipations.filter((p) => p.utilisateur === getCurrentDemoUser().id)
    : await listParticipations({ perimetre: "mes" });
  return Promise.all(rows.map(avecEvenement));
}

export const annulerParticipation = (id) => cancelParticipation(id);

/** Modifie une demande encore en attente (coordonnées, type, motif). */
export async function modifierParticipation(id, data) {
  if (IS_DEMO) {
    demoParticipations = demoParticipations.map((p) => (p.id === Number(id) ? { ...p, ...data } : p));
    return demoParticipations.find((p) => p.id === Number(id));
  }
  return api.patch(`/participations/evenements/${id}/`, data);
}

/**
 * Organisateur : demandes reçues sur ses événements et ses campagnes.
 * params.evenement : limite aux demandes d'un événement (les campagnes sont alors exclues).
 */
export async function listDemandesRecues(params = {}) {
  const evenements = IS_DEMO
    ? demoParticipations
      .filter((p) => p.utilisateur !== getCurrentDemoUser().id && (!params.statut || p.statut === params.statut))
      .filter((p) => !params.evenement || p.evenement === Number(params.evenement))
      .filter((p) => !params.date_demande__date__gte || p.date_demande.slice(0, 10) >= params.date_demande__date__gte)
      .filter((p) => !params.date_demande__date__lte || p.date_demande.slice(0, 10) <= params.date_demande__date__lte)
    : await listParticipations({
      ...params,
      perimetre: "recues",
      ...(params.evenement ? { evenement: params.evenement } : {}),
    });
  const [ev, camp] = await Promise.all([
    Promise.all(evenements.map(avecEvenement)),
    params.evenement ? [] : listDemandesRecuesCampagnes(params),
  ]);
  return [...ev, ...camp].map((row) => ({ ...row, id_liste: `${row.type_liste}-${row.id}` }));
}

/** decision : 'acceptee' | 'refusee' ; type : 'evenement' | 'campagne' */
export function deciderDemande(id, decision, type = "evenement") {
  if (type === "campagne") return traiterParticipationCampagne(id, decision);
  return traiterParticipation(id, decision === "acceptee" ? "accepter" : "refuser");
}

/* ---------- Tableaux de bord métier (sans IA) ---------- */
const TYPE_LABELS = {
  benevole: "Bénévole",
  don_materiel: "Don matériel",
  accompagnement: "Accompagnement",
  autre: "Autre",
};

const pct = (part, total) => (total > 0 ? Math.round((part / total) * 100) : 0);

/** Statistiques de participation pour « Mes événements ». */
export async function getParticipantDashboard() {
  if (!IS_DEMO) return api.get("/evenements/dashboard-participant/");

  const u = getCurrentDemoUser();
  const actives = demoParticipations.filter((p) => p.utilisateur === u.id && p.statut !== "annulee");
  const eventById = new Map(demoEvents.map((e) => [e.id, e]));
  const acceptees = actives.filter((p) => p.statut === "acceptee");
  const enAttente = actives.filter((p) => p.statut === "en_attente");
  const refusees = actives.filter((p) => p.statut === "refusee");

  const aVenir = acceptees.filter((p) => {
    const st = eventById.get(p.evenement)?.statut;
    return st !== "termine" && st !== "annule";
  });
  const termines = acceptees.filter((p) => eventById.get(p.evenement)?.statut === "termine");
  const now = Date.now();
  const in7d = now + 7 * 86400000;
  const cetteSemaine = aVenir.filter((p) => {
    const ts = eventById.get(p.evenement)?.date_evenement
      ? new Date(eventById.get(p.evenement).date_evenement).getTime()
      : 0;
    return ts >= now && ts <= in7d;
  });

  const typeMap = new Map();
  const cityMap = new Map();
  actives.forEach((p) => {
    const t = p.type || "benevole";
    typeMap.set(t, (typeMap.get(t) || 0) + 1);
    const ville = (eventById.get(p.evenement)?.ville || "Non précisée").trim() || "Non précisée";
    cityMap.set(ville, (cityMap.get(ville) || 0) + 1);
  });

  const par_type = Object.entries(TYPE_LABELS)
    .map(([type, label]) => ({ type, label, count: typeMap.get(type) || 0 }))
    .filter((x) => x.count > 0);

  const par_ville = [...cityMap.entries()]
    .map(([ville, count]) => ({ ville, count }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 6);

  const alertes = [];
  if (enAttente.length) {
    alertes.push({ ton: "wait", message: `${enAttente.length} demande(s) en attente de validation par les organisateurs.` });
  }
  if (aVenir.length) {
    alertes.push({ ton: "ok", message: `${aVenir.length} événement(s) à venir confirmé(s) avec QR code disponible.` });
  }
  if (refusees.length) {
    alertes.push({ ton: "no", message: `${refusees.length} demande(s) refusée(s) sur des événements complets ou clôturés.` });
  }
  if (!actives.length) {
    alertes.push({ ton: "info", message: "Aucune participation active pour le moment. Explorez l'onglet Découvrir." });
  }

  const evenements = actives
    .map((p) => {
      const ev = eventById.get(p.evenement) || {};
      const typeCode = p.type || "benevole";
      return {
        id: p.evenement,
        participation_id: p.id,
        titre: ev.titre || p.evenement_titre || `Événement #${p.evenement}`,
        ville: ev.ville || "",
        date_evenement: ev.date_evenement || p.evenement_date || null,
        date_demande: p.date_demande || ev.date_evenement || null,
        evenement_statut: ev.statut || "planifie",
        statut: p.statut,
        type: typeCode,
        type_label: TYPE_LABELS[typeCode] || typeCode,
        raison: p.raison || "",
      };
    })
    .sort((a, b) => new Date(b.date_evenement || 0) - new Date(a.date_evenement || 0));

  return {
    total: actives.length,
    acceptees: acceptees.length,
    en_attente: enAttente.length,
    refusees: refusees.length,
    a_venir: aVenir.length,
    cette_semaine: cetteSemaine.length,
    termines: termines.length,
    taux_acceptation: pct(acceptees.length, acceptees.length + refusees.length),
    par_type,
    par_ville,
    evenements,
    alertes,
  };
}

/** Statistiques métier pour l'espace « Organisateur ». */
export async function getOrganizerDashboard() {
  if (!IS_DEMO) return api.get("/evenements/dashboard-organisateur/");

  const u = getCurrentDemoUser();
  const mine = demoEvents.filter((e) => Number(e.organisateur) === u.id);
  const myIds = new Set(mine.map((e) => e.id));
  const actifs = mine.filter((e) => e.statut !== "annule");

  const reqs = demoParticipations.filter((p) => myIds.has(p.evenement) && p.utilisateur !== u.id && p.statut !== "annulee");
  const enAttente = reqs.filter((p) => p.statut === "en_attente");
  const acceptees = reqs.filter((p) => p.statut === "acceptee");
  const refusees = reqs.filter((p) => p.statut === "refusee");

  const capaciteTotale = actifs.reduce((s, e) => s + Number(e.capacite || 0), 0);
  const participantsAcceptes = actifs.reduce((s, e) => s + Number(e.nb_participants || 0), 0);

  const typeMap = new Map();
  reqs.forEach((p) => {
    const t = p.type || "benevole";
    typeMap.set(t, (typeMap.get(t) || 0) + 1);
  });
  const par_type = Object.entries(TYPE_LABELS)
    .map(([type, label]) => ({ type, label, count: typeMap.get(type) || 0 }))
    .filter((x) => x.count > 0);

  const top_evenements = actifs
    .slice()
    .sort((a, b) => (b.nb_participants || 0) - (a.nb_participants || 0))
    .slice(0, 6)
    .map((e) => ({
      id: e.id,
      titre: e.titre,
      ville: e.ville || "",
      statut: e.statut,
      date_evenement: e.date_evenement,
      nb_participants: e.nb_participants || 0,
      capacite: e.capacite || 0,
      taux_remplissage: pct(e.nb_participants || 0, e.capacite || 0),
      en_attente: enAttente.filter((p) => p.evenement === e.id).length,
    }));

  const now = Date.now();
  const in7d = now + 7 * 86400000;
  const presqueComplets = actifs.filter((e) => e.statut === "planifie" && pct(e.nb_participants || 0, e.capacite || 0) >= 80);
  const aPromouvoir = actifs.filter((e) => {
    const ts = e.date_evenement ? new Date(e.date_evenement).getTime() : 0;
    return e.statut === "planifie" && ts >= now && ts <= in7d && pct(e.nb_participants || 0, e.capacite || 0) < 50;
  });

  const alertes = [];
  if (enAttente.length) {
    alertes.push({ ton: "wait", message: `${enAttente.length} demande(s) en attente de votre réponse.` });
  }
  if (presqueComplets.length) {
    alertes.push({ ton: "ok", message: `${presqueComplets.length} événement(s) presque complet(s) (80 % ou plus des places prises).` });
  }
  if (aPromouvoir.length) {
    alertes.push({ ton: "info", message: `${aPromouvoir.length} événement(s) dans moins de 7 jours avec encore beaucoup de places libres.` });
  }
  if (!mine.length) {
    alertes.push({ ton: "info", message: "Créez votre premier événement pour suivre les inscriptions et les places disponibles." });
  }

  const planifies = mine.filter((e) => e.statut === "planifie").length;
  const complets = mine.filter((e) => e.statut === "complet").length;

  return {
    total_evenements: mine.length,
    planifies,
    complets,
    annules: mine.filter((e) => e.statut === "annule").length,
    termines: mine.filter((e) => e.statut === "termine").length,
    evenements_actifs: planifies + complets,
    capacite_totale: capaciteTotale,
    participants_acceptes: participantsAcceptes,
    taux_remplissage: pct(participantsAcceptes, capaciteTotale),
    demandes_en_attente: enAttente.length,
    demandes_acceptees: acceptees.length,
    demandes_refusees: refusees.length,
    taux_acceptation: pct(acceptees.length, acceptees.length + refusees.length),
    presque_complets: presqueComplets.length,
    a_promouvoir: aPromouvoir.length,
    par_type,
    top_evenements,
    alertes,
  };
}

/* ---------- Assistant Événements (IA Gemini + repli local) ---------- */
const DEMO_USER_CITIES = { 1: "Tunis", 2: "Sfax", 3: "Tunis" };
const DEMO_TOPICS = {
  ecologie: ["ecologie", "environnement", "plage", "nettoyage", "dechet", "plantation", "jardin", "vert"],
  education: ["education", "ecole", "cartable", "eleve", "livre", "etude", "enfant"],
  solidarite: ["solidarite", "aine", "famille", "couverture", "hygiene", "aide", "social", "jeu"],
  urgence: ["urgence", "inondation", "crise", "secours", "croissant"],
};

function normText(v) {
  return String(v || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function demoSuggestions(role) {
  if (role === "organisateur") {
    return [
      "Quels événements ont besoin de bénévoles ?",
      "Rédige un post pour promouvoir un événement",
      "Événements des autres organisateurs",
    ];
  }
  if (role === "citoyen") {
    return [
      "Événements près de ma ville",
      "Où aider cette semaine ?",
      "Où en sont mes demandes ?",
    ];
  }
  return [
    "Quels événements sont ouverts ?",
    "Événements écologie ou solidarité",
    "Événements avec places libres",
  ];
}

function serializeDemoCard(e) {
  const nb = e.nb_participants || 0;
  return {
    id: e.id,
    titre: e.titre,
    ville: e.ville || "",
    lieu: e.lieu || "",
    date_evenement: e.date_evenement,
    statut: e.statut,
    capacite: e.capacite || 0,
    nb_participants: nb,
    places_restantes: Math.max(0, (e.capacite || 0) - nb),
    organisateur_nom: e.organisateur_nom || "",
  };
}

/** Pose une question à l'assistant événements (API Django Gemini + repli local en démo). */
export async function askEventAssistant(message, history = []) {
  if (!IS_DEMO) {
    return api.post("/evenements/assistant/", { message, history });
  }

  await new Promise((r) => setTimeout(r, 260));
  const u = getCurrentDemoUser();
  const q = normText(message);
  const userCity = DEMO_USER_CITIES[u.id] || "";
  const userCityNorm = normText(userCity);

  // Résout les fenêtres temporelles naturelles ("ce weekend", "samedi", "aujourd'hui", ...)
  function demoDateWindow() {
    const today = new Date();
    const dow = today.getDay(); // 0=dimanche ... 6=samedi
    const weekend = ["weekend", "week-end", "week end", "fin de semaine", "ce week"];
    if (weekend.some((k) => q.includes(k))) {
      const toSat = (5 - dow + 7) % 7;
      const sat = new Date(today); sat.setDate(today.getDate() + toSat);
      const sun = new Date(sat); sun.setDate(sat.getDate() + 1);
      return [sat, sun];
    }
    const days = { lundi: 1, mardi: 2, mercredi: 3, jeudi: 4, vendredi: 5, samedi: 6, dimanche: 0 };
    const dayName = Object.keys(days).find((d) => q.includes(d));
    if (dayName) {
      const target = days[dayName];
      let delta = (target - dow + 7) % 7;
      if (delta === 0 && today.getHours() > 12) delta = 7;
      const day = new Date(today); day.setDate(today.getDate() + delta); day.setHours(23, 59, 0, 0);
      return [day, day];
    }
    if (q.includes("aujourdhui") || q.includes("aujourd'hui") || q.includes("maintenant")) {
      return [today, today];
    }
    if (["la semaine", "7 jours", "cette semaine", "prochain", "bientot", "bientôt", "semaine"].some((k) => q.includes(k))) {
      const end = new Date(today); end.setDate(today.getDate() + 7); end.setHours(23, 59, 0, 0);
      return [today, end];
    }
    return null;
  }

  const window = demoDateWindow();
  const inWindow = (e) => {
    if (!window) return true;
    const d = new Date(e.date_evenement);
    return d >= window[0] && d <= window[1];
  };

  const now = new Date();
  const openEvents = demoEvents
    .filter((e) => e.statut === "planifie" && new Date(e.date_evenement) >= now)
    .filter((e) => u.role !== "organisateur" || Number(e.organisateur) !== u.id)
    .map(serializeDemoCard);
  const myParts = demoParticipations.filter((p) => p.utilisateur === u.id && p.statut !== "annulee");
  const orgEvents = u.role === "organisateur"
    ? demoEvents.filter((e) => Number(e.organisateur) === u.id).map((e) => ({
        ...serializeDemoCard(e),
        en_attente: demoParticipations.filter((p) => p.evenement === e.id && p.utilisateur !== u.id && p.statut === "en_attente").length,
      }))
    : [];

  if (u.role === "organisateur" && ["redige", "post", "annonce", "publier", "promouvoir", "message"].some((k) => q.includes(k))) {
    const target = orgEvents.find((e) => e.statut === "planifie") || orgEvents[0];
    if (target) {
      const dateStr = target.date_evenement ? new Date(target.date_evenement).toLocaleDateString("fr-TN") : "bientôt";
      return {
        reply: `Voici une proposition de message pour « ${target.titre} » :\nRejoignez-nous le ${dateStr} à ${target.lieu || target.ville} ! Il reste ${target.places_restantes} place(s) sur ${target.capacite} pour agir ensemble. Inscrivez-vous sur moubedra !`,
        events: [target],
        suggestions: demoSuggestions(u.role),
        source: "demo",
      };
    }
  }

  if (u.role === "organisateur" && ["manque", "besoin", "demande", "attente", "mes evenement", "organis"].some((k) => q.includes(k))) {
    if (!orgEvents.length) {
      return {
        reply: "Vous n'avez pas encore créé d'événement. Utilisez « Créer un événement » dans l'onglet Organisateur.",
        events: [],
        suggestions: demoSuggestions(u.role),
        source: "demo",
      };
    }
    const pending = orgEvents.reduce((s, e) => s + (e.en_attente || 0), 0);
    const openLow = orgEvents.filter((e) => e.statut === "planifie" && e.places_restantes > 0).sort((a, b) => b.places_restantes - a.places_restantes);
    const extra = openLow[0] ? ` « ${openLow[0].titre} » a encore ${openLow[0].places_restantes} place(s) libre(s).` : "";
    return {
      reply: `Vous gérez ${orgEvents.length} événement(s) avec ${pending} demande(s) en attente de réponse.${extra}`,
      events: (openLow.length ? openLow : orgEvents).slice(0, 3),
      suggestions: demoSuggestions(u.role),
      source: "demo",
    };
  }

  if (["demande", "statut", "attente", "accepte", "refuse", "mes participation", "mes evenement"].some((k) => q.includes(k))) {
    if (!myParts.length) {
      return {
        reply: "Vous n'avez aucune demande active pour le moment. Voici quelques événements ouverts à découvrir :",
        events: openEvents.filter((e) => e.places_restantes > 0).slice(0, 3),
        suggestions: demoSuggestions(u.role),
        source: "demo",
      };
    }
    const acc = myParts.filter((p) => p.statut === "acceptee").length;
    const wait = myParts.filter((p) => p.statut === "en_attente").length;
    const ref = myParts.filter((p) => p.statut === "refusee").length;
    const ids = new Set(myParts.slice(0, 3).map((p) => p.evenement));
    return {
      reply: `Vous avez ${myParts.length} demande(s) active(s) : ${acc} acceptée(s), ${wait} en attente et ${ref} refusée(s). Retrouvez vos QR codes dans l'onglet « Mes événements ».`,
      events: openEvents.filter((e) => ids.has(e.id)).slice(0, 3),
      suggestions: demoSuggestions(u.role),
      source: "demo",
    };
  }

  const available = openEvents.filter((e) => e.places_restantes > 0);
  const pool = window ? available.filter(inWindow) : available;
  if (window && !pool.length) {
    return {
      reply: "Aucun événement ouvert n'est prévu pour cette période.",
      events: [],
      suggestions: [],
      source: "demo",
    };
  }

  const cities = [...new Set(openEvents.map((e) => normText(e.ville)).filter(Boolean))];
  let askedCity = cities.find((c) => q.includes(c));
  if (!askedCity) {
    const toks = (q.match(/[a-z0-9]+/g) || []).filter((t) => t.length >= 3);
    askedCity = cities.find((c) => toks.some((t) => c.includes(t) || t.includes(c))) || "";
  }
  if (askedCity) {
    const cityHits = available.filter((e) => normText(e.ville).includes(askedCity));
    const cityLabel = (cityHits[0]?.ville) || (openEvents.find((e) => normText(e.ville).includes(askedCity))?.ville) || askedCity;
    if (cityHits.length) {
      return { reply: `Oui. ${cityHits.length} événement(s) ouvert(s) à ${cityLabel} avec des places disponibles.`, events: cityHits.slice(0, 3), suggestions: [], source: "demo" };
    }
    const anyCity = openEvents.filter((e) => normText(e.ville).includes(askedCity));
    if (anyCity.length) {
      return { reply: `Il y a ${anyCity.length} événement(s) à ${cityLabel}, mais aucun n'a de places disponibles pour le moment.`, events: anyCity.slice(0, 3), suggestions: [], source: "demo" };
    }
    return { reply: `Aucun événement ouvert prévu à ${cityLabel} pour le moment.`, events: [], suggestions: [], source: "demo" };
  }

  if (userCity && ["ma ville", "pres de", "proche"].some((k) => q.includes(k))) {
    const near = pool.filter((e) => normText(e.ville).includes(userCityNorm)).slice(0, 3);
    if (near.length) {
      return { reply: `Voici ${near.length} événement(s) ouvert(s) près de ${userCity} :`, events: near, suggestions: [], source: "demo" };
    }
  }

  const tokens = (q.match(/[a-z0-9]+/g) || []).filter((t) => t.length >= 3);
  const scored = pool
    .map((e) => {
      const hay = normText(`${e.titre} ${e.lieu} ${e.ville} ${e.organisateur_nom}`);
      let s = 0;
      tokens.forEach((t) => { if (hay.includes(t)) s += 3; });
      Object.values(DEMO_TOPICS).forEach((syns) => {
        if (syns.some((k) => q.includes(k)) && syns.some((k) => hay.includes(k))) s += 4;
      });
      return { s, e };
    })
    .sort((a, b) => b.s - a.s);
  const matched = scored.filter((x) => x.s > 0).map((x) => x.e).slice(0, 3);
  const chosen = matched.length ? matched : pool.slice(0, 3);

  return {
    reply: chosen.length
      ? `Voici ${chosen.length} événement(s) qui peuvent vous intéresser :`
      : "Aucun événement ouvert n'est disponible pour le moment.",
    events: chosen,
    suggestions: [],
    source: "demo",
  };
}
