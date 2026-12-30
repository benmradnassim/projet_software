import { useState } from 'react';
import { Eye, FileSpreadsheet, ImagePlus, Pencil, Plus, Printer } from 'lucide-react';
import {
  Badge,
  Button,
  Input,
  PageHeader,
  ProgressBar,
  Select,
  SkeletonList,
  Tabs,
  useToast,
} from '../../../design/components';
import CompareCampaignButton from '../components/CompareCampaignButton';
import { formatNumber } from '../../../lib/format';
import { useApi } from '../../../lib/useApi';
import BandeAnnonce from '../components/BandeAnnonce';
import {
  cloturerCampagne,
  deleteCampagne,
  getCategories,
  listMesCampagnes,
  publierCampagne,
} from '../api';
import { downloadCampaignWorkbook, printCampaignSheet } from '../campaignExports';
import { pctCampagne } from '../components/CampaignCard';
import CampaignPosterButton from '../components/CampaignPosterButton';
import '../campagnes.css';
import Pilotage from '../components/Pilotage';
import Jumeau from '../components/Jumeau';
const ETATS = {
  brouillon: ['wait', 'Brouillon'],
  en_cours: ['ok', 'En cours'],
  cloturee: ['grey', 'Clôturée'],
  annulee: ['grey', 'Annulée'],
};

const COLONNES_EXPORT = [
  'Campagne',
  'Catégorie',
  'Statut',
  'Collecté (TND)',
  'Objectif (TND)',
  'Progression (%)',
];

const CATEGORIES = getCategories().map(({ label }) => label);
const COLLATEUR = new Intl.Collator('fr', { sensitivity: 'base', numeric: true });

const libelleStatut = (campagne) =>
  ETATS[campagne.statut]?.[1] ?? 'Statut inconnu';

const rechercheNormalisee = (texte) =>
  (texte ?? '')
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLocaleLowerCase('fr');

function Row({ c, index, onDelete, onPublier, onCloturer,onExportPdf, actionEnCours }) {
  const p = pctCampagne(c);
  const [tone, label] = ETATS[c.statut] || ['grey', 'Statut inconnu'];
  const enCours = actionEnCours === c.id;

  return (
    <div className="mc" style={{ animationDelay: `${index * 0.05}s` }}>
      {c.image ? (
        <img
          src={c.image}
          alt=""
          style={{ objectPosition: c.image_position || 'center' }}
        />
      ) : (
        <div className="noimg">
          <ImagePlus size={26} aria-label="Pas de photo" />
        </div>
      )}

      <div>
        <h3>{c.titre}</h3>
        <div className="meta2">{c.categorie}</div>
        <Badge tone={tone} style={{ marginTop: 6 }}>
          {label}
        </Badge>
      </div>

      <div>
        <b style={{ font: '800 17px var(--display)', color: 'var(--navy)' }}>
          {formatNumber(c.montant_collecte)}
          {' / '}
          {formatNumber(c.objectif_montant)} TND
        </b>
        <ProgressBar value={Math.min(100, p)} label={`${p} % financé`} />
      </div>

      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        {c.statut === 'en_cours' && (
  <Pilotage c={c} />
)}
{c.statut === 'en_cours' && <BandeAnnonce c={c} />}
{c.statut === 'brouillon' && (
  <Jumeau c={c} />
)}
        {c.statut === 'brouillon' && (
          <>
            <Button
              size="sm"
              variant="ghost"
              icon={Pencil}
              to={`/organisateur/campagnes/${c.id}/modifier`}
            >
              Modifier
            </Button>
            <Button size="sm" disabled={enCours} onClick={() => onPublier(c)}>
              Publier
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={enCours}
              onClick={() => onDelete(c)}
            >
              Supprimer
            </Button>
          </>
        )}

        {c.statut === 'en_cours' && (
          <>
            <Button size="sm" variant="soft" icon={Eye} to={`/campagnes/${c.id}`}>
              Voir
            </Button>
            <Button
              size="sm"
              variant="ghost"
              icon={Pencil}
              to={`/organisateur/campagnes/${c.id}/modifier`}
            >
              Modifier
            </Button>
            <Button size="sm" disabled={enCours} onClick={() => onCloturer(c)}>
              Clôturer
            </Button>
          </>
        )}

        {['cloturee', 'annulee'].includes(c.statut) && (
          <Button
            size="sm"
            variant="ghost"
            icon={Pencil}
            to={`/organisateur/campagnes/${c.id}/modifier`}
          >
            Modifier
          </Button>
        )}
        <Button
  size="sm"
  variant="ghost"
  icon={Printer}
  onClick={() => onExportPdf(c)}
>
  Exporter PDF

        </Button> {/* Fin du bouton Exporter PDF */}

        <CompareCampaignButton
          campagneId={c.id}
          titre={c.titre}
          description={c.description}
          categorie={c.categorie}
        />
        {c.statut === 'en_cours' && <CampaignPosterButton campagne={c} />}
      </div> {/* Fin du groupe des boutons */}
    </div>
  );
}

