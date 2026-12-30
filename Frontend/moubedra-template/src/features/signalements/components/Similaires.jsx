import { useState } from 'react';
import { Copy } from 'lucide-react';
import { Button, useToast } from '../../../design/components';
import { listSimilaires } from '../api';

export default function Similaires({ id }) {
  const toast = useToast();
  const [liste, setListe] = useState(null);
  const [loading, setLoading] = useState(false);

  const chercher = async () => {
    setLoading(true);
    try {
      setListe(await listSimilaires(id));
    } catch (err) {
      toast(err?.message || 'Recherche impossible');
    } finally {
      setLoading(false);
    }
  };

  if (liste === null) {
    return (
      <Button variant="ghost" size="sm" icon={Copy}
              onClick={chercher} disabled={loading}>
        {loading ? 'Recherche...' : 'Similaires'}
      </Button>
    );
  }

  if (liste.length === 0) return <small className="muted">Aucun similaire</small>;

  return (
    <ul style={{ margin: 0, paddingLeft: 16 }}>
      {liste.map((s) => (
        <li key={s.id}>
          <small>
            #{s.id} · {s.meme_contenu ? 'même contenu' : `${Math.round(s.score * 100)} %`}
            {' : '}{s.description}
          </small>
        </li>
      ))}
    </ul>
  );
}