import { useState } from 'react';
import { History, ScanFace, ShieldAlert } from 'lucide-react';
import { Badge, Button, Modal, SkeletonList } from '../../../design/components';
import { formatDate, formatTime } from '../../../lib/format';
import { useApi } from '../../../lib/useApi';
import { getMesConnexions } from '../api';

const TON_RESULTAT = { reussie: 'ok', verification: 'wait', echec_mot_de_passe: 'no', echec_code: 'no', echec_visage: 'no' };

/** Score de risque 0-1 -> « 71 % ». */
export const pourcentRisque = (score) => (score === null || score === undefined ? '—' : `${Math.round(score * 100)} %`);

/** Une tentative de connexion : quand, d'où, résultat, et pourquoi l'IA l'a jugée suspecte. */
export function LigneConnexion({ c, children }) {
  return (
    <li className={`cnx${c.suspecte ? ' suspecte' : ''}`}>
      <div className="cnx-tete">
        <b>{c.appareil || 'Appareil inconnu'}</b>
        <Badge tone={TON_RESULTAT[c.resultat] || 'grey'}>{c.resultat_label}</Badge>
        {c.methode === 'visage' && (
          <Badge tone="info" icon={ScanFace}>
            Visage
          </Badge>
        )}
        {c.suspecte && (
          <Badge tone="no" icon={ShieldAlert}>
            Inhabituelle · risque {pourcentRisque(c.score_risque)}
          </Badge>
        )}
      </div>
      <small className="muted">
        {formatDate(c.date)} à {formatTime(c.date)} · IP {c.ip || 'inconnue'}
      </small>
      {c.suspecte && c.motifs?.length > 0 && <small className="cnx-motifs">{c.motifs.join(' · ')}</small>}
      {children}
    </li>
  );
}

/**
 * Ligne « Activité de connexion » du panneau Sécurité (Mon compte).
 * Chaque connexion reçoit un score de risque calculé par l'IA du back (detection.py) ;
 * une connexion inhabituelle demande un code envoyé par e-mail.
 */
export default function ActiviteConnexion() {
  const [open, setOpen] = useState(false);
  const { data: connexions, loading, error } = useApi(() => (open ? getMesConnexions() : null), [open]);
  const suspectes = (connexions || []).filter((c) => c.suspecte).length;

  return (
    <>
      <div className="row" style={{ marginTop: 14 }}>
        <span className="ic2" style={{ background: 'var(--info-bg)', color: 'var(--navy)' }} aria-hidden="true">
          <History size={19} />
        </span>
        <div className="gw">
          <h4 style={{ font: '700 16px var(--display)', color: 'var(--navy)' }}>Activité de connexion</h4>
          <small className="muted">Une connexion inhabituelle (nouvel appareil, nouveau réseau…) est repérée et vérifiée par un code envoyé par e-mail.</small>
        </div>
        <Button variant="ghost" size="sm" onClick={() => setOpen(true)}>
          Voir
        </Button>
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title="Activité de connexion">
        {loading || !connexions ? (
          error ? <p className="muted">{error.message}</p> : <SkeletonList />
        ) : connexions.length === 0 ? (
          <p className="muted">Aucune connexion enregistrée pour l’instant.</p>
        ) : (
          <>
            <p style={{ color: 'var(--text-2)', marginTop: 0 }}>
              {suspectes
                ? `${suspectes} connexion${suspectes > 1 ? 's' : ''} inhabituelle${suspectes > 1 ? 's' : ''} parmi les dernières. Si ce n’était pas vous, changez votre mot de passe et activez la double authentification.`
                : 'Rien d’inhabituel dans vos dernières connexions.'}
            </p>
            <ul className="cnx-liste">
              {connexions.map((c) => (
                <LigneConnexion key={c.id} c={c} />
              ))}
            </ul>
          </>
        )}
      </Modal>
    </>
  );
}