export default function MyCampaignsPage() {
  const { data, loading, error, reload } = useApi(listMesCampagnes, [], []);
  const toast = useToast();
  const [actionEnCours, setActionEnCours] = useState(null);
  const [tab, setTab] = useState('all');
  const [recherche, setRecherche] = useState('');
  const [choix, setChoix] = useState('');

  const handleDelete = async (campagne) => {
    const confirmation = window.confirm(
      `Voulez-vous vraiment supprimer la campagne "${campagne.titre}" ?`
    );

    if (!confirmation) return;

    setActionEnCours(campagne.id);

    try {
      await deleteCampagne(campagne.id);
      toast('Campagne supprimée avec succès !');
      reload();
    } catch (err) {
      toast(err.message || 'Erreur lors de la suppression.');
    } finally {
      setActionEnCours(null);
    }
  };

  const handlePublier = async (campagne) => {
    setActionEnCours(campagne.id);

    try {
      await publierCampagne(campagne.id);
      toast('Campagne publiée avec succès !');
      reload();
    } catch (err) {
      toast(err.message || 'Erreur lors de la publication.');
    } finally {
      setActionEnCours(null);
    }
  };

  const handleCloturer = async (campagne) => {
    setActionEnCours(campagne.id);

    try {
      await cloturerCampagne(campagne.id);
      toast('Campagne clôturée avec succès !');
      reload();
    } catch (err) {
      toast(err.message || 'Erreur lors de la clôture.');
    } finally {
      setActionEnCours(null);
    }
  };

  const count = (statut) => data.filter((c) => c.statut === statut).length;
  const tabs = [
    { key: 'all', label: 'Toutes', count: data.length },
    { key: 'en_cours', label: 'En cours', count: count('en_cours') },
    { key: 'brouillon', label: 'Brouillons', count: count('brouillon') },
    { key: 'cloturee', label: 'Clôturées', count: count('cloturee') },
    { key: 'annulee', label: 'Annulées', count: count('annulee') },
  ];

  const categories = [
    ...new Set([...CATEGORIES, ...data.map((c) => c.categorie).filter(Boolean)]),
  ];

  const options = [
    { value: 'categorie-az', label: 'Catégorie de A à Z' },
    { value: 'categorie-za', label: 'Catégorie de Z à A' },
    { value: 'statut-az', label: 'Statut de A à Z' },
    { value: 'statut-za', label: 'Statut de Z à A' },
    ...categories.map((label) => ({
      value: `filtre:${label}`,
      label: `Catégorie : ${label}`,
    })),
  ];

  const categorie = choix.startsWith('filtre:') ? choix.slice('filtre:'.length) : '';
  const terme = rechercheNormalisee(recherche.trim());

  const list = data.filter((c) =>
    (tab === 'all' || c.statut === tab)
    && (!categorie || c.categorie === categorie)
    && rechercheNormalisee(c.titre).includes(terme)
  );

  if (choix.startsWith('categorie-') || choix.startsWith('statut-')) {
    const valeur = choix.startsWith('categorie-')
      ? (c) => c.categorie ?? ''
      : libelleStatut;
    const direction = choix.endsWith('-za') ? -1 : 1;

    list.sort((a, b) => direction * COLLATEUR.compare(valeur(a), valeur(b)));
  }

const exporterExcel = () => {
  const lignes = list.map((c) => [
    c.titre ?? '',
    c.categorie ?? '',
    libelleStatut(c),
    Number(c.montant_collecte ?? 0),
    Number(c.objectif_montant ?? 0),
    pctCampagne(c),
  ]);

  downloadCampaignWorkbook(COLONNES_EXPORT, lignes);
};

const exporterPdf = async (campagne) => {
  const ouvert = await printCampaignSheet(
    campagne,
    libelleStatut(campagne),
    pctCampagne(campagne)
  );

  if (!ouvert) {
    toast('Autorisez la fenêtre d’impression pour enregistrer le PDF.');
  }
};

  return (
    <div className="pg">
      <PageHeader
        crumbs={['Mes actions', 'Mes campagnes']}
        title="Mes campagnes"
        subtitle="Suivez, modifiez et publiez vos campagnes."
        actions={
          <Button to="/organisateur/campagnes/nouvelle" icon={Plus}>
            Nouvelle campagne
          </Button>
        }
      />

      <div className="mes-campagnes-outils">
        <div className="mes-campagnes-recherche">
          <Input
            label="Rechercher une campagne"
            placeholder="Titre de la campagne"
            type="search"
            value={recherche}
            onChange={(event) => setRecherche(event.target.value)}
          />
        </div>

        <div className="mes-campagnes-choix">
          <Select
            label="Filtrer ou trier"
            placeholder="Ordre initial"
            options={options}
            value={choix}
            onChange={(event) => setChoix(event.target.value)}
          />
        </div>

        <div className="row mes-campagnes-exports">
          <Button
 
      variant="ghost"
    icon={FileSpreadsheet}
    disabled={loading || Boolean(error) || list.length === 0}
    onClick={exporterExcel}
  >
    Exporter Excel
          </Button>
        </div>
      </div>

      <Tabs tabs={tabs} value={tab} onChange={setTab} label="Filtrer mes campagnes">
        {loading ? (
          <div className="panel">
            <SkeletonList />
          </div>
        ) : error ? (
          <div className="panel" role="alert">
            <p>{error.message || 'Impossible de charger les campagnes.'}</p>
            <Button onClick={reload}>Réessayer</Button>
          </div>
        ) : list.length ? (
          list.map((c, index) => (
            <Row
              key={c.id}
              c={c}
              index={index}
              onDelete={handleDelete}
              onPublier={handlePublier}
              onCloturer={handleCloturer}
              onExportPdf={exporterPdf}
              actionEnCours={actionEnCours}
            />
          ))
        ) : (
          <p className="panel muted">
            {terme || categorie
              ? 'Aucune campagne ne correspond aux critères.'
              : 'Aucune campagne dans cet onglet.'}
          </p>
        )}
      </Tabs>
    </div>
  );
}