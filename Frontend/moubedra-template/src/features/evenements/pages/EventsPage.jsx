import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BarChart3, Briefcase, CalendarCheck, Compass, Plus } from "lucide-react";
import { useAuth } from "../../../app/AuthContext";
import { Button, EmptyState, Input, Modal, PageHeader, Select, SkeletonList, Tabs, useToast } from "../../../design/components";
import { IS_DEMO } from "../../../lib/api";
import {
  annulerParticipation,
  createEvenement,
  createParticipation,
  deleteEvenement,
  listEvenements,
  listMesParticipations,
  listParticipations,
  modifierParticipation,
  updateEvenement,
} from "../api";
import EventAssistantWidget from "../components/EventAssistantWidget";
import EventDashboardModal from "../components/EventDashboardModal";
import EventFormModal from "../components/EventFormModal";
import EventRow from "../components/EventRow";
import ParticipationFormModal from "../components/ParticipationFormModal";
import QrCodeModal from "../components/QrCodeModal";
import "../evenements.css";

export default function EventsPage({ defaultTab = "discover", crumbs = ["Agir", "Événements"] }) {
  const { user, isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const role = user?.role;
  const isOrganizer = role === "organisateur";
  const canJoinEvents = isAuthenticated && ["citoyen", "organisateur"].includes(role);

  const [tab, setTab] = useState(defaultTab);
  const [myFilter, setMyFilter] = useState("all"); // all | participated | wait | refused
  const [search, setSearch] = useState("");
  const [ville, setVille] = useState("");
  const [statut, setStatut] = useState("");
  const [events, setEvents] = useState([]);
  const [myParticipations, setMyParticipations] = useState([]);
  const [receivedPending, setReceivedPending] = useState([]);
  const [loading, setLoading] = useState(true);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [deleting, setDeleting] = useState(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const [participer, setParticiper] = useState(null);
  const [editingPart, setEditingPart] = useState(null);
  const [cancellingPart, setCancellingPart] = useState(null);
  const [cancelBusy, setCancelBusy] = useState(false);
  const [qrId, setQrId] = useState(null);
  const [smartSearch, setSmartSearch] = useState(false);
  const [dashboardMode, setDashboardMode] = useState(null);

  useEffect(() => {
    setTab(defaultTab);
  }, [defaultTab]);

  useEffect(() => {
    if (tab === "organisateur" && !isOrganizer) setTab("discover");
    if (tab === "my_events" && !canJoinEvents) setTab("discover");
  }, [tab, isOrganizer, canJoinEvents]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [evs, parts, pending] = await Promise.all([
        listEvenements(),
        canJoinEvents ? listMesParticipations() : Promise.resolve([]),
        isOrganizer ? listParticipations({ statut: "en_attente", perimetre: "recues" }) : Promise.resolve([]),
      ]);
      setEvents(Array.isArray(evs) ? evs : []);
      setMyParticipations(Array.isArray(parts) ? parts : []);
      setReceivedPending(Array.isArray(pending) ? pending : []);
    } catch (err) {
      toast(err.message || "Impossible de charger les événements.");
    } finally {
      setLoading(false);
    }
  }, [user?.id, canJoinEvents, isOrganizer, toast]);

  useEffect(() => { load(); }, [load]);

  const eventsById = useMemo(() => {
    const map = new Map();
    events.forEach((e) => map.set(String(e.id), e));
    return map;
  }, [events]);

  const pendingCountByEvent = useMemo(() => {
    const map = new Map();
    receivedPending.forEach((p) => {
      const key = String(p.evenement);
      map.set(key, (map.get(key) || 0) + 1);
    });
    return map;
  }, [receivedPending]);

  const villes = useMemo(() => {
    const set = new Set(events.map((e) => (e.ville || "").trim()).filter(Boolean));
    return [...set].sort((a, b) => a.localeCompare(b, "fr"));
  }, [events]);

  const createdEvents = useMemo(
    () => events.filter((e) => user && String(e.organisateur) === String(user.id)),
    [events, user],
  );

  const smartProfile = useMemo(() => {
    const types = {};
    const villes = {};
    const organizers = {};
    const capacites = [];
    const weekdays = {};
    const refusedTypes = {};
    const refusedVilles = {};
    const now = new Date();
    const thirtyDaysAgo = new Date(now.getTime() - 30 * 24 * 60 * 60 * 1000);

    myParticipations.forEach((p) => {
      const ev = eventsById.get(String(p.evenement)) || p.evenement_detail || {};
      const t = ev.type_evenement || ev.type;
      const v = ev.ville;
      const o = ev.organisateur;
      const cap = ev.capacite || 0;
      const d = ev.date_evenement ? new Date(ev.date_evenement) : null;
      const wd = d ? d.getDay() : null;

      if (p.statut === "acceptee") {
        if (t) types[t] = (types[t] || 0) + 1;
        if (v) villes[v] = (villes[v] || 0) + 1;
        if (o) organizers[o] = (organizers[o] || 0) + 1;
        if (cap > 0) capacites.push(cap);
        if (wd !== null) weekdays[wd] = (weekdays[wd] || 0) + 1;
        if (t && d && d >= thirtyDaysAgo) types[t + "_recent"] = (types[t + "_recent"] || 0) + 1;
      } else if (p.statut === "refusee") {
        if (t) refusedTypes[t] = (refusedTypes[t] || 0) + 1;
        if (v) refusedVilles[v] = (refusedVilles[v] || 0) + 1;
      }
    });

    const avgCap = capacites.length > 0 ? capacites.reduce((a, b) => a + b, 0) / capacites.length : 0;
    return { types, villes, organizers, avgCap, weekdays, refusedTypes, refusedVilles };
  }, [myParticipations, eventsById]);

  const participatedEventIds = useMemo(
    () => new Set(myParticipations.filter((p) => p.statut !== "annulee").map((p) => String(p.evenement))),
    [myParticipations],
  );

  const refusedEventIds = useMemo(
    () => new Set(myParticipations.filter((p) => p.statut === "refusee").map((p) => String(p.evenement))),
    [myParticipations],
  );

  const smartScore = useCallback((e) => {
    let score = 0;
    const reasons = [];
    const t = e.type_evenement || e.type;
    const v = e.ville;
    const o = e.organisateur;
    const cap = e.capacite || 0;
    const rest = e.places_restantes ?? 0;
    const d = e.date_evenement ? new Date(e.date_evenement) : null;
    const wd = d ? d.getDay() : null;
    const now = new Date();

    if (t && smartProfile.types[t]) {
      const w = smartProfile.types[t + "_recent"] ? 1.5 : 1;
      const pts = Math.round(35 * w * Math.min(smartProfile.types[t], 3));
      score += pts;
      reasons.push(`Type préféré (${t})`);
    }
    if (v && smartProfile.villes[v]) {
      score += 25 * Math.min(smartProfile.villes[v], 3);
      reasons.push(`Ville connue (${v})`);
    }
    if (o && smartProfile.organizers[o]) {
      score += 15 * Math.min(smartProfile.organizers[o], 2);
      reasons.push(`Organisateur apprécié`);
    }
    if (smartProfile.avgCap > 0 && cap > 0) {
      const diff = Math.abs(cap - smartProfile.avgCap) / smartProfile.avgCap;
      if (diff < 0.4) { score += 10; reasons.push("Taille d’événement familière"); }
    }
    if (wd !== null && smartProfile.weekdays[wd]) { score += 10; reasons.push("Jour habituel"); }
    if (cap > 0 && rest / cap > 0.3) { score += 10; reasons.push("Places disponibles"); }
    if (d && d > now && d.getTime() - now.getTime() < 7 * 24 * 60 * 60 * 1000) { score += 5; reasons.push("Bientôt"); }

    if (t && smartProfile.refusedTypes[t]) { score -= 20; reasons.push("Type déjà refusé"); }
    if (v && smartProfile.refusedVilles[v]) { score -= 15; reasons.push("Ville déjà refusée"); }
    if (participatedEventIds.has(String(e.id))) score -= 200;
    if (refusedEventIds.has(String(e.id))) score -= 200;

    return { score: Math.max(0, Math.min(100, score)), reasons };
  }, [smartProfile, participatedEventIds, refusedEventIds]);

  const discoverEvents = useMemo(() => {
    const now = new Date();
    return events.filter((e) => {
      if (user && String(e.organisateur) === String(user.id)) return false;
      if (participatedEventIds.has(String(e.id))) return false;
      if (e.ma_participation && e.ma_participation.statut !== "annulee") return false;
      if (!statut && e.statut !== "planifie") return false;
      if (e.date_evenement && new Date(e.date_evenement) < now) return false;
      return true;
    });
  }, [events, user, participatedEventIds, statut]);

  const myEvents = useMemo(() => {
    return myParticipations
      .filter((p) => p.statut !== "annulee")
      .map((p) => {
        const ev = eventsById.get(String(p.evenement)) || {};
        const detail = p.evenement_detail || {};
        return {
          ...detail,
          ...ev,
          id: ev.id ?? detail.id ?? p.evenement,
          titre: ev.titre ?? detail.titre ?? p.evenement_titre ?? `Événement #${p.evenement}`,
          date_evenement: ev.date_evenement ?? detail.date_evenement ?? p.evenement_date,
          lieu: ev.lieu ?? detail.lieu ?? p.evenement_lieu ?? "",
          statut: ev.statut ?? detail.statut ?? "planifie",
          ma_participation: {
            ...p,
            id: p.id,
            statut: p.statut,
            code_qr: p.code_qr,
            raison: p.raison,
          },
        };
      });
  }, [myParticipations, eventsById]);

  const myCounts = useMemo(() => ({
    all: myEvents.length,
    participated: myEvents.filter((e) => e.ma_participation?.statut === "acceptee").length,
    wait: myEvents.filter((e) => e.ma_participation?.statut === "en_attente").length,
    refused: myEvents.filter((e) => e.ma_participation?.statut === "refusee").length,
  }), [myEvents]);

  const applyCommonFilters = useCallback((list) => {
    const q = search.trim().toLowerCase();
    return list.filter((e) => {
      if (q && ![e.titre, e.description, e.lieu, e.ville, e.organisateur_nom].some((v) => (v || "").toLowerCase().includes(q))) {
        return false;
      }
      if (ville && (e.ville || "").toLowerCase() !== ville.toLowerCase()) return false;
      if (statut && e.statut !== statut) return false;
      return true;
    });
  }, [search, ville, statut]);

  const visible = useMemo(() => {
    let list;
    if (tab === "organisateur") list = applyCommonFilters(createdEvents);
    else if (tab === "my_events") {
      const byStatus = myEvents.filter((e) => {
        const st = e.ma_participation?.statut;
        if (myFilter === "participated") return st === "acceptee";
        if (myFilter === "wait") return st === "en_attente";
        if (myFilter === "refused") return st === "refusee";
        return true;
      });
      list = applyCommonFilters(byStatus);
    } else {
      list = applyCommonFilters(discoverEvents);
      if (smartSearch) {
        list = list.map((e) => {
          const { score, reasons } = smartScore(e);
          return { ...e, _matchScore: score, _matchReasons: reasons };
        }).sort((a, b) => b._matchScore - a._matchScore);
      }
    }
    return list;
  }, [tab, myFilter, createdEvents, myEvents, discoverEvents, applyCommonFilters, smartSearch, smartScore]);

  const onSaved = async (formData, id) => {
    if (id) await updateEvenement(id, formData);
    else await createEvenement(formData);
    toast(id ? "Événement mis à jour." : "Événement créé.");
    await load();
  };

  const confirmDelete = async () => {
    if (!deleting) return;
    setDeleteBusy(true);
    try {
      await deleteEvenement(deleting.id);
      toast("Événement supprimé.");
      setDeleting(null);
      await load();
    } catch (err) {
      toast(err.message || "Suppression impossible.");
    } finally {
      setDeleteBusy(false);
    }
  };

  const envoyerParticipation = async (payload) => {
    try {
      await createParticipation({ ...payload, evenement: Number(participer.id) });
    } catch (err) {
      toast(err.message || "Impossible d'envoyer la demande.");
      throw err;
    }
    setParticiper(null);
    toast("Demande de participation envoyée. Vous serez notifié·e de la réponse.");
    await load();
  };

  const saveEditParticipation = async (payload) => {
    if (!editingPart) return;
    try {
      await modifierParticipation(editingPart.id, payload);
      setEditingPart(null);
      toast("Demande mise à jour.");
      await load();
    } catch (err) {
      toast(err.message || "Impossible de modifier la demande.");
      throw err;
    }
  };

  const confirmCancelParticipation = async () => {
    if (!cancellingPart) return;
    setCancelBusy(true);
    try {
      await annulerParticipation(cancellingPart.part.id);
      toast("Demande annulée.");
      setCancellingPart(null);
      await load();
    } catch (err) {
      toast(err.message || "Impossible d'annuler la demande.");
    } finally {
      setCancelBusy(false);
    }
  };

  const onParticipate = (event) => {
    if (!isAuthenticated) { toast("Connectez-vous pour participer."); return; }
    setParticiper(event);
  };

  const onManage = (event) => {
    navigate(`/organisateur/demandes?evenement=${event.id}`);
  };

  const tabs = useMemo(() => {
    const list = [{ key: "discover", label: "Découvrir", icon: Compass, count: discoverEvents.length }];
    if (canJoinEvents) {
      list.push({ key: "my_events", label: "Mes événements", icon: CalendarCheck, count: myEvents.length });
    }
    if (isOrganizer) {
      list.push({ key: "organisateur", label: "Organisateur", icon: Briefcase, count: createdEvents.length });
    }
    return list;
  }, [discoverEvents.length, myEvents.length, createdEvents.length, canJoinEvents, isOrganizer]);

  const mySubTabs = useMemo(() => {
    const list = [
      { key: "all", label: "Tous", count: myCounts.all },
      { key: "participated", label: "Participés / Acceptés", count: myCounts.participated },
      { key: "wait", label: "En attente", count: myCounts.wait },
    ];
    if (myCounts.refused > 0) list.push({ key: "refused", label: "Refusés", count: myCounts.refused });
    return list;
  }, [myCounts]);

  const emptyProps = useMemo(() => {
    if (tab === "organisateur") {
      return {
        title: "Aucun événement créé",
        text: "Créez votre premier événement pour mobiliser des bénévoles.",
        actions: <Button icon={Plus} size="sm" onClick={() => { setEditing(null); setModalOpen(true); }}>Créer un événement</Button>,
      };
    }
    if (tab === "my_events") {
      return {
        title: "Aucun événement ici",
        text: myFilter === "wait"
          ? "Vous n'avez aucune demande en attente d'acceptation."
          : myFilter === "participated"
            ? "Vous n'avez pas encore d'événement accepté ou terminé."
            : "Découvrez les événements à venir et envoyez votre première demande de participation.",
        actions: <Button size="sm" onClick={() => setTab("discover")}>Découvrir des événements</Button>,
      };
    }
    return {
      title: "Aucun événement",
      text: "Aucun événement ne correspond à ces critères.",
    };
  }, [tab, myFilter]);

  return (
    <div className="pg ev-page-in">
      <PageHeader
        crumbs={crumbs}
        title="Événements"
        subtitle={
          isOrganizer
            ? "Découvrez des événements, suivez vos participations et gérez ceux que vous organisez."
            : "Découvrez les événements solidaires près de chez vous et suivez vos participations."
        }
      />

      {IS_DEMO && (
        <div className="panel" style={{ marginBottom: 16, borderLeft: "4px solid var(--orange, #e67e22)" }}>
          Mode démo : les actions sont locales et ne sont pas enregistrées sur le serveur.
        </div>
      )}

      <Tabs
        label="Navigation des événements"
        variant="underline"
        value={tab}
        onChange={setTab}
        tabs={tabs}
        style={{ marginBottom: 16 }}
      >
        {tab === "organisateur" && (
          <div
            className="panel row"
            style={{
              justifyContent: "space-between",
              alignItems: "center",
              gap: 16,
              flexWrap: "wrap",
              marginBottom: 16,
            }}
          >
            <div>
              <h3 style={{ margin: 0 }}>Espace organisateur</h3>
              <p style={{ margin: "4px 0 0", color: "var(--muted)", fontSize: 14 }}>
                Ajoutez de nouveaux événements, modifiez vos fiches ou gérez les demandes reçues.
              </p>
            </div>
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <Button variant="ghost" icon={BarChart3} onClick={() => setDashboardMode("organisateur")}>
                Dashboard
              </Button>
              <Button icon={Plus} onClick={() => { setEditing(null); setModalOpen(true); }}>
                Créer un événement
              </Button>
            </div>
          </div>
        )}

        {tab === "my_events" && (
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 14 }}>
            <Tabs
              label="Filtrer mes événements"
              variant="pill"
              value={myFilter}
              onChange={setMyFilter}
              tabs={mySubTabs}
            />
            <Button variant="ghost" size="sm" icon={BarChart3} onClick={() => setDashboardMode("participant")}>
              Dashboard
            </Button>
          </div>
        )}

        <div className="ev-filters-bar ev-filter-in">
          <div className="ev-filter-group">
            <Input
              label="Recherche"
              hideLabel
              placeholder="Rechercher par titre, lieu, ville…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          {villes.length > 0 && (
            <div className="ev-filter-group" style={{ minWidth: 170 }}>
              <Select
                label="Ville"
                hideLabel
                value={ville}
                onChange={(e) => setVille(e.target.value)}
                options={[
                  { value: "", label: "Toutes les villes" },
                  ...villes.map((v) => ({ value: v, label: v })),
                ]}
              />
            </div>
          )}
          <div className="ev-filter-group" style={{ minWidth: 170 }}>
            <Select
              label="Statut"
              hideLabel
              value={statut}
              onChange={(e) => setStatut(e.target.value)}
              options={[
                { value: "", label: tab === "discover" ? "Ouverts (Planifiés)" : "Tous les statuts" },
                { value: "planifie", label: "Planifié" },
                { value: "complet", label: "Complet" },
                ...(tab !== "discover" ? [
                  { value: "annule", label: "Annulé" },
                  { value: "termine", label: "Terminé" },
                ] : []),
              ]}
            />
          </div>
          {tab === "discover" && (
            <Button
              variant={smartSearch ? "navy" : "ghost"}
              size="sm"
              className={smartSearch ? "ev-match-pulse" : ""}
              onClick={() => setSmartSearch((v) => !v)}
            >
              {smartSearch ? "✦ Smart Search ON" : "Smart Search"}
            </Button>
          )}
        </div>

        <div style={{ display: "grid", gap: 14 }}>
          {loading ? (
            <div className="panel"><SkeletonList /></div>
          ) : visible.length ? (
            visible.map((e) => (
              <EventRow
                key={`${tab}-${e.id}`}
                evenement={e}
                currentUser={user}
                pendingCount={pendingCountByEvent.get(String(e.id)) || 0}
                hideParticipationActions={tab === "organisateur"}
                matchScore={smartSearch ? e._matchScore : null}
                matchReasons={smartSearch ? e._matchReasons : null}
                onEdit={(ev) => { setEditing(ev); setModalOpen(true); }}
                onDelete={(ev) => setDeleting(ev)}
                onManage={onManage}
                onParticipate={onParticipate}
                onShowQr={(id) => setQrId(id)}
                onEditParticipation={(part) => setEditingPart(part)}
                onCancelParticipation={(part, ev) => setCancellingPart({ part, ev })}
              />
            ))
          ) : (
            <EmptyState className="ev-empty-in" {...emptyProps} />
          )}
        </div>
      </Tabs>

      <EventFormModal open={modalOpen} onClose={() => setModalOpen(false)} initial={editing} onSaved={onSaved} />

      <Modal
        open={!!deleting}
        onClose={() => !deleteBusy && setDeleting(null)}
        title="Supprimer l'événement ?"
        width={480}
        actions={(
          <>
            <Button variant="ghost" disabled={deleteBusy} onClick={() => setDeleting(null)}>Annuler</Button>
            <Button loading={deleteBusy} loadingText="Suppression…" onClick={confirmDelete}>Supprimer</Button>
          </>
        )}
      >
        <p style={{ margin: 0 }}>
          Voulez-vous vraiment supprimer <strong>{deleting?.titre}</strong> ? Cette action est définitive.
        </p>
        {(deleting?.nb_participants ?? 0) > 0 && (
          <p style={{ marginTop: 10, color: "var(--muted)" }}>
            Attention : {deleting.nb_participants} participant(s) ont déjà été accepté(s) sur cet événement.
          </p>
        )}
      </Modal>

      <ParticipationFormModal
        open={!!participer}
        onClose={() => setParticiper(null)}
        titre="Participer à l’événement"
        sousTitre={participer?.titre}
        onSubmit={envoyerParticipation}
      />

      <ParticipationFormModal
        open={!!editingPart}
        onClose={() => setEditingPart(null)}
        titre="Modifier ma demande"
        sousTitre={editingPart?.evenement_titre}
        initial={editingPart}
        onSubmit={saveEditParticipation}
        submitLabel="Enregistrer"
      />

      <Modal
        open={!!cancellingPart}
        onClose={() => !cancelBusy && setCancellingPart(null)}
        title="Annuler ma demande ?"
        width={460}
        actions={(
          <>
            <Button variant="ghost" disabled={cancelBusy} onClick={() => setCancellingPart(null)}>Garder</Button>
            <Button loading={cancelBusy} loadingText="Annulation…" onClick={confirmCancelParticipation}>Annuler la demande</Button>
          </>
        )}
      >
        <p style={{ margin: 0 }}>
          Souhaitez-vous annuler votre demande de participation pour <strong>{cancellingPart?.ev?.titre}</strong> ?
        </p>
      </Modal>

      <QrCodeModal open={!!qrId} onClose={() => setQrId(null)} participationId={qrId} />

      <EventDashboardModal open={!!dashboardMode} mode={dashboardMode} onClose={() => setDashboardMode(null)} />

      <EventAssistantWidget />
    </div>
  );
}
