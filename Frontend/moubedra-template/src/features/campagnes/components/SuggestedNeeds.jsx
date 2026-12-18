import { useState } from 'react';
import { Plus, Sparkles } from 'lucide-react';
import { Button } from '../../../design/components';
import { IS_DEMO } from '../../../lib/api';
import { suggererBesoins } from '../api';

const normaliser = (nom) => nom.trim().toLocaleLowerCase('fr');

export default function SuggestedNeeds({
  titre,
  description,
  articles,
  onAjouter,
}) {
  const [analyse, setAnalyse] = useState({});

  const suggerer = async () => {
    if (IS_DEMO) {
      setAnalyse({
        erreur: 'Activez le mode connecté pour utiliser les suggestions.',
      });
      return;
    }

    setAnalyse({ chargement: true });

    try {
      const resultats = await suggererBesoins({ titre, description });
      setAnalyse({ resultats });
    } catch (error) {
      setAnalyse({
        erreur: error.message || 'Impossible de suggérer des articles.',
      });
    }
  };

  return (
    <div style={{ marginBottom: 12 }}>
      <Button
        size="sm"
        variant="soft"
        icon={Sparkles}
        loading={analyse.chargement}
        loadingText="Calcul des suggestions…"
        disabled={analyse.chargement || !titre.trim() || !description.trim()}
        onClick={suggerer}
      >
        Suggérer des articles
      </Button>

      {analyse.erreur && <p role="alert">{analyse.erreur}</p>}

      {analyse.resultats?.length === 0 && (
        <p role="status">Aucun article suggéré pour ce texte.</p>
      )}

      {analyse.resultats?.length > 0 && (
        <ul style={{ margin: '8px 0 0', padding: 0, listStyle: 'none' }}>
          {analyse.resultats.map(({ article }) => {
            const ajoute = articles.some(
              (nom) => normaliser(nom) === normaliser(article)
            );

            return (
              <li key={article} className="row" style={{ gap: 8, marginBottom: 6 }}>
                <span>{article}</span>
                <Button
                  size="sm"
                  variant="ghost"
                  icon={Plus}
                  disabled={ajoute}
                  aria-label={ajoute ? `${article} déjà ajouté` : `Ajouter ${article}`}
                  onClick={() => onAjouter(article)}
                >
                  {ajoute ? 'Déjà ajouté' : 'Ajouter'}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}