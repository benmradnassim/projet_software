import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Sparkles } from 'lucide-react';
import {
  Button,
  DataTable,
  Input,
  Modal,
  ProgressBar,
  Select,
} from '../../../design/components';
import { IS_DEMO } from '../../../lib/api';
import { comparerCampagne } from '../api';

const normaliser = (texte) =>
  (texte ?? '')
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLocaleLowerCase('fr');

const colonnes = [
  {
    key: 'titre',
    header: 'Campagne',
    render: (campagne) => (
      <Link
        to={`/campagnes/${campagne.id}`}
        style={{
          color: 'var(--navy)',
          fontWeight: 700,
          overflowWrap: 'anywhere',
        }}
      >
        {campagne.titre}
      </Link>
    ),
  },
  { key: 'categorie', header: 'Catégorie' },
  {
    key: 'similarite',
    header: 'Similarité',
    align: 'right',
    width: 125,
    render: (campagne) => (
      <div style={{ minWidth: 90 }}>
        <strong style={{ color: 'var(--navy)' }}>
          {campagne.similarite} %
        </strong>
        <div style={{ marginTop: 6 }}>
          <ProgressBar
            value={campagne.similarite}
            label={`Similarité : ${campagne.similarite} %`}
          />
        </div>
      </div>
    ),
  },
];

export default function CompareCampaignButton({
  campagneId,
  titre,
  description,
  categorie,
}) {
  const [ouvert, setOuvert] = useState(false);
  const [analyse, setAnalyse] = useState({});
  const [recherche, setRecherche] = useState('');
  const [tri, setTri] = useState('decroissant');

  const resultats = analyse.resultats ?? [];
  const terme = normaliser(recherche.trim());
  const lignes = resultats
    .filter((campagne) =>
      normaliser(campagne.titre).includes(terme)
      || normaliser(campagne.categorie).includes(terme)
    )
    .sort((a, b) =>
      tri === 'croissant'
        ? a.similarite - b.similarite
        : b.similarite - a.similarite
    );

  const comparer = async () => {
    setRecherche('');
    setTri('decroissant');
    setOuvert(true);
    setAnalyse({ titre, chargement: true });

    const reduireAnimations = window.matchMedia(
      '(prefers-reduced-motion: reduce)'
    ).matches;

    const finAnimation = new Promise((resolve) => {
      window.setTimeout(resolve, reduireAnimations ? 0 : 1800);
    });

    try {
      const resultats = await comparerCampagne({
        campagne_id: campagneId,
        titre,
        description,
        categorie,
      });

      await finAnimation;
      setAnalyse({ titre, resultats });
    } catch (error) {
      await finAnimation;
      setAnalyse({
        titre,
        erreur: error.message || 'Impossible de comparer les campagnes.',
      });
    }
  };

  return (
    <>
      <Button
        size="sm"
        variant="navy"
        icon={Sparkles}
        disabled={!titre?.trim() || !description?.trim() || analyse.chargement}
        onClick={IS_DEMO ? () => setOuvert(true) : comparer}
      >
        Voir les similarités
      </Button>

      <Modal
        open={ouvert}
        onClose={() => setOuvert(false)}
        title="Campagnes similaires"
        width={740}
      >
        {IS_DEMO ? (
          <p>Activez le mode connecté pour utiliser le modèle de similarité.</p>
        ) : (
          <>
            <p className="muted" style={{ overflowWrap: 'anywhere' }}>
              Comparaison avec « <strong>{analyse.titre}</strong> »
            </p>

            {analyse.chargement && (
              <div className="campaign-similarity-loading" role="status">
                <span className="campaign-similarity-heart" aria-hidden="true">
                  ♡
                </span>
                <span>Calcul des scores de similarité…</span>
              </div>
            )}

            {analyse.erreur && <p role="alert">{analyse.erreur}</p>}

            {analyse.resultats?.length === 0 && (
              <p>Aucune autre campagne publique en cours à comparer.</p>
            )}

            {resultats.length > 0 && (
              <>
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    alignItems: 'flex-end',
                    gap: 12,
                    margin: '16px 0 12px',
                  }}
                >
                  <div style={{ flex: '1 1 220px', minWidth: 0 }}>
                    <Input
                      label="Rechercher dans les résultats"
                      type="search"
                      placeholder="Titre ou catégorie"
                      value={recherche}
                      onChange={(event) => setRecherche(event.target.value)}
                    />
                  </div>

                  <div>
                    <Select
                      label="Trier par score"
                      value={tri}
                      onChange={(event) => setTri(event.target.value)}
                      options={[
                        { value: 'decroissant', label: 'Du plus élevé au plus faible' },
                        { value: 'croissant', label: 'Du plus faible au plus élevé' },
                      ]}
                    />
                  </div>
                </div>

                <p className="muted" role="status">
                  {lignes.length} sur {resultats.length} campagnes affichées
                </p>

                {lignes.length > 0 ? (
                  <DataTable
                    caption="Scores de similarité"
                    columns={colonnes}
                    rows={lignes}
                  />
                ) : (
                  <p>Aucun résultat pour cette recherche.</p>
                )}
              </>
            )}
          </>
        )}
      </Modal>
    </>
  );
}