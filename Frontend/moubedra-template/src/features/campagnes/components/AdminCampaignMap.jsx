
import { Link } from 'react-router-dom';
import { MapPin, X } from 'lucide-react';
import { Badge, Button, Input, Panel, Select } from '../../../design/components';
import { tnd } from '../../../lib/format';
import { CONTOUR_TUNISIE, VILLES } from '../tunisiaMap';
import { useEffect, useId, useRef, useState } from 'react';
const SANS_POSITION = 'sans-position';

const STATUTS = {
  en_cours: ['En cours', 'ok'],
  brouillon: ['Brouillon', 'wait'],
  cloturee: ['Clôturée', 'grey'],
  annulee: ['Annulée', 'grey'],
};

const normaliser = (texte) => (texte ?? '')
  .normalize('NFD')
  .replace(/\p{M}/gu, '')
  .replace(/[\s-]+/g, ' ')
  .trim()
  .toLocaleLowerCase('fr');

const position = ([longitude, latitude]) => [
  25 + (longitude - 7.1) * 59,
  (37.6 - latitude) * 73,
];

const contour = CONTOUR_TUNISIE.flatMap((polygone) =>
  polygone.map((anneau) =>
    `M${anneau.map((point) => position(point).join(',')).join('L')}Z`
  )
).join(' ');

const centres = new Map(VILLES.map(([label, longitude, latitude]) => [
  normaliser(label),
  { label, coordonnees: position([longitude, latitude]) },
]));
const formatMois = new Intl.DateTimeFormat('fr-FR', {
  month: 'long',
  year: 'numeric',
  timeZone: 'UTC',
});

function numeroMois(date) {
  const correspondance = /^(\d{4})-(0[1-9]|1[0-2])-\d{2}$/.exec(date ?? '');
  if (!correspondance) return null;

  const [, annee, mois] = correspondance;
  return Number(annee) * 12 + Number(mois) - 1;
}

function periodeCampagne(campagne) {
  const debut = numeroMois(campagne.date_debut);
  const fin = numeroMois(campagne.date_fin);

  if (debut === null || fin === null || fin < debut) return null;

  return { debut, fin };
}

function libelleMois(numero) {
  const annee = Math.floor(numero / 12);
  const mois = numero % 12;

  return formatMois.format(new Date(Date.UTC(annee, mois, 1)));
}
















export default function AdminCampaignMap({ campagnes }) {
  const [recherche, setRecherche] = useState('');
  const [statut, setStatut] = useState('');
  const [ville, setVille] = useState('');
  const [mois, setMois] = useState(null);
  const [lecture, setLecture] = useState(false);
  const idInfobulle = useId();
  const repereActif = useRef(null);

const periodes = new Map();

for (const campagne of campagnes) {
  if (['en_cours', 'cloturee'].includes(campagne.statut)) {
    const periode = periodeCampagne(campagne);
    if (periode) periodes.set(campagne.id, periode);
  }
}

const dates = [...periodes.values()];
const premierMois = dates.length
  ? Math.min(...dates.map(({ debut }) => debut))
  : null;
const dernierMois = dates.length
  ? Math.max(...dates.map(({ fin }) => fin))
  : null;

const moisActif = mois !== null
  && premierMois !== null
  && mois >= premierMois
  && mois <= dernierMois
  ? mois
  : null;

useEffect(() => {
  if (!lecture || moisActif === null || moisActif >= dernierMois) return;

  const timer = window.setTimeout(() => {
    const suivant = moisActif + 1;
    setMois(suivant);

    if (suivant === dernierMois) {
      setLecture(false);
    }
  },1500);

  return () => window.clearTimeout(timer);
}, [lecture, moisActif, dernierMois]);

const terme = normaliser(recherche);

const filtrees = campagnes.filter((campagne) => {
  const periode = periodes.get(campagne.id);
  const correspondAuMois = moisActif === null
    || (periode && periode.debut <= moisActif && moisActif <= periode.fin);

  return correspondAuMois
    && (!statut || campagne.statut === statut)
    && [campagne.titre, campagne.categorie, campagne.ville]
      .some((champ) => normaliser(champ).includes(terme));
});
  const groupes = new Map();

  for (const campagne of filtrees) {
    const cle = normaliser(campagne.ville);
    const groupe = centres.has(cle) ? cle : SANS_POSITION;
    if (!groupes.has(groupe)) groupes.set(groupe, []);
    groupes.get(groupe).push(campagne);
  }

  const localises = [...groupes.keys()]
    .filter((cle) => cle !== SANS_POSITION)
    .sort((a, b) => centres.get(a).label.localeCompare(centres.get(b).label, 'fr'));

  const selection = groupes.has(ville) ? ville : '';
  const resultats = selection ? groupes.get(selection) : filtrees;
  const villeSelectionnee = centres.get(selection);
  const sansRepere = groupes.get(SANS_POSITION)?.length ?? 0;

  const options = localises.map((cle) => ({
    value: cle,
    label: `${centres.get(cle).label} (${groupes.get(cle).length})`,
  }));

  if (sansRepere) {
    options.push({ value: SANS_POSITION, label: `Sans repère (${sansRepere})` });
  }

  const collecte = resultats.reduce(
    (total, campagne) => total + Number(campagne.montant_collecte ?? 0), 0
  );
  const enCours = resultats.filter((campagne) => campagne.statut === 'en_cours').length;
  const titreZone = selection === SANS_POSITION
    ? 'Campagnes sans repère'
    : villeSelectionnee?.label ?? 'Toutes les campagnes';

  const fermerInfobulle = () => {
    repereActif.current?.focus();
    setVille('');
  };

  return (
    <Panel className="campaign-map-panel">
      <h2>Carte des campagnes</h2>
      <p className="muted">Positions approximatives par ville.</p>

      <div className="campaign-dashboard-filters">
        <div>
          <Input
            label="Rechercher"
            type="search"
            placeholder="Titre, catégorie, ville…"
            value={recherche}
            onChange={(event) => {
              setRecherche(event.target.value);
              setVille('');
            }}
          />
        </div>

        <div>
          <Select
            label="Statut"
            placeholder="Tous les statuts"
            value={statut}
            options={Object.entries(STATUTS).map(([value, [label]]) => ({
              value,
              label,
            }))}
            onChange={(event) => {
              setStatut(event.target.value);
              setVille('');
            }}
          />
        </div>

        <div>
          <Select
            label="Ville"
            placeholder="Toutes les villes"
            options={options}
            value={selection}
            onChange={(event) => setVille(event.target.value)}
          />
        </div>

        {(recherche || statut || ville) && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setRecherche('');
              setStatut('');
              setVille('');
            }}
          >
            Réinitialiser
          </Button>
        )}
      </div>

