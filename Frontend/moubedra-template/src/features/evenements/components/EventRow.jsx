import { Link } from "react-router-dom";
import { CalendarDays, MapPin, Pencil, QrCode, Trash2, Users } from "lucide-react";
import { Badge, Button, ProgressBar } from "../../../design/components";
import { percent } from "../../../lib/format";

const EVENT_STATUS = {
  planifie: ["ok", "Planifié"],
  complet: ["wait", "Complet"],
  annule: ["no", "Annulé"],
  termine: ["grey", "Terminé"],
};

const PARTICIPATION_STATUS = {
  acceptee: ["ok", "Acceptée"],
  en_attente: ["wait", "En attente"],
  refusee: ["no", "Refusée"],
  annulee: ["grey", "Annulée"],
};

function fmtDate(iso) {
  if (!iso) return "Date à confirmer";
  const d = new Date(iso);
  return d.toLocaleString("fr-TN", { dateStyle: "medium", timeStyle: "short" });
}

export default function EventRow({
  evenement: e,
  currentUser,
  onEdit,
  onDelete,
  onManage,
  onParticipate,
  onShowQr,
  onEditParticipation,
  onCancelParticipation,
  pendingCount = 0,
  hideParticipationActions = false,
  matchScore = null,
  matchReasons = null,
}) {
  const isOwner = currentUser && String(e.organisateur) === String(currentUser.id);
  const ma = e.ma_participation;
  const isFull = e.statut === "complet" || (e.capacite > 0 && (e.nb_participants ?? 0) >= e.capacite);
  const canParticipate =
    !hideParticipationActions &&
    currentUser &&
    !isOwner &&
    ["citoyen", "organisateur"].includes(currentUser.role) &&
    e.statut === "planifie" &&
    !isFull &&
    (!ma || ma.statut === "annulee");
  const cover = e.image || "/media/covers/cover-community.svg";
  const [evTone, evLabel] = EVENT_STATUS[e.statut] || ["grey", e.statut || "Planifié"];
  const [maTone, maLabel] = ma ? PARTICIPATION_STATUS[ma.statut] || ["grey", ma.statut] : [null, null];
  const isPastParticipated = ma?.statut === "acceptee" && e.statut === "termine";

  return (
    <article className="panel ev-row-card">
      <img
        src={cover}
        alt=""
        loading="lazy"
        style={e.image_position ? { objectPosition: e.image_position } : undefined}
        onError={(ev) => { ev.currentTarget.src = "/media/covers/cover-community.svg"; }}
      />
      <div style={{ display: "grid", gap: 8, alignContent: "start" }}>
        <div className="row" style={{ justifyContent: "space-between", gap: 12, alignItems: "flex-start" }}>
          <div>
            <h3 style={{ margin: 0 }}><Link to={`/evenements/${e.id}`}>{e.titre}</Link></h3>
            <div className="meta2" style={{ display: "flex", gap: 12, flexWrap: "wrap", color: "var(--muted)", marginTop: 4 }}>
              <span className="row" style={{ gap: 4 }}><CalendarDays size={14} /> {fmtDate(e.date_evenement)}</span>
              {[e.lieu, e.ville].filter(Boolean).length > 0 && (
                <span className="row" style={{ gap: 4 }}><MapPin size={14} /> {[e.lieu, e.ville].filter(Boolean).join(", ")}</span>
              )}
              {e.organisateur_nom && <span>par {e.organisateur_nom}</span>}
            </div>
          </div>
          <Badge tone={evTone} className={evTone === "ok" ? "ev-status-planifie" : ""}>
            <span className="ev-status-dot" aria-hidden="true"></span>
            {evLabel}
          </Badge>
          {matchScore != null && matchScore > 0 && matchReasons && matchReasons.length > 0 && (
            <span className="ev-match-badge" title={matchReasons.join(" · ")}>
              <span className="ev-match-dot" aria-hidden="true"></span>
              Match {matchScore}%
            </span>
          )}
        </div>
        {e.description && (
          <p style={{ margin: 0, color: "var(--muted)" }}>
            {e.description.length > 160 ? `${e.description.slice(0, 160)}…` : e.description}
          </p>
        )}
        <div style={{ maxWidth: 360 }}>
          <div className="row" style={{ justifyContent: "space-between", fontSize: 13, color: "var(--muted)", gap: 8, flexWrap: "wrap" }}>
            <span className="row" style={{ gap: 4 }}><Users size={14} /> {e.nb_participants ?? 0}/{e.capacite || "—"}</span>
            {ma && ma.statut !== "annulee" && (
              <Badge tone={isPastParticipated ? "grey" : maTone}>
                {isPastParticipated ? "Participé · Terminé" : `Ma demande : ${maLabel}`}
              </Badge>
            )}
          </div>
          {e.capacite > 0 && (
            <ProgressBar value={percent(e.nb_participants ?? 0, e.capacite || 1)} label={`${e.nb_participants ?? 0} participants sur ${e.capacite}`} />
          )}
        </div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 4 }}>
          <Button size="sm" variant="ghost" to={`/evenements/${e.id}`}>Détails</Button>
          {isOwner && (
            <>
              <Button size="sm" variant="ghost" icon={Pencil} onClick={() => onEdit?.(e)}>Modifier</Button>
              <Button size="sm" variant="ghost" icon={Trash2} onClick={() => onDelete?.(e)}>Supprimer</Button>
              <Button size="sm" variant="navy" onClick={() => onManage?.(e)}>
                {pendingCount > 0 ? `Demandes (${pendingCount})` : "Gérer les participations"}
              </Button>
            </>
          )}
          {canParticipate && <Button size="sm" onClick={() => onParticipate?.(e)}>Participer</Button>}
          {!isOwner && ma?.statut === "acceptee" && e.statut !== "termine" && onShowQr && (
            <Button size="sm" variant="navy" icon={QrCode} onClick={() => onShowQr(ma.id)}>Mon QR code</Button>
          )}
          {!isOwner && ma?.statut === "en_attente" && onEditParticipation && (
            <Button size="sm" variant="ghost" icon={Pencil} onClick={() => onEditParticipation(ma)}>Modifier ma demande</Button>
          )}
          {!isOwner && ma?.statut === "en_attente" && onCancelParticipation && (
            <Button size="sm" variant="ghost" onClick={() => onCancelParticipation(ma, e)}>Annuler</Button>
          )}
        </div>
      </div>
    </article>
  );
}
