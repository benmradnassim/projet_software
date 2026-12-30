import { useEffect, useState } from 'react';
import { Panel } from '../../../design/components';
import { getStatistiques } from '../api';

const LIBELLES = {
  autre: 'Autre',
  insultes: 'Insultes',
  expressions_vulgaires: 'Expressions vulgaires',
  harcelement: 'Harcèlement',
  menaces: 'Menaces',
  discrimination: 'Discrimination',
  discours_haineux: 'Discours haineux',
};

export default function Statistiques({ refresh }) {
  const [stats, setStats] = useState(null);

  useEffect(() => {
    getStatistiques().then(setStats).catch(() => setStats(null));
  }, [refresh]);

  if (!stats) return null;

  const cartes = [
    ['Total', stats.total],
    ['En attente', stats.en_attente],
    ['Traités', stats.traites],
    ['À vérifier', stats.a_verifier],
  ];

  return (
    <Panel style={{ marginBottom: 16 }}>
      <div style={{ display: 'grid', gap: 12,
                    gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))' }}>
        {cartes.map(([titre, valeur]) => (
          <div key={titre} style={{ border: '1px solid #e5e7eb', borderRadius: 10, padding: 12 }}>
            <small className="muted">{titre}</small>
            <div style={{ fontSize: 28, fontWeight: 700, color: 'var(--navy)' }}>{valeur}</div>
          </div>
        ))}
      </div>

      <h3 style={{ margin: '16px 0 8px' }}>Par catégorie IA</h3>
      {stats.par_categorie.map(({ categorie, nombre }) => (
        <div key={categorie || 'vide'}
             style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
          <span style={{ width: 170 }}>
            {categorie ? LIBELLES[categorie] ?? categorie : 'Non analysé'}
          </span>
          <div style={{ flex: 1, background: '#eef1f6', borderRadius: 6 }}>
            <div style={{ width: `${(nombre / stats.total) * 100}%`, height: 10,
                          background: 'var(--navy)', borderRadius: 6 }} />
          </div>
          <b style={{ width: 30, textAlign: 'right' }}>{nombre}</b>
        </div>
      ))}
    </Panel>
  );
}