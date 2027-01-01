import { Ban, ShieldAlert } from 'lucide-react';
import { Button, Panel, SkeletonList } from '../../../design/components';
import { useApi } from '../../../lib/useApi';
import { listConnexionsSuspectes } from '../api';
import { LigneConnexion } from './ActiviteConnexion';

/**
 * Panneau admin « Connexions suspectes » (page Utilisateurs) : les connexions que l'IA a jugées
 * inhabituelles, tous comptes confondus. `onSuspendre(utilisateur)` ouvre la confirmation de suspension ;
 * `statutDe(id)` donne le statut à jour du compte s'il est dans la liste de la page (après une suspension).
 */
export default function ConnexionsSuspectes({ onSuspendre, moiId, statutDe }) {
  const { data: connexions, loading, error } = useApi(listConnexionsSuspectes, [], []);

  return (
    <Panel style={{ marginTop: 16 }}>
      <h3 className="h" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <ShieldAlert size={20} aria-hidden="true" /> Connexions suspectes
      </h3>
      <p className="muted" style={{ marginTop: 0 }}>
        Repérées par l’IA : nouveau réseau, nouvel appareil, échecs répétés ou écart avec les habitudes du compte. Sans 2FA, la personne a dû confirmer avec un code reçu par e-mail.
      </p>
      {loading ? (
        <SkeletonList />
      ) : error ? (
        <p className="muted">{error.message}</p>
      ) : connexions.length === 0 ? (
        <p className="muted">Aucune connexion suspecte récente.</p>
      ) : (
        <ul className="cnx-liste">
          {connexions.map((c) => (
            <LigneConnexion key={c.id} c={c}>
              <div className="cnx-compte">
                <span>
                  <b>{c.utilisateur.nom_complet}</b> <small className="muted">{c.utilisateur.email}</small>
                </span>
                {(statutDe?.(c.utilisateur.id) ?? c.utilisateur.statut) === 'actif' && c.utilisateur.id !== moiId && (
                  <Button size="sm" variant="danger-soft" icon={Ban} onClick={() => onSuspendre(c.utilisateur)}>
                    Suspendre le compte
                  </Button>
                )}
              </div>
            </LigneConnexion>
          ))}
        </ul>
      )}
    </Panel>
  );
}