{premierMois !== null && (
  <div
    style={{
      padding: 12,
      marginBottom: 16,
      border: '1px solid var(--line)',
      borderRadius: 12,
      background: 'var(--soft)',
    }}
  >
    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
      <strong aria-live="polite">
        {moisActif === null ? 'Toutes les périodes' : libelleMois(moisActif)}
      </strong>

      <Button
        size="sm"
        variant="navy"
        disabled={premierMois === dernierMois}
        onClick={() => {
          if (lecture) {
            setLecture(false);
            return;
          }

          if (moisActif === null || moisActif === dernierMois) {
            setMois(premierMois);
          }

          setLecture(true);
        }}
      >
        {lecture ? 'Pause' : '▶ Lecture'}
      </Button>

      <Button
        size="sm"
        variant="ghost"
        onClick={() => {
          setLecture(false);
          setMois(null);
          setVille('');
        }}
      >
        Tous les mois
      </Button>
    </div>

    <label style={{ display: 'block', marginTop: 8 }}>
      Mois affiché
      <input
        type="range"
        min={premierMois}
        max={dernierMois}
        value={moisActif ?? premierMois}
        aria-valuetext={libelleMois(moisActif ?? premierMois)}
        style={{ display: 'block', width: '100%', accentColor: 'var(--navy)' }}
        onChange={(event) => {
          setLecture(false);
          setMois(Number(event.target.value));
        }}
      />
    </label>
  </div>
)}




















      <div className="campaign-map-layout">
        <div className="campaign-dashboard-map">
          <div className="campaign-dashboard-map-caption">
            <span>
              {localises.length} {localises.length === 1 ? 'ville' : 'villes'}
            </span>

            {sansRepere > 0 && (
              <button
                type="button"
                className="campaign-dashboard-unmapped"
                aria-pressed={selection === SANS_POSITION}
                onClick={() => setVille(selection === SANS_POSITION ? '' : SANS_POSITION)}
              >
                {sansRepere} sans repère
              </button>
            )}
          </div>

          <div
            className="campaign-map-canvas"
            role="group"
            aria-label="Carte de la Tunisie"
            onKeyDown={(event) => {
              if (event.key === 'Escape' && villeSelectionnee) {
                event.stopPropagation();
                fermerInfobulle();
              }
            }}
          >
            <svg viewBox="0 0 320 560" aria-hidden="true">
              <path d={contour} fill="var(--bg)" stroke="var(--muted)" />
            </svg>

            {localises.map((cle) => {
              const { label, coordonnees: [x, y] } = centres.get(cle);
              const nombre = groupes.get(cle).length;
              const actif = selection === cle;

              return (
                <button
                  key={cle}
                  type="button"
                  className="campaign-map-marker"
                  style={{ left: `${x / 3.2}%`, top: `${y / 5.6}%` }}
                  ref={actif ? repereActif : null}
                  aria-controls={actif ? idInfobulle : undefined}
                  aria-expanded={actif}
                  aria-pressed={actif}
                  aria-label={`${label}, ${nombre} ${nombre === 1 ? 'campagne' : 'campagnes'}`}
                  onClick={() => setVille(actif ? '' : cle)}
                >
                  {nombre}
                  <span className="campaign-map-tooltip" aria-hidden="true">
                    {label}
                  </span>
                </button>
              );
            })}

            {villeSelectionnee && (
              <div
                id={idInfobulle}
                role="region"
                aria-label={`Campagnes à ${villeSelectionnee.label}`}
                className="campaign-map-popup"
                data-position={villeSelectionnee.coordonnees[1] < 280 ? 'below' : 'above'}
                style={{
                  '--marker-x': `${villeSelectionnee.coordonnees[0] / 3.2}%`,
                  '--marker-y': `${villeSelectionnee.coordonnees[1] / 5.6}%`,
                }}
              >
                <div className="campaign-map-popup-header">
                  <div>
                    <strong>
                      <MapPin size={15} aria-hidden="true" />
                      {villeSelectionnee.label}
                    </strong>
                    <small>
                      {resultats.length} {resultats.length === 1 ? 'campagne' : 'campagnes'}
                    </small>
                  </div>

                  <button
                    type="button"
                    aria-label="Fermer l’infobulle"
                    onClick={fermerInfobulle}
                  >
                    <X size={16} aria-hidden="true" />
                  </button>
                </div>

                <ul>
                  {resultats.map((campagne) => (
                    <li key={campagne.id}>
                      <Link to={`/campagnes/${campagne.id}`}>{campagne.titre}</Link>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
<div className="campaign-map-index">
  <h3 aria-live="polite">{titreZone}</h3>

  <dl className="campaign-dashboard-metrics">
    <div>
      <dt>Campagnes</dt>
      <dd>{resultats.length}</dd>
    </div>
    <div>
      <dt>En cours</dt>
      <dd>{enCours}</dd>
    </div>
    <div>
      <dt>Total collecté</dt>
      <dd>{tnd(collecte)}</dd>
    </div>
  </dl>

  <p className="campaign-map-help">
    {resultats.length === 0
      ? 'Aucune campagne ne correspond aux filtres.'
      : selection === SANS_POSITION
        ? 'Retrouvez ces campagnes dans le tableau de gestion sous la carte.'
        : 'Cliquez sur un repère pour voir les titres des campagnes de cette ville.'}
  </p>
</div>

      </div>
    </Panel>
  );
}