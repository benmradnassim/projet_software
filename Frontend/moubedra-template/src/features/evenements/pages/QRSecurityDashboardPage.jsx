import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldAlert, XCircle } from "lucide-react";
import { Badge, Button, PageHeader, Panel, SkeletonList, useToast } from "../../../design/components";
import { getQrSecurityData, reviewQrObservationGroup } from "../qrSecurityApi";
import "../qrSecurity.css";

const severityTone = { info: "info", low: "wait", medium: "wait", high: "no" };
const fmt = (value) => value ? new Date(value).toLocaleString("fr-TN") : "—";

function Stat({ icon: Icon, label, value, tone }) {
  return <div className={`qr-security-stat ${tone}`}><Icon size={19} /><span>{label}</span><strong>{value}</strong></div>;
}

export default function QRSecurityDashboardPage() {
  const toast = useToast();
  const [data, setData] = useState(null);
  const [choices, setChoices] = useState({});
  const [working, setWorking] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try { setData(await getQrSecurityData()); }
    catch (err) { setError(err.message || "Les données de sécurité QR sont indisponibles."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);

  const submitReview = async (group) => {
    const selection = choices[group.group_key] || {
      decision: group.decision || "inconclusive",
      reason: group.reason || "insufficient_context",
    };
    setWorking(group.group_key);
    try {
      await reviewQrObservationGroup(group.group_key, selection.decision, selection.reason);
      toast(group.review_id ? "Correction de revue ajoutée à l’historique." : "Revue humaine enregistrée.");
      await refresh();
    } catch (err) { toast(err.message || "Impossible d’enregistrer la revue."); }
    finally { setWorking(""); }
  };

  return (
    <div className="pg qr-security-page">
      <PageHeader
        crumbs={["Espace organisateur", "Sécurité QR"]}
        title="Sécurité des validations QR"
        subtitle="Historique des validations et anomalies techniques, sans conclusion automatique de fraude."
        actions={<Button variant="ghost" icon={RefreshCw} onClick={refresh} disabled={loading}>Actualiser</Button>}
      />
      {data?.demo && <Panel><p><strong>Démonstration — données synthétiques.</strong> Les alertes affichées sont expérimentales et ne prouvent jamais une fraude.</p></Panel>}
      {error && <Panel><p role="alert">{error}</p><Button variant="ghost" onClick={refresh}>Réessayer</Button></Panel>}
      {loading && <Panel><SkeletonList rows={4} /></Panel>}
      {!loading && data?.stats && (
        <>
          <Panel>
            <div className="qr-security-stats">
              <Stat icon={CheckCircle2} label="Validations réussies" value={data.stats.reussies} tone="ok" />
              <Stat icon={XCircle} label="Tentatives échouées" value={data.stats.echouees} tone="no" />
              <Stat icon={AlertTriangle} label="Anomalies signalées" value={data.stats.anomalies} tone="wait" />
              <Stat icon={ShieldAlert} label="Comportements inhabituels" value={data.stats.comportements_inhabituels} tone="info" />
            </div>
            <p className="qr-security-note">Les erreurs de format ou codes inconnus sont distingués des comportements inhabituels. Une alerte ne prouve pas une fraude. Les statistiques portent sur les journaux encore conservés.</p>
          </Panel>
          <Panel>
            <h2>Fenêtres d’observation à examiner</h2>
            <p className="qr-security-note">Les fenêtres agrègent des journaux sans code QR brut ni identité de participant. Un échec ou une répétition peut être technique ou attendu; aucune revue ne conclut à une fraude.</p>
            {!data.observationGroups?.length ? <p>Aucune fenêtre avec échec ou répétition à examiner.</p> : (
              <div className="qr-security-list">
                {data.observationGroups.map((group) => {
                  const selection = choices[group.group_key] || {
                    decision: group.decision || "inconclusive",
                    reason: group.reason || "insufficient_context",
                  };
                  return (
                    <article className="qr-security-row" key={group.group_key}>
                      <div className="qr-security-row-head">
                        <strong>{group.target_title}</strong>
                        <span>{fmt(group.window_start)} — {fmt(group.window_end)}</span>
                      </div>
                      <p>{group.attempt_count} tentative(s) · {group.successful_attempts} réussie(s) · {group.failed_attempts} échouée(s) · {group.repeated_fingerprint_attempts} répétition(s) de code</p>
                      {group.decision && <p>Dernière revue : <Badge tone={group.decision === "unusual" ? "wait" : group.decision === "expected" ? "ok" : "grey"}>{group.decision}</Badge> · {group.reason}</p>}
                      <div className="qr-observation-review-controls">
                        <label>Résultat de revue
                          <select value={selection.decision} onChange={(event) => setChoices((current) => ({ ...current, [group.group_key]: { ...selection, decision: event.target.value } }))}>
                            <option value="expected">Comportement attendu</option>
                            <option value="unusual">Comportement inhabituel</option>
                            <option value="inconclusive">Non concluant</option>
                          </select>
                        </label>
                        <label>Motif
                          <select value={selection.reason} onChange={(event) => setChoices((current) => ({ ...current, [group.group_key]: { ...selection, reason: event.target.value } }))}>
                            <option value="normal_activity">Activité attendue</option>
                            <option value="technical_issue">Incident technique</option>
                            <option value="repeated_validation">Validations répétées à examiner</option>
                            <option value="context_mismatch">Incohérence de contexte</option>
                            <option value="insufficient_context">Contexte insuffisant</option>
                            <option value="other">Autre motif</option>
                          </select>
                        </label>
                        <Button variant="ghost" onClick={() => submitReview(group)} disabled={working === group.group_key}>
                          {group.review_id ? "Ajouter une correction" : "Enregistrer la revue"}
                        </Button>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </Panel>
          <Panel>
            <h2>Dernières tentatives</h2>
            {data.attempts.length === 0 ? <p>Aucune tentative QR enregistrée pour vos activités.</p> : (
              <div className="qr-security-list">
                {data.attempts.map((attempt) => (
                  <article className="qr-security-row" key={attempt.id}>
                    <div className="qr-security-row-head">
                      <strong>{attempt.target_title || (attempt.target_type === "inconnu" ? "Objet non identifié" : attempt.target_type)}</strong>
                      <span>{fmt(attempt.attempted_at)}</span>
                    </div>
                    <div className="qr-security-row-head">
                      <span>{attempt.succeeded ? "Validation réussie" : "Validation échouée"}</span>
                      {attempt.anomaly_category && <Badge tone={severityTone[attempt.severity] || "info"}>{attempt.anomaly_category} · {attempt.severity}</Badge>}
                    </div>
                    {attempt.explanation && <p>{attempt.explanation}</p>}
                  </article>
                ))}
              </div>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}
