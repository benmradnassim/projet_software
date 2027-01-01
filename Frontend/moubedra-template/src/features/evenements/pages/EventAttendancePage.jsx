import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { AlertCircle, CalendarCheck, CheckCircle2, CircleHelp, LockKeyhole, UserRoundX } from "lucide-react";
import { Badge, Button, PageHeader, Panel, SkeletonList, useToast } from "../../../design/components";
import { closeEventAttendance, closeEventRegistrations, confirmEventAbsences, getEventAttendance, getEventRegistrationClosure } from "../attendanceApi";
import "../attendance.css";

const labels = {
  verified_present: ["ok", "Présence vérifiée"],
  explicitly_absent: ["no", "Absence confirmée"],
  unknown: ["wait", "Résultat inconnu"],
};

function Stat({ icon: Icon, label, value }) {
  return <div className="attendance-stat"><Icon size={19} /><span>{label}</span><strong>{value}</strong></div>;
}

export default function EventAttendancePage() {
  const { id } = useParams();
  const toast = useToast();
  const [summary, setSummary] = useState(null);
  const [registrationClosure, setRegistrationClosure] = useState(null);
  const [selected, setSelected] = useState([]);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [attendance, registrations] = await Promise.all([
        getEventAttendance(id),
        getEventRegistrationClosure(id),
      ]);
      setSummary(attendance);
      setRegistrationClosure(registrations);
    }
    catch (err) { setError(err.message || "Impossible de charger le pointage."); }
    finally { setLoading(false); }
  }, [id]);
  useEffect(() => { reload(); }, [reload]);

  const unknownRows = useMemo(
    () => (summary?.participants || []).filter((row) => row.outcome === "unknown"),
    [summary],
  );
  const eventHasPassed = summary?.event_date && new Date(summary.event_date).getTime() <= Date.now();
  const toggle = (participationId) => setSelected((current) => current.includes(participationId)
    ? current.filter((value) => value !== participationId)
    : [...current, participationId]);

  const closePointage = async () => {
    if (!window.confirm("Clôturer le pointage ? Les QR codes de cet événement ne pourront plus enregistrer de nouvelle présence. Les participants non scannés resteront inconnus.")) return;
    setWorking(true);
    try {
      await closeEventAttendance(id);
      toast("Pointage clôturé. Aucune absence n’a été confirmée automatiquement.");
      await reload();
    } catch (err) { toast(err.message || "Impossible de clôturer le pointage."); }
    finally { setWorking(false); }
  };

  const closeRegistrations = async () => {
    if (!window.confirm("Clôturer les inscriptions ? Le nombre d’acceptations sera enregistré dans un snapshot historique et aucune demande ne pourra ensuite être acceptée.")) return;
    setWorking(true);
    try {
      await closeEventRegistrations(id);
      toast("Inscriptions clôturées. Leur volume est enregistré avec sa provenance.");
      await reload();
    } catch (err) { toast(err.message || "Impossible de clôturer les inscriptions."); }
    finally { setWorking(false); }
  };

  const confirmAbsences = async () => {
    if (!selected.length) return;
    if (!window.confirm(`Confirmer explicitement l’absence de ${selected.length} participant(s) ? Cette décision sera attribuée à votre compte.`)) return;
    setWorking(true);
    try {
      await confirmEventAbsences(id, selected);
      setSelected([]);
      toast("Absence(s) enregistrée(s) avec votre identité et l’heure de décision.");
      await reload();
    } catch (err) { toast(err.message || "Impossible d’enregistrer les absences."); }
    finally { setWorking(false); }
  };

  return (
    <div className="pg attendance-page">
      <PageHeader
        crumbs={["Espace organisateur", "Mes événements", "Pointage"]}
        title="Pointage et présences"
        subtitle="Les présences vérifiées, absences confirmées et résultats inconnus restent distincts."
        actions={<Button variant="ghost" onClick={reload} disabled={loading}>Actualiser</Button>}
      />
      {loading && <Panel><SkeletonList rows={4} /></Panel>}
      {error && <Panel><p role="alert">{error}</p></Panel>}
      {!loading && summary?.demo && <Panel><p><strong>Démonstration — résultats synthétiques.</strong> Présences vérifiées, absences simulées et résultats inconnus restent distincts.</p></Panel>}
      {!loading && summary && (
        <>
          <Panel>
            <div className="attendance-stats">
              <Stat icon={CalendarCheck} label="Participations acceptées" value={summary.participations_acceptees} />
              <Stat icon={CheckCircle2} label="Présences vérifiées" value={summary.presences_verifiees} />
              <Stat icon={UserRoundX} label="Absences confirmées" value={summary.absences_confirmees} />
              <Stat icon={CircleHelp} label="Résultats inconnus" value={summary.resultats_inconnus} />
            </div>
            {summary.taux_presence_resultats_qualifies !== null && (
              <p className="attendance-rate">
                Taux parmi les résultats qualifiés : <strong>{summary.taux_presence_resultats_qualifies} %</strong>
                <span> — {summary.presences_verifiees} présence(s) sur {summary.denominateur_taux} résultat(s) qualifié(s).</span>
              </p>
            )}
            {summary.taux_presence_final !== null && <p>Taux final sur les participations acceptées : <strong>{summary.taux_presence_final} %</strong>.</p>}
            {!summary.coherent && <p role="alert" className="attendance-warning"><AlertCircle size={17} /> Les totaux de pointage sont incohérents; aucune valeur prédictive ne doit être calculée.</p>}
          </Panel>

          <Panel>
            <div className="attendance-close-row">
              <div>
                <h2 style={{ margin: 0 }}>Clôture des inscriptions</h2>
                {registrationClosure?.inscriptions_cloturees
                  ? <p className="muted">Snapshot pris le {new Date(registrationClosure.closed_at).toLocaleString("fr-TN")} · {registrationClosure.accepted_count_at_close} acceptée(s), dont {registrationClosure.accepted_real_count_at_close} réelle(s), {registrationClosure.accepted_demo_count_at_close} démo et {registrationClosure.accepted_unknown_count_at_close} d’origine inconnue.</p>
                  : <p className="muted">La clôture enregistre séparément les acceptations réelles, démo et d’origine inconnue. Elle est distincte du pointage.</p>}
              </div>
              {registrationClosure?.inscriptions_cloturees
                ? <Badge tone="grey"><LockKeyhole size={14} /> Inscriptions clôturées</Badge>
                : <Button variant="navy" onClick={closeRegistrations} disabled={working || !summary?.event_date || new Date(summary.event_date).getTime() <= Date.now()}>Clôturer les inscriptions</Button>}
            </div>
            {!registrationClosure?.inscriptions_cloturees && summary?.event_date && new Date(summary.event_date).getTime() <= Date.now() && <p className="muted">Les inscriptions doivent être clôturées avant la date de l’événement.</p>}
          </Panel>

          <Panel>
            <div className="attendance-close-row">
              <div>
                <h2 style={{ margin: 0 }}>Clôture du pointage</h2>
                <p className="muted" style={{ marginBottom: 0 }}>
                  {summary.pointage_cloture
                    ? `Clôturé le ${new Date(summary.cloture_at).toLocaleString("fr-TN")}${summary.cloture_par_nom ? ` par ${summary.cloture_par_nom}` : ""}. Les résultats inconnus ne sont pas automatiquement des absences.`
                    : "Le statut « Terminé » de l’événement ne clôture pas son pointage."}
                </p>
              </div>
              {summary.pointage_cloture
                ? <Badge tone="grey"><LockKeyhole size={14} /> Pointage clôturé</Badge>
                : <Button variant="navy" onClick={closePointage} disabled={working || !eventHasPassed}>Clôturer le pointage</Button>}
            </div>
            {!summary.pointage_cloture && !eventHasPassed && <p className="muted">La clôture sera disponible après la date de l’événement.</p>}
          </Panel>

          <Panel>
            <div className="attendance-close-row">
              <h2 style={{ margin: 0 }}>Participations acceptées</h2>
              {summary.pointage_cloture && unknownRows.length > 0 && (
                <Button variant="navy" onClick={confirmAbsences} disabled={working || selected.length === 0}>
                  Confirmer les absences sélectionnées ({selected.length})
                </Button>
              )}
            </div>
            <div className="attendance-participant-list">
              {summary.participants.length === 0 && <p>Aucune participation acceptée pour cet événement.</p>}
              {summary.participants.map((participant) => {
                const [tone, label] = labels[participant.outcome] || labels.unknown;
                const canConfirm = summary.pointage_cloture && participant.outcome === "unknown";
                return (
                  <div className="attendance-participant" key={participant.participation_id}>
                    <div className="attendance-participant-name">
                      {canConfirm && <input aria-label={`Sélectionner ${participant.participant_name} pour confirmation d’absence`} type="checkbox" checked={selected.includes(participant.participation_id)} onChange={() => toggle(participant.participation_id)} />}
                      <strong>{participant.participant_name || `Participation #${participant.participation_id}`}</strong>
                    </div>
                    <Badge tone={tone}>{label}</Badge>
                  </div>
                );
              })}
            </div>
          </Panel>

          <Panel>
            <h2>Données pour la future prédiction</h2>
            <p>Cette page collecte des résultats explicites. Les résultats inconnus sont exclus du dataset. Aucun modèle de présence n’est entraîné ou activé actuellement.</p>
          </Panel>
        </>
      )}
    </div>
  );
}
