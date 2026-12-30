import { useState } from 'react';
import { Modal } from '../../../design/components';
import { useApi } from '../../../lib/useApi';
import { listCampagnesALier } from '../api';

const simplifier = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

function Liste({ onPick }) {
  const { data, loading, error } = useApi(listCampagnesALier, [], []);
  const [q, setQ] = useState('');
  const trouvees = data.filter((c) => simplifier(`${c.titre} ${c.organisateur_nom || ''}`).includes(simplifier(q.trim())));
  return (
    <>
      <label htmlFor="campagne-recherche" className="sr-only">
        Rechercher une campagne
      </label>
      <input id="campagne-recherche" className="inp3" placeholder="Rechercher une campagne…" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="camp-list" aria-busy={loading}>
        {trouvees.map((c) => (
          <button key={c.id} type="button" className="mini" onClick={() => onPick(c)}>
            <span>
              <b>{c.titre}</b>
              <small>{[c.categorie, c.organisateur_nom].filter(Boolean).join(' · ')}</small>
            </span>
          </button>
        ))}
        {(loading || error || !trouvees.length) && (
          <p className="pmeta" role="status">
            {loading ? 'Chargement…' : error ? error.message : 'Aucune campagne en cours trouvée.'}
          </p>
        )}
      </div>
    </>
  );
}

/** Choix de la campagne à lier à une publication. */
export default function CampaignPicker({ open, onClose, onPick }) {
  return (
    <Modal open={open} onClose={onClose} title="Lier une campagne">
      <Liste onPick={onPick} />
    </Modal>
  );
}
