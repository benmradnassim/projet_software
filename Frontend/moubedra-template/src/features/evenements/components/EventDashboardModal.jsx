import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Download,
  FileText,
  Info,
  Megaphone,
  Percent,
  TrendingUp,
  Users,
} from "lucide-react";
import { Badge, Button, CountUp, Modal, Panel, SkeletonList, useToast } from "../../../design/components";
import { getOrganizerDashboard, getParticipantDashboard } from "../api";
import {
  exportOrganizerCsv,
  exportOrganizerPdf,
  exportParticipantCsv,
  exportParticipantPdf,
} from "../dashboardExport";
import FillRateChart from "./FillRateChart";
import StatusEvolutionChart from "./StatusEvolutionChart";

const EVENT_STATUS_LABELS = {
  planifie: ["ok", "Planifié"],
  complet: ["wait", "Complet"],
  annule: ["no", "Annulé"],
  termine: ["grey", "Terminé"],
};

function fmtShortDate(iso) {
  if (!iso) return "Date à confirmer";
  return new Date(iso).toLocaleDateString("fr-TN", { day: "numeric", month: "short", year: "numeric" });
}

function KpiTile({ icon: IconCmp, tone = "info", label, value, suffix = "", hint }) {
  return (
    <div className="ev-kpi">
      <div className="ev-kpi-top">
        <span className="ev-kpi-lbl">{label}</span>
        <span className={`ev-kpi-ic ${tone}`} aria-hidden="true">
          <IconCmp size={16} />
        </span>
      </div>
      <div className="ev-kpi-val">
        {typeof value === "number" ? <CountUp value={value} duration={900} /> : value}
        {suffix}
      </div>
      {hint && <div className="ev-kpi-hint">{hint}</div>}
    </div>
  );
}

function InsightBanner({ tone = "info", title, text, action }) {
  const iconFor = {
    ok: CheckCircle2,
    wait: Clock,
    no: AlertCircle,
    info: Info,
  };
  const IconCmp = iconFor[tone] || Info;
  return (
    <div className={`ev-insight ${tone}`}>
      <div className="ev-insight-main">
        <span className="ev-insight-ic" aria-hidden="true">
          <IconCmp size={18} />
        </span>
        <div>
          <div className="ev-insight-title">{title}</div>
          {text && <div className="ev-insight-text">{text}</div>}
        </div>
      </div>
      {action}
    </div>
  );
}

function AlertsList({ alertes }) {
  if (!alertes?.length) return null;
  const iconFor = (ton) => {
    if (ton === "ok") return CheckCircle2;
    if (ton === "wait") return Clock;
    if (ton === "no") return AlertCircle;
    return Info;
  };
  return (
    <div className="ev-alerts">
      {alertes.map((a, idx) => {
        const IconCmp = iconFor(a.ton);
        return (
          <div key={idx} className={`ev-alert ${a.ton || "info"}`}>
            <IconCmp size={16} aria-hidden="true" />
            <span>{a.message}</span>
          </div>
        );
      })}
    </div>
  );
}

function participationBadge(ev) {
  if (ev.statut === "acceptee") {
    return ev.evenement_statut === "termine"
      ? ["grey", "Participé"]
      : ["ok", "Confirmé"];
  }
  if (ev.statut === "en_attente") return ["wait", "En attente"];
  if (ev.statut === "refusee") {
    return ["no", ev.raison ? `Refusé · ${ev.raison}` : "Refusé"];
  }
  return ["grey", ev.statut];
}

function sortParticipantEvents(list = []) {
  const rank = (ev) => {
    if (ev.statut === "en_attente") return 0;
    if (ev.statut === "acceptee" && ev.evenement_statut !== "termine" && ev.evenement_statut !== "annule") return 1;
    if (ev.statut === "acceptee") return 2;
    if (ev.statut === "refusee") return 3;
    return 4;
  };
  return [...list].sort((a, b) => {
    const dr = rank(a) - rank(b);
    if (dr !== 0) return dr;
    return new Date(a.date_evenement || 0) - new Date(b.date_evenement || 0);
  });
}

function participantInsight(data) {
  if (!data.total) {
    return {
      tone: "info",
      title: "Votre agenda est encore vide",
      text: "Découvrez un événement et envoyez une demande — tout apparaîtra ici.",
    };
  }
  if (data.en_attente > 0) {
    return {
      tone: "wait",
      title: `${data.en_attente} demande${data.en_attente > 1 ? "s" : ""} en attente`,
      text: "L’organisateur n’a pas encore répondu. Gardez un œil sur vos confirmations.",
    };
  }
  if (data.cette_semaine > 0) {
    return {
      tone: "ok",
      title: `${data.cette_semaine} événement${data.cette_semaine > 1 ? "s" : ""} cette semaine`,
      text: "Préparez votre participation — le QR code est sur la fiche événement.",
    };
  }
  if (data.a_venir > 0) {
    return {
      tone: "ok",
      title: `${data.a_venir} participation${data.a_venir > 1 ? "s" : ""} confirmée${data.a_venir > 1 ? "s" : ""}`,
      text: "Votre place est réservée. Consultez l’agenda ci-dessous.",
    };
  }
  if (data.refusees > 0 && data.acceptees === 0) {
    return {
      tone: "no",
      title: "Aucune participation confirmée",
      text: "Certaines demandes ont été refusées (places limitées ou événement clôturé).",
    };
  }
  return {
    tone: "info",
    title: "Voici l’état de vos demandes",
    text: `${data.acceptees} confirmée(s) · ${data.refusees} refusée(s) · ${data.termines} terminée(s)`,
  };
}

function organizerInsight(data) {
  if (!data.total_evenements) {
    return {
      tone: "info",
      title: "Lancez votre premier événement",
      text: "Créez une fiche, puis suivez remplissage et demandes depuis ce tableau de bord.",
    };
  }
  if (data.demandes_en_attente > 0) {
    return {
      tone: "wait",
      title: `${data.demandes_en_attente} demande${data.demandes_en_attente > 1 ? "s" : ""} à traiter`,
      text: "Validez ou refusez pour confirmer les places et rassurer les citoyens.",
      showDemandesCta: true,
    };
  }
  if (data.a_promouvoir > 0) {
    return {
      tone: "info",
      title: `${data.a_promouvoir} événement${data.a_promouvoir > 1 ? "s" : ""} à promouvoir`,
      text: "Date proche et places encore libres — partagez pour remplir.",
    };
  }
  if (data.presque_complets > 0) {
    return {
      tone: "ok",
      title: `${data.presque_complets} événement${data.presque_complets > 1 ? "s" : ""} presque complet${data.presque_complets > 1 ? "s" : ""}`,
      text: "Excellent remplissage. Surveillez les dernières demandes.",
    };
  }
  if (data.taux_remplissage >= 80) {
    return {
      tone: "ok",
      title: "Remplissage solide",
      text: `${data.taux_remplissage} % des places sont prises sur vos événements actifs.`,
    };
  }
  return {
    tone: "ok",
    title: "Vos événements sont sous contrôle",
    text: `${data.participants_acceptes} participant(s) · ${data.taux_remplissage} % de places prises`,
  };
}

function ParticipantDashboardBody({ data }) {
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const insight = participantInsight(data);
  const allEvents = sortParticipantEvents(data.evenements || []);
  const events = useMemo(() => allEvents.filter((ev) => {
    if (filter !== "all" && ev.statut !== filter) return false;
    if (query && !String(ev.titre || "").toLowerCase().includes(query.toLowerCase())) return false;
    return true;
  }), [allEvents, filter, query]);

  return (
    <div className="ev-dash">
      <InsightBanner tone={insight.tone} title={insight.title} text={insight.text} />

      <div className="ev-dash-filters">
        <input className="ev-dash-filter-input" placeholder="Rechercher…" value={query} onChange={(e) => setQuery(e.target.value)} />
        {["all","en_attente","acceptee","refusee"].map((f) => (
          <button key={f} type="button" className={`ev-dash-filter-chip ${filter===f?"active":""}`} onClick={() => setFilter(f)}>
            {f === "all" ? "Tous" : f === "en_attente" ? "En attente" : f === "acceptee" ? "Confirmés" : "Refusés"}
          </button>
        ))}
      </div>

      <div className="ev-dash-kpis">
        <KpiTile icon={Clock} tone="wait" label="En attente" value={data.en_attente} hint="Réponse organisateur" />
        <KpiTile icon={CheckCircle2} tone="ok" label="Confirmées" value={data.acceptees} hint={`${data.termines || 0} terminée(s)`} />
        <KpiTile
          icon={CalendarCheck}
          tone="info"
          label="À venir"
          value={data.a_venir}
          hint={data.cette_semaine ? `${data.cette_semaine} cette semaine` : "Hors des 7 prochains jours"}
        />
        <KpiTile
          icon={Percent}
          tone="ok"
          label="Acceptation"
          value={data.taux_acceptation}
          suffix="%"
          hint={`${data.refusees || 0} refusée(s)`}
        />
      </div>

      <div className="ev-dash-grid">
        <Panel className="ev-dash-panel" title="Évolution du taux d’acceptation" action={<Badge tone="info">12 mois</Badge>}>
          <StatusEvolutionChart events={data.evenements || []} />
        </Panel>

        <Panel className="ev-dash-panel" title="Mes demandes" action={<Badge tone="info">{data.total || 0}</Badge>}>
          {events.length > 0 ? (
            <div className="ev-dash-list ev-dash-list--compact">
              {events.map((ev) => {
                const [tone, label] = participationBadge(ev);
                return (
                  <div key={`${ev.participation_id}-${ev.id}`} className="ev-dash-item">
                    <div className="ev-dash-item-main">
                      <div className="ev-dash-item-title">{ev.titre}</div>
                      <div className="ev-dash-item-meta">
                        {fmtShortDate(ev.date_evenement)}
                        {ev.ville ? ` · ${ev.ville}` : ""}
                      </div>
                    </div>
                    <Badge tone={tone}>{label}</Badge>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="ev-dash-empty">Vous n’avez pas encore envoyé de demande.</p>
          )}
        </Panel>
      </div>

      {(data.par_type?.length > 0 || data.refusees > 0) && (
        <div className="ev-chip-row" aria-label="Détails complémentaires">
          {data.refusees > 0 && <Badge tone="no">Refusées · {data.refusees}</Badge>}
          {data.cette_semaine > 0 && <Badge tone="ok">Cette semaine · {data.cette_semaine}</Badge>}
          {data.par_type?.map((t) => (
            <Badge key={t.type} tone="info">{t.label} · {t.count}</Badge>
          ))}
        </div>
      )}

      <AlertsList alertes={(data.alertes || []).slice(0, 2)} />
    </div>
  );
}

function OrganizerDashboardBody({ data, onClose }) {
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const insight = organizerInsight(data);
  const allEvents = data.top_evenements || [];
  const events = useMemo(() => allEvents.filter((e) => {
    if (filter !== "all" && e.statut !== filter) return false;
    if (query && !String(e.titre || "").toLowerCase().includes(query.toLowerCase())) return false;
    return true;
  }), [allEvents, filter, query]);

  return (
    <div className="ev-dash">
      <InsightBanner
        tone={insight.tone}
        title={insight.title}
        text={insight.text}
        action={insight.showDemandesCta ? (
          <Button variant="navy" size="sm" to="/organisateur/demandes" onClick={onClose}>
            Voir les demandes
          </Button>
        ) : null}
      />

      <div className="ev-dash-filters">
        <input className="ev-dash-filter-input" placeholder="Rechercher…" value={query} onChange={(e) => setQuery(e.target.value)} />
        {["all","planifie","complet","annule","termine"].map((f) => (
          <button key={f} type="button" className={`ev-dash-filter-chip ${filter===f?"active":""}`} onClick={() => setFilter(f)}>
            {f === "all" ? "Tous" : f === "planifie" ? "Planifiés" : f === "complet" ? "Complets" : f === "annule" ? "Annulés" : "Terminés"}
          </button>
        ))}
      </div>

      <div className="ev-dash-kpis">
        <KpiTile
          icon={Clock}
          tone="wait"
          label="À valider"
          value={data.demandes_en_attente}
          hint={`${data.taux_acceptation ?? 0} % acceptées`}
        />
        <KpiTile
          icon={TrendingUp}
          tone="ok"
          label="Places prises"
          value={data.taux_remplissage}
          suffix="%"
          hint={`${data.participants_acceptes}/${data.capacite_totale} places`}
        />
        <KpiTile
          icon={Users}
          tone="ok"
          label="Participants"
          value={data.participants_acceptes}
          hint={`${data.demandes_refusees || 0} refusée(s)`}
        />
        <KpiTile
          icon={CalendarCheck}
          tone="info"
          label="Actifs"
          value={data.evenements_actifs ?? data.planifies}
          hint={`${data.total_evenements || 0} au total`}
        />
      </div>

      {(data.presque_complets > 0 || data.a_promouvoir > 0) && (
        <div className="ev-chip-row" aria-label="Actions recommandées">
          {data.presque_complets > 0 && (
            <Badge tone="ok">Presque complets · {data.presque_complets}</Badge>
          )}
          {data.a_promouvoir > 0 && (
            <Badge tone="wait" icon={Megaphone}>À promouvoir · {data.a_promouvoir}</Badge>
          )}
        </div>
      )}

      <div className="ev-dash-grid">
        <Panel className="ev-dash-panel" title="Remplissage des places" action={<Badge tone="ok">{data.taux_remplissage}%</Badge>}>
          <FillRateChart events={events} />
        </Panel>

        <Panel className="ev-dash-panel" title="Détail par événement" action={<Badge tone="info">{events.length}</Badge>}>
          {events.length > 0 ? (
            <div className="ev-dash-list ev-dash-list--compact">
              {events.map((e) => {
                const [tone, label] = EVENT_STATUS_LABELS[e.statut] || ["grey", e.statut];
                return (
                  <div key={e.id} className="ev-dash-item">
                    <div className="ev-dash-item-main">
                      <div className="ev-dash-item-title">{e.titre}</div>
                      <div className="ev-dash-item-meta">
                        {fmtShortDate(e.date_evenement)}
                        {e.ville ? ` · ${e.ville}` : ""}
                        {` · ${e.nb_participants}/${e.capacite}`}
                      </div>
                    </div>
                    <div className="ev-dash-item-badges">
                      {e.en_attente > 0 && <Badge tone="wait">{e.en_attente}</Badge>}
                      <Badge tone={tone}>{label}</Badge>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="ev-dash-empty">Aucun événement créé pour le moment.</p>
          )}
        </Panel>
      </div>

      <AlertsList alertes={(data.alertes || []).slice(0, 3)} />
    </div>
  );
}

export default function EventDashboardModal({ open, mode, onClose }) {
  const toast = useToast();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !mode) return;
    let alive = true;
    setLoading(true);
    setData(null);
    const loader = mode === "organisateur" ? getOrganizerDashboard : getParticipantDashboard;
    loader()
      .then((res) => { if (alive) setData(res); })
      .catch((err) => { if (alive) toast(err.message || "Impossible de charger le tableau de bord."); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [open, mode, toast]);

  const isOrg = mode === "organisateur";
  const insight = data
    ? (isOrg ? organizerInsight(data) : participantInsight(data))
    : null;

  const canExport = !!data && !loading;
  const hasRows = isOrg
    ? (data?.top_evenements?.length || 0) > 0
    : (data?.evenements?.length || 0) > 0;

  const onCsv = () => {
    if (!data) return;
    if (isOrg) exportOrganizerCsv(data);
    else exportParticipantCsv(data);
    toast("Export CSV prêt.");
  };

  const onPdf = () => {
    if (!data || !insight) return;
    const ok = isOrg
      ? exportOrganizerPdf(data, insight)
      : exportParticipantPdf(data, insight);
    if (!ok) toast("Autorisez les pop-ups pour exporter en PDF.");
    else toast("Fenêtre PDF ouverte — enregistrez via Imprimer.");
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={isOrg ? "Pilotage — Espace organisateur" : "Pilotage — Mes participations"}
      width={920}
      actions={(
        <>
          {canExport && (
            <>
              <Button variant="ghost" icon={Download} onClick={onCsv} disabled={!hasRows && isOrg}>
                Exporter CSV
              </Button>
              <Button variant="ghost" icon={FileText} onClick={onPdf}>
                Exporter PDF
              </Button>
            </>
          )}
          <Button variant="navy" onClick={onClose}>Fermer</Button>
        </>
      )}
    >
      {loading ? (
        <SkeletonList />
      ) : data ? (
        isOrg
          ? <OrganizerDashboardBody data={data} onClose={onClose} />
          : <ParticipantDashboardBody data={data} />
      ) : (
        <p className="ev-dash-empty">Aucune donnée disponible.</p>
      )}
    </Modal>
  );
}
