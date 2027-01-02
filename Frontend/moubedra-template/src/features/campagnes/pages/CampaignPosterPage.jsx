import { useParams } from 'react-router-dom';
import { ArrowUpRight, MapPin } from 'lucide-react';
import {
  Badge,
  Button,
  EmptyState,
  PageHeader,
  Panel,
  ProgressBar,
  SkeletonList,
} from '../../../design/components';
import { formatDate, tnd } from '../../../lib/format';
import { useApi } from '../../../lib/useApi';
import { getCampagne } from '../api';
import { pctCampagne } from '../components/CampaignCard';
import CampaignPosterDownload from '../components/CampaignPosterDownload';
import { VILLES } from '../tunisiaMap';

const carteTunisie = 'https://www.openstreetmap.org/#map=7/34.0/9.8';
const comparaisonVille = new Intl.Collator('fr', { sensitivity: 'base' });

export default function CampaignPosterPage() {
  const { id } = useParams();
  const { data, loading, error, reload } = useApi(() => getCampagne(id), [id]);

  if (loading) {
    return (
      <div className="pg">
        <SkeletonList />
      </div>
    );
  }

  if (error) {
    return (
      <div className="pg">
        <Panel title="Affiche de campagne indisponible">
          <p role="alert">{error.message || 'Impossible de charger la campagne.'}</p>
          <Button onClick={reload}>Réessayer</Button>
        </Panel>
      </div>
    );
  }

  if (!data || data.statut !== 'en_cours') {
    return (
      <div className="pg">
        <EmptyState
          image="campagnes"
          title="Affiche indisponible"
          text="Cette affiche est accessible pendant la campagne."
          actions={<Button to="/campagnes">Voir les campagnes</Button>}
        />
      </div>
    );
  }

  const c = data;
  const ville = c.ville?.trim() || '';
  const pointCollecte = c.point_collecte?.trim() || '';
  const progression = pctCampagne(c);
  const coordonneesVille = VILLES.find(
    ([nom]) => comparaisonVille.compare(nom, ville) === 0,
  );

  let rechercheLieu = carteTunisie;

  if (coordonneesVille) {
    const [, longitude, latitude] = coordonneesVille;
    rechercheLieu =
      `https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}` +
      `#map=13/${latitude}/${longitude}`;
  } else if (ville) {
    const recherche = encodeURIComponent(`${ville}, Tunisie`);
    rechercheLieu = `https://www.openstreetmap.org/search?query=${recherche}`;
  }

  return (
    <div className="pg" style={{ maxWidth: 720, marginInline: 'auto' }}>
      <PageHeader
        crumbs={['Campagnes']}
        title={c.titre}
        subtitle={c.organisation}
      />

      <Panel>
        {c.image && (
          <img
            src={c.image}
            alt=""
            style={{
              width: '100%',
              maxHeight: 320,
              objectFit: 'cover',
              borderRadius: 12,
            }}
          />
        )}

        <div className="row" style={{ gap: 8, flexWrap: 'wrap', margin: '12px 0' }}>
          <Badge tone="ok">En cours</Badge>
          {c.categorie && <Badge tone="grey">{c.categorie}</Badge>}
          {c.date_fin && (
            <span className="muted">Jusqu’au {formatDate(c.date_fin)}</span>
          )}
        </div>

        <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
          {c.description}
        </p>

        <div style={{ margin: '16px 0' }}>
          <strong>{tnd(c.montant_collecte)} collectés</strong>
          <span className="muted"> sur {tnd(c.objectif_montant)}</span>
          <ProgressBar
            value={Math.min(100, progression)}
            label={`${progression} % financé`}
          />
        </div>

        <div style={{ marginBlock: 16 }}>
          {pointCollecte && (
            <>
              <h2>Lieu de collecte</h2>
              <p>{pointCollecte}</p>
            </>
          )}

          <Button
            variant="ghost"
           icon={ArrowUpRight}
            href={rechercheLieu}
            target="_blank"
            rel="noopener noreferrer"
          >
            {ville ? `Voir ${ville} sur la carte` : 'Voir la carte de Tunisie'}
          </Button>
        </div>

        <Button to={`/campagnes/${id}`} icon={ArrowUpRight}>
          Voir le détail et participer
        </Button>
      </Panel>

      <CampaignPosterDownload key={c.id} campagne={c} imageSrc={c.image} />
    </div>
  );
}