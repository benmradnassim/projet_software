import { useCallback, useEffect, useState } from "react";
import { Activity, BarChart3, CalendarCheck2, RefreshCw, ShieldAlert } from "lucide-react";
import { useAuth } from "../../../app/AuthContext";
import { Badge, Button, PageHeader, Panel, SkeletonList } from "../../../design/components";
import { getSmartParticipationOverview, getSyntheticDemoOverview } from "../smartParticipationApi";
import "../smartParticipation.css";

const number = (value) => new Intl.NumberFormat("fr-TN", { maximumFractionDigits: 1 }).format(value ?? 0);
const percent = (value) => value == null ? "—" : `${number(value * 100)} %`;
const date = (value) => value ? new Date(value).toLocaleDateString("fr-TN") : "—";
const STATE_LABEL = {
  experimental_demo: "Expérimental · données synthétiques",
  descriptive_demo: "Descriptif · données synthétiques",
  not_available: "Artefact indisponible",
  inactive: "Inactif en production",
  rules_only: "Règles métier actives",
  descriptive_only: "Descriptif seulement",
  awaiting_real_data: "En attente de données réelles",
  real_model_not_validated: "Modèle réel non validé",
};
function Metric({ label, value, detail }) {
  return <div className="sp-metric"><span>{label}</span><strong>{value}</strong>{detail && <small>{detail}</small>}</div>;
}

function Bar({ label, value, max, detail }) {
  const width = max > 0 ? Math.min(100, Math.max(0, value / max * 100)) : 0;
  return <div className="sp-bar-row"><div><span>{label}</span><strong>{detail ?? number(value)}</strong></div><div className="sp-bar-track"><i style={{ width: `${width}%` }} /></div></div>;
}

function ModuleStatus({ module }) {
  const key = module?.status || "not_available";
  return <Badge tone={key === "experimental_demo" ? "wait" : key === "not_available" ? "grey" : "info"}>
    {STATE_LABEL[key] || key}
  </Badge>;
}

function RealStatus({ data }) {
  const modules = data?.modules || {};
  const cards = [
    ["attendance", "AI Attendance Prediction", CalendarCheck2],
    ["capacity", "AI Capacity Forecast", BarChart3],
    ["qr_security", "AI QR Security", ShieldAlert],
    ["organizer_insights", "AI Organizer Insights", Activity],
  ];
  return <>
    <Panel className="sp-real-notice">
      <p>{data.notice || "Les compteurs ci-dessous portent uniquement sur vos données dont la provenance réelle est établie."}</p>
      <small>Aucune prédiction n'est active. Les résultats inconnus restent inconnus et les alertes QR ne déclenchent aucune décision automatique.</small>
    </Panel>
    <Panel className="sp-real-events">
      <h2>Vos événements admissibles</h2>
      {!data.events?.length ? <p>Aucun événement dont la provenance complète est réelle n'est disponible.</p> : (
        <div className="sp-real-event-list">{data.events.map((event) => (
          <article key={event.id}>
            <div><strong>{event.title}</strong><span>{date(event.date)} · Capacité {number(event.capacity)}</span></div>
            <Badge tone="info">{number(event.accepted_real_participations)} participation(s) réelle(s) acceptée(s)</Badge>
          </article>
        ))}</div>
      )}
    </Panel>
    <div className="sp-module-grid">{cards.map(([key, title, Icon]) => {
      const module = modules[key] || {};
      const counts = module.counts || {};
      return <Panel key={key} className="sp-module-card">
        <div className="sp-card-title"><Icon size={21} /><h2>{title}</h2></div>
        <ModuleStatus module={{ ...module, status: module.state }} />
        <p>{module.reason || "Aucun modèle réel validé n'est disponible."}</p>
        <div className="sp-real-availability">
          <strong>{number(module.available_records)} enregistrement(s) admissible(s)</strong>
          {Object.entries(counts).map(([label, value]) => (
            <span key={label}>{label.replaceAll("_", " ")} : {number(value)}</span>
          ))}
        </div>
        {module.missing_data?.length > 0 && <>
          <h3>Données ou conditions manquantes</h3>
          <ul>{module.missing_data.map((item) => <li key={item}>{item}</li>)}</ul>
        </>}
        {module.conditions?.length > 0 && <>
          <h3>Conditions de préparation</h3>
          <ul className="sp-readiness-list">{module.conditions.map((condition) => (
            <li key={condition.label} aria-label={condition.label + ": " + condition.available + " sur " + condition.required}>
              <span>{condition.label}</span>
              <strong>{number(condition.available)} / {number(condition.required)}</strong>
            </li>
          ))}</ul>
        </>}
      </Panel>;
    })}</div>
  </>;
}
function DemoDashboard({ data }) {
  const attendance = data.modules.attendance;
  const capacity = data.modules.capacity;
  const qr = data.modules.qr_security;
  const insights = data.modules.organizer_insights;
  const maxTrend = Math.max(1, ...(attendance.trend_by_event || []).map((row) => row.accepted));
  const categories = Object.entries(insights.category_counts || {});
  return <>
    <div className="sp-filter-row">
      <label>Événement
        <select value={data.filters?.event || ""} onChange={(event) => data.onFilter?.("event", event.target.value)}>
          <option value="">Tous mes événements démo</option>
          {(data.event_options || []).map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      </label>
      <label>Du <input type="date" value={data.filters?.from || ""} onChange={(event) => data.onFilter?.("from", event.target.value)} /></label>
      <label>Au <input type="date" value={data.filters?.to || ""} onChange={(event) => data.onFilter?.("to", event.target.value)} /></label>
      <small>{data.scope === "citizen_own_demo_participations" ? "Votre compte citoyen ne voit que ses propres participations." : "Les événements sont limités aux organisateurs auxquels votre compte démo a accès."}</small>
    </div>

    <section className="sp-section">
      <div className="sp-section-heading"><div><h2>AI Attendance Prediction</h2><p>Probabilités indicatives calculées à partir des snapshots synthétiques disponibles.</p></div><ModuleStatus module={attendance} /></div>
      <Panel>
        <div className="sp-metrics-grid">
          <Metric label="Participations acceptées" value={number(attendance.accepted)} />
          <Metric label="Présences vérifiées" value={number(attendance.verified_presences)} />
          <Metric label="Absences simulées explicites" value={number(attendance.explicit_simulated_absences)} />
          <Metric label="Résultats inconnus" value={number(attendance.unknown)} detail="Conservés comme inconnus" />
        </div>
        <h3>Tendance par événement</h3>
        <div className="sp-chart">{attendance.trend_by_event?.slice(0, 20).map((row) => (
          <Bar key={row.event_id} label={row.event_title} value={row.verified_presences} max={Math.max(maxTrend, row.capacity)}
            detail={`${number(row.verified_presences)} / ${number(row.accepted)} présences / acceptées`} />
        ))}</div>
        <h3>Participations et estimation</h3>
        {!attendance.predictions?.length ? <p>Aucune participation acceptée dans ce filtre.</p> : <div className="sp-table-wrap"><table className="sp-table"><thead><tr><th>Événement</th><th>Participant</th><th>Présence estimée</th><th>Risque estimé d’absence</th><th>Résultat simulé</th></tr></thead>
          <tbody>{attendance.predictions.slice(0, 60).map((row) => <tr key={row.participation_id}>
            <td>{row.event_title}</td><td>{row.participant}</td><td>{percent(row.probability_present)}</td>
            <td>{percent(row.estimated_absence_risk)}</td><td><Badge tone={row.outcome === "verified_present" ? "ok" : row.outcome === "explicitly_absent" ? "wait" : "grey"}>{row.outcome}</Badge></td>
          </tr>)}</tbody></table></div>}
        {attendance.predictions?.length > 60 && <small>Les 60 premières lignes sont affichées; le filtre événement réduit la liste.</small>}
      </Panel>
    </section>

    <section className="sp-section">
      <div className="sp-section-heading"><div><h2>AI Capacity Forecast</h2><p>Comparaison des prévisions au nombre simulé de présences QR vérifiées.</p></div><ModuleStatus module={capacity} /></div>
      <Panel>
        {!capacity.forecasts?.length ? <p>Aucune clôture d’inscriptions démo disponible.</p> : <div className="sp-table-wrap"><table className="sp-table"><thead><tr><th>Événement</th><th>Capacité</th><th>Acceptées à la clôture</th><th>Présences prévues</th><th>Présences vérifiées simulées</th><th>Remplissage constaté</th></tr></thead>
          <tbody>{capacity.forecasts.slice(0, 80).map((row) => <tr key={row.event_id}><td>{row.event_title}</td><td>{number(row.capacity)}</td><td>{number(row.accepted_at_close)}</td><td>{row.forecast_verified_presences == null ? "—" : number(row.forecast_verified_presences)}</td><td>{number(row.verified_presences)}</td><td>{percent(row.fill_rate)}</td></tr>)}</tbody></table></div>}
      </Panel>
    </section>

    <section className="sp-section">
      <div className="sp-section-heading"><div><h2>AI QR Security</h2><p>Groupes expérimentaux et revues humaines simulées; aucune sanction ni conclusion automatique.</p></div><ModuleStatus module={qr} /></div>
      <Panel>
        <p className="sp-inline-notice">Une alerte statistique n’est pas une fraude. Les règles QR déterministes restent prioritaires.</p>
        {!qr.groups?.length ? <p>Aucun groupe QR dans ce filtre.</p> : <div className="sp-table-wrap"><table className="sp-table"><thead><tr><th>Événement / fenêtre</th><th>Tentatives</th><th>Échecs / répétitions</th><th>Score expérimental</th><th>Revue simulée</th><th>Alerte</th></tr></thead>
          <tbody>{qr.groups.slice(0, 80).map((row) => <tr key={row.group_key}><td>{row.event_title}<small>{date(row.window_start)}</small></td><td>{row.attempts}</td><td>{row.failures} / {row.repeat_count}</td><td>{row.anomaly_score ?? "—"}</td><td>{row.review || "inconclusive"}</td><td>{row.experimental_alert == null ? "—" : row.experimental_alert ? "À revoir" : "Aucune"}</td></tr>)}</tbody></table></div>}
      </Panel>
    </section>

    <section className="sp-section">
      <div className="sp-section-heading"><div><h2>AI Organizer Insights</h2><p>Les profils pré-événement et les constats rétrospectifs sont séparés.</p></div><ModuleStatus module={insights} /></div>
      <div className="sp-insights-grid">
        <Panel><h3>Pré-événement · profils KMeans</h3><p>Calendrier, ville, capacité et campagne uniquement.</p>
          <div className="sp-chart">{categories.map(([category, count]) => <Bar key={category} label={category} value={count} max={Math.max(1, ...categories.map(([, value]) => value))} />)}</div>
          <p>{number(insights.pre_event_clusters)} événement(s) avec cluster expérimental disponible.</p>
        </Panel>
        <Panel><h3>Rétrospectif · résultats après pointage</h3><p>Présences vérifiées, absences explicites et résultats inconnus sont des résultats synthétiques.</p>
          <p>{number(insights.retrospective_clusters)} événement(s) avec cluster exploratoire disponible.</p>
          <p>Les événements pré-événement et rétrospectifs restent dans des sections distinctes.</p>
        </Panel>
      </div>
      <Panel><div className="sp-table-wrap"><table className="sp-table"><thead><tr><th>Événement</th><th>Catégorie</th><th>Cluster pré-événement</th><th>Cluster rétrospectif</th><th>Inscriptions démo</th><th>Présences vérifiées</th><th>Inconnus</th></tr></thead>
        <tbody>{insights.events?.slice(0, 80).map((row) => <tr key={row.event_id}><td>{row.event_title}</td><td>{row.category}</td><td>{row.pre_event_cluster ?? "—"}</td><td>{row.retrospective_cluster ?? "—"}</td><td>{row.accepted_demo}</td><td>{row.verified_presences}</td><td>{row.unknown}</td></tr>)}</tbody></table></div></Panel>
    </section>
  </>;
}

export default function SmartParticipationPage() {
  const { user, role, isDemo } = useAuth();
  const isDemoAccount = Boolean(user?.is_demo || isDemo);
  const [data, setData] = useState(null);
  const [filters, setFilters] = useState({ event: "", from: "", to: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const refresh = useCallback(async (nextFilters = filters) => {
    setLoading(true);
    setError("");
    try {
      if (isDemoAccount) setData(await getSyntheticDemoOverview(nextFilters));
      else if (role === "organisateur" || role === "admin") setData(await getSmartParticipationOverview());
      else setData({ blocked: true });
    } catch (err) { setError(err.message || "Les informations AI Smart Participation sont indisponibles."); }
    finally { setLoading(false); }
  }, [filters, isDemoAccount, role]);
  useEffect(() => { refresh(); }, []); // initial request; filters are applied by explicit changes below
  const updateFilter = (key, value) => {
    const next = { ...filters, [key]: value };
    setFilters(next);
    refresh(next);
  };

  return <div className="pg sp-page">
    <PageHeader crumbs={[role === "citoyen" ? "Espace citoyen" : "Espace organisateur", "AI Smart Participation"]}
      title="AI Smart Participation"
      subtitle={isDemoAccount ? "Quatre modules distincts; toute sortie synthétique est signalée et inactive en production." : "État de préparation des quatre modules à partir de vos données opérationnelles admissibles."}
      actions={<Button variant="ghost" icon={RefreshCw} onClick={() => refresh()} disabled={loading}>Actualiser</Button>} />
    {loading && <Panel><SkeletonList rows={5} /></Panel>}
    {error && <Panel><p role="alert">{error}</p><Button variant="ghost" onClick={() => refresh()}>Réessayer</Button></Panel>}
    {!loading && data?.blocked && <Panel><p>Cette vue est réservée aux organisateurs et administrateurs autorisés. Les comptes de démonstration utilisent leur espace synthétique séparé.</p></Panel>}
    {!loading && data?.demo && data?.synthetic && <DemoDashboard data={{ ...data, onFilter: updateFilter }} />}
    {!loading && data?.modules && !data?.synthetic && <RealStatus data={data} />}
  </div>;
}
