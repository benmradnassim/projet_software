import {
  useEffect,
  useId,
  useState,
} from 'react';

import {
  MapPin,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Wallet,
  Target,
  Layers,
} from 'lucide-react';

import {
  Button,
  Input,
  Panel,
  Select,
} from '../../../design/components';

import {
  CONTOUR_TUNISIE,
  VILLES,
} from '../tunisiaMap';

import './AdminCampaignMap.css';


// ========================================
// CONFIGURATION
// ========================================

const SANS_POSITION = 'sans-position';

const STATUTS = {
  en_cours: 'En cours',
  brouillon: 'Brouillon',
  cloturee: 'Clôturée',
  annulee: 'Annulée',
};


// ========================================
// FORMATAGE DES MONTANTS
// ========================================

function tnd(nombre) {

  return Number(nombre).toLocaleString(
    'fr-FR',
    {
      maximumFractionDigits: 3,
    }
  ) + ' TND';

}


// ========================================
// NORMALISATION DES TEXTES
// ========================================

function normaliser(texte) {

  return (texte ?? '')
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/[\s-]+/g, ' ')
    .trim()
    .toLocaleLowerCase('fr');

}


// ========================================
// POSITION GÉOGRAPHIQUE
// ========================================

function position([longitude, latitude]) {

  return [

    25 + (longitude - 7.1) * 59,

    (37.6 - latitude) * 73,

  ];

}


// ========================================
// CONTOUR DE LA TUNISIE
// ========================================

const contour = CONTOUR_TUNISIE
  .flatMap((polygone) =>

    polygone.map((anneau) =>

      `M${anneau
        .map((point) =>
          position(point).join(',')
        )
        .join('L')}Z`

    )

  )
  .join(' ');


// ========================================
// COORDONNÉES DES VILLES
// ========================================

const centres = new Map(

  VILLES.map(
    ([label, longitude, latitude]) => [

      normaliser(label),

      {

        label,

        coordonnees: position([
          longitude,
          latitude,
        ]),

      },

    ]
  )

);


// ========================================
// GESTION DES MOIS
// ========================================

const formatMois = new Intl.DateTimeFormat(
  'fr-FR',
  {
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  }
);


function numeroMois(date) {

  const resultat =
    /^(\d{4})-(0[1-9]|1[0-2])-\d{2}$/
      .exec(date ?? '');

  if (!resultat) return null;

  const [, annee, mois] = resultat;

  return Number(annee) * 12
    + Number(mois)
    - 1;

}


function periodeCampagne(campagne) {

  const debut = numeroMois(
    campagne.date_debut
  );

  const fin = numeroMois(
    campagne.date_fin
  );

  if (
    debut === null ||
    fin === null ||
    fin < debut
  ) {

    return null;

  }

  return {
    debut,
    fin,
  };

}


function libelleMois(numero) {

  const annee = Math.floor(numero / 12);

  const mois = numero % 12;

  return formatMois.format(

    new Date(
      Date.UTC(annee, mois, 1)
    )

  );

}


// ========================================
// COMPOSANT DE PAGINATION
// ========================================

function Pages({

  liste,

  nom,

  children,

  taille = 5,

  filtre = '',

}) {

  const [limite, changerLimite] =
    useState(taille);

  const [positionPage, aller] =
    useState({

      filtre,

      page: 1,

    });


  const total = Math.ceil(
    liste.length / limite
  );

  const page = Math.min(

    total || 1,

    positionPage.filtre === filtre
      ? positionPage.page
      : 1

  );

  const debut = (page - 1) * limite;


  // Numéros de pages visibles

  const numeros = Array.from(

    {
      length: total,
    },

    (_, i) => i + 1

  ).filter(

    (n) =>
      n === 1 ||
      n === total ||
      Math.abs(n - page) <= 1

  );


  function bouton(
    numero,
    label,
    contenu,
    disabled = false
  ) {

    return (

      <button

        type="button"

        key={label}

        aria-label={label}

        disabled={disabled}

        aria-current={
          typeof contenu === 'number'
          && numero === page
            ? 'page'
            : undefined
        }

        onClick={() =>
          aller({
            filtre,
            page: numero,
          })
        }

      >

        {contenu}

      </button>

    );

  }


  return (

    <>

      {/* Données de la page actuelle */}

      <div
        className="azSlide"
        key={`${page}-${limite}`}
      >

        {children(

          liste.slice(
            debut,
            debut + limite
          ),

          debut

        )}

      </div>


      {/* Navigation */}

      {liste.length > 0 && (

        <nav
          className="azPages"
          aria-label={`Pagination des ${nom}`}
        >

          <span aria-live="polite">

            {debut + 1}

            {' – '}

            {Math.min(
              debut + limite,
              liste.length
            )}

            {' sur '}

            {liste.length}

            {' '}

            {nom}

          </span>


          {/* Nombre de campagnes par page */}

          {nom === 'campagnes' && (

            <select

              aria-label="Campagnes par page"

              value={limite}

              onChange={(event) => {

                changerLimite(
                  Number(event.target.value)
                );

                aller({
                  filtre,
                  page: 1,
                });

              }}

            >

              {[5, 10, 20].map((n) => (

                <option
                  key={n}
                  value={n}
                >

                  {n} par page

                </option>

              ))}

            </select>

          )}


          {total > 1 && (

            <div>

              {bouton(

                page - 1,

                'Page précédente',

                <ChevronLeft size={16} />,

                page === 1

              )}


              {numeros.map((n, index) => (

                <span key={n}>

                  {n - numeros[index - 1] > 1
                    ? '… '
                    : null}

                  {bouton(
                    n,
                    `Page ${n}`,
                    n
                  )}

                </span>

              ))}


              {bouton(

                page + 1,

                'Page suivante',

                <ChevronRight size={16} />,

                page === total

              )}

            </div>

          )}

        </nav>

      )}

    </>

  );

}


// ========================================
// CALCUL DES STATISTIQUES
// ========================================

function resume(liste) {

  const actifs = liste.filter(
    (c) => c.statut === 'en_cours'
  );


  const somme = (fonction) =>

    actifs.reduce(

      (total, campagne) =>
        total + fonction(campagne),

      0

    );


  const objectif = somme(

    (c) => Number(
      c.objectif_montant ?? 0
    )

  );


  const collecte = somme(

    (c) => Number(
      c.montant_collecte ?? 0
    )

  );


  const reste = somme(

    (c) => Math.max(

      0,

      Number(c.objectif_montant ?? 0)
      - Number(c.montant_collecte ?? 0)

    )

  );


  return {

    nb: liste.length,

    actifs: actifs.length,

    collecte,

    reste,

    objectif,

    taux: objectif > 0

      ? (100 * collecte) / objectif

      : null,

  };

}


// ========================================
// COMPOSANT PRINCIPAL
// ========================================

export default function AdminCampaignMap({

  campagnes = [],

  children,

}) {

  const [recherche, setRecherche] =
    useState('');

  const [statut, setStatut] =
    useState('');

  const [ville, setVille] =
    useState('');

  const [mois, setMois] =
    useState(null);

  const [lecture, setLecture] =
    useState(false);

  const [ouvert, afficher] =
    useState(true);

  const [autre, comparer] =
    useState('');

  const [tri, trier] =
    useState('reste');

  const idInfobulle = useId();


  // ========================================
  // PÉRIODES DES CAMPAGNES
  // ========================================

  const periodes = new Map();

  for (const campagne of campagnes) {

    if (
      ['en_cours', 'cloturee']
        .includes(campagne.statut)
    ) {

      const periode =
        periodeCampagne(campagne);

      if (periode) {

        periodes.set(
          campagne.id,
          periode
        );

      }

    }

  }


  const dates = [...periodes.values()];


  const premierMois = dates.length

    ? Math.min(
        ...dates.map((d) => d.debut)
      )

    : null;


  const dernierMois = dates.length

    ? Math.max(
        ...dates.map((d) => d.fin)
      )

    : null;


  const moisActif =

    mois !== null &&
    premierMois !== null &&
    mois >= premierMois &&
    mois <= dernierMois

      ? mois

      : null;


  // ========================================
  // LECTURE CHRONOLOGIQUE AUTOMATIQUE
  // ========================================

  useEffect(() => {

    if (
      !lecture ||
      moisActif === null ||
      moisActif >= dernierMois
    ) {

      return;

    }

    const timer = window.setTimeout(() => {

      const suivant = moisActif + 1;

      setMois(suivant);

      if (suivant === dernierMois) {

        setLecture(false);

      }

    }, 1500);

    return () => window.clearTimeout(timer);

  }, [
    lecture,
    moisActif,
    dernierMois,
  ]);


  // ========================================
  // FILTRAGE DES CAMPAGNES
  // ========================================

  const terme = normaliser(recherche);


  const filtrees = campagnes.filter(

    (campagne) => {

      const periode = periodes.get(
        campagne.id
      );

      const correspondAuMois =

        moisActif === null ||

        (
          periode &&
          periode.debut <= moisActif &&
          moisActif <= periode.fin
        );


      return (

        correspondAuMois &&

        (
          !statut ||
          campagne.statut === statut
        ) &&

        [

          campagne.titre,

          campagne.categorie,

          campagne.ville,

        ].some(

          (champ) =>
            normaliser(champ)
              .includes(terme)

        )

      );

    }

  );


  // ========================================
  // REGROUPEMENT PAR VILLE
  // ========================================

  const groupes = new Map();


  for (const campagne of filtrees) {

    const cle = normaliser(
      campagne.ville
    );

    const groupe = centres.has(cle)

      ? cle

      : SANS_POSITION;


    if (!groupes.has(groupe)) {

      groupes.set(groupe, []);

    }

    groupes.get(groupe).push(campagne);

  }


  const localises = [...groupes.keys()]

    .filter(
      (cle) => cle !== SANS_POSITION
    )

    .sort((a, b) =>

      centres.get(a).label.localeCompare(

        centres.get(b).label,

        'fr'

      )

    );


  const selection = groupes.has(ville)

    ? ville

    : '';


  const resultats = selection

    ? groupes.get(selection)

    : filtrees;


  const villeSelectionnee =
    centres.get(selection);


  const sansRepere =
    groupes.get(SANS_POSITION)?.length ?? 0;


  const options = localises.map(

    (cle) => ({

      value: cle,

      label:
        `${centres.get(cle).label} ` +
        `(${groupes.get(cle).length})`,

    })

  );


  if (sansRepere) {

    options.push({

      value: SANS_POSITION,

      label: `Sans repère (${sansRepere})`,

    });

  }


  // ========================================
  // STATISTIQUES ET CLASSEMENT
  // ========================================

  const zone =

    centres.get(selection)?.label ||

    (
      selection
        ? 'Sans repère'
        : 'Toutes les villes'
    );


  const stats = resume(resultats);


  const classement = localises

    .map((id) => ({

      id,

      nom: centres.get(id).label,

      ...resume(groupes.get(id)),

    }))

    .sort(

      (a, b) =>

        (b[tri] ?? -1)
        - (a[tri] ?? -1)

    );


  const seconde = villeSelectionnee &&

    classement.find(

      (c) =>

        c.id === autre &&
        c.id !== selection

    );


  const fmt = (valeur) =>

    valeur === null

      ? '—'

      : valeur
          .toFixed(1)
          .replace('.', ',') + ' %';


  const max = classement[0]?.[tri] || 1;


  const filtre = JSON.stringify([

    recherche,

    statut,

    moisActif,

  ]);


  function choisir(v) {

    setVille(v);

    comparer('');

  }


  function reinitialiser() {

    setRecherche('');

    setStatut('');

    choisir('');

    setMois(null);

    setLecture(false);

    trier('reste');

  }


  // ========================================
  // AFFICHAGE
  // ========================================

  return (

    <>

      <Panel
        className="campaign-map-panel mvAtlas azPanel"
      >

        {/* En-tête interactif */}

        <button

          type="button"

          className="mvEntree"

          aria-expanded={ouvert}

          aria-controls={idInfobulle}

          onClick={() => {

            afficher(!ouvert);

            setLecture(false);

          }}

        >

          <MapPin />

          <span>

            Atlas des campagnes

            <small>

              Tunisie · {campagnes.length}
              {' '}campagnes · positions approximatives

            </small>

          </span>

          <ChevronDown />

        </button>


        {/* ==================================
            RECHERCHE ET FILTRES
        ================================== */}

        <div className="campaign-dashboard-filters">

          <div>

            <Input

              label="Rechercher"

              type="search"

              placeholder="Titre, catégorie, ville…"

              value={recherche}

              onChange={(event) => {

                setRecherche(
                  event.target.value
                );

                choisir('');

              }}

            />

          </div>


          <div>

            <Select

              label="Statut"

              placeholder="Tous les statuts"

              value={statut}

              options={

                Object.entries(STATUTS)
                  .map(([value, label]) => ({

                    value,

                    label,

                  }))

              }

              onChange={(event) => {

                setStatut(
                  event.target.value
                );

                choisir('');

              }}

            />

          </div>


          <div>

            <Select

              label="Ville"

              placeholder="Toutes les villes"

              options={options}

              value={selection}

              onChange={(event) =>
                choisir(event.target.value)
              }

            />

          </div>


          {(
            recherche ||
            statut ||
            ville ||
            moisActif !== null
          ) && (

            <Button

              size="sm"

              variant="ghost"

              onClick={reinitialiser}

            >

              Réinitialiser

            </Button>

          )}

        </div>


        {/* ==================================
            LECTURE DES PÉRIODES
        ================================== */}

        {premierMois !== null && (

          <div className="mvTemps">

            <div
              className="row"
              style={{
                gap: 8,
                flexWrap: 'wrap',
              }}
            >

              <strong aria-live="polite">

                {moisActif === null

                  ? 'Toutes les périodes'

                  : libelleMois(moisActif)}

              </strong>


              <Button

                size="sm"

                variant="navy"

                disabled={
                  premierMois === dernierMois
                }

                onClick={() => {

                  if (lecture) {

                    setLecture(false);

                    return;

                  }

                  if (
                    moisActif === null ||
                    moisActif === dernierMois
                  ) {

                    setMois(premierMois);

                  }

                  setLecture(true);

                }}

              >

                {lecture ? 'Pause' : 'Lecture'}

              </Button>


              <Button

                size="sm"

                variant="ghost"

                onClick={() => {

                  setLecture(false);

                  setMois(null);

                  choisir('');

                }}

              >

                Tous les mois

              </Button>

            </div>


            <label>

              Période de campagne

              <input

                type="range"

                min={premierMois - 1}

                max={dernierMois}

                value={
                  moisActif ?? premierMois - 1
                }

                aria-valuetext={

                  moisActif === null

                    ? 'Tous les mois'

                    : libelleMois(moisActif)

                }

                style={{

                  display: 'block',

                  width: '100%',

                  accentColor: 'var(--navy)',

                }}

                onChange={(event) => {

                  setLecture(false);

                  const valeur = Number(
                    event.target.value
                  );

                  setMois(

                    valeur < premierMois

                      ? null

                      : valeur

                  );

                }}

              />

            </label>

          </div>

        )}


        {/* ==================================
            CARTE INTERACTIVE
        ================================== */}

        <div
          id={idInfobulle}
          hidden={!ouvert}
        >

          <div className="campaign-map-layout">

            <div className="campaign-dashboard-map">

              {/* Cercles animés */}

              <div
                className="azRings"
                aria-hidden="true"
              >

                <i />

                <i />

                <i />

              </div>


              <div
                className="campaign-dashboard-map-caption"
              >

                <span>

                  {localises.length}

                  {' '}

                  {localises.length === 1
                    ? 'ville'
                    : 'villes'}

                </span>


                {sansRepere > 0 && (

                  <button

                    type="button"

                    className="campaign-dashboard-unmapped"

                    aria-pressed={
                      selection === SANS_POSITION
                    }

                    onClick={() =>

                      choisir(

                        selection === SANS_POSITION

                          ? ''

                          : SANS_POSITION

                      )

                    }

                  >

                    {sansRepere} sans repère

                  </button>

                )}

              </div>


              {/* Contour géographique */}

              <div

                className="campaign-map-canvas"

                role="group"

                aria-label="Carte de la Tunisie"

                onKeyDown={(event) => {

                  if (
                    event.key === 'Escape'
                    && villeSelectionnee
                  ) {

                    event.stopPropagation();

                    choisir('');

                  }

                }}

              >

                <svg
                  viewBox="0 0 320 560"
                  aria-hidden="true"
                >

                  <path d={contour} />

                </svg>


                {/* Marqueurs des villes */}

                {localises.map((cle) => {

                  const {

                    label,

                    coordonnees: [x, y],

                  } = centres.get(cle);


                  const nombre =
                    groupes.get(cle).length;


                  const actif =
                    selection === cle;


                  return (

                    <button

                      key={cle}

                      type="button"

                      className="campaign-map-marker"

                      style={{

                        left: `${x / 3.2}%`,

                        top: `${y / 5.6}%`,

                      }}

                      aria-pressed={actif}

                      aria-label={
                        `${label}, ${nombre} campagnes`
                      }

                      onClick={() =>
                        choisir(actif ? '' : cle)
                      }

                    >

                      {nombre}

                      <span

                        className="campaign-map-tooltip"

                        aria-hidden="true"

                      >

                        {label}

                      </span>

                    </button>

                  );

                })}

              </div>


              <small>

                Les chiffres indiquent le nombre
                de campagnes.

              </small>

            </div>


            {/* ==================================
                PARTIE DROITE
            ================================== */}

            <div className="mvSide">

              <div className="mvLigne">

                <h3 aria-live="polite">

                  {zone}

                </h3>


                {selection && (

                  <button

                    type="button"

                    onClick={() => choisir('')}

                  >

                    Toutes les villes

                  </button>

                )}

              </div>


              {/* Cartes statistiques */}

              <div className="mvChiffres">

                <div>

                  <Layers size={19} />

                  En cours

                  <b>

                    {stats.actifs} / {stats.nb}

                  </b>

                </div>


                <div>

                  <Wallet size={19} />

                  Collecté

                  <b>

                    {tnd(stats.collecte)}

                  </b>

                </div>


                <div>

                  <Target size={19} />

                  À financer

                  <b>

                    {tnd(stats.reste)}

                  </b>

                </div>

              </div>


              {/* ==================================
                  COMPARAISON DES VILLES
              ================================== */}

              {villeSelectionnee &&
                localises.length > 1 && (

                  <label className="mvLigne">

                    Comparer avec

                    <select

                      value={seconde?.id || ''}

                      onChange={(event) =>
                        comparer(event.target.value)
                      }

                    >

                      <option value="">

                        Choisir une ville

                      </option>


                      {classement

                        .filter(
                          (c) => c.id !== selection
                        )

                        .map((c) => (

                          <option

                            key={c.id}

                            value={c.id}

                          >

                            {c.nom}

                          </option>

                        ))}

                    </select>

                  </label>

                )}


              {seconde ? (

                <div className="mvCompare">

                  <b>Indicateur</b>

                  <b>{zone}</b>

                  <b>{seconde.nom}</b>


                  {[

                    ['Campagnes', 'nb'],

                    ['En cours', 'actifs'],

                    ['Objectif', 'objectif'],

                    ['Collecté', 'collecte'],

                    ['Financé', 'taux'],

                    ['À financer', 'reste'],

                  ].map(([label, key]) => (

                    <div

                      key={key}

                      className="mvValeurs"

                    >

                      <span>

                        {label}

                      </span>


                      {[stats, seconde].map(
                        (s, i) => (

                          <strong key={i}>

                            {key === 'taux'

                              ? fmt(s.taux)

                              : ['nb', 'actifs']
                                  .includes(key)

                                ? s[key]

                                : tnd(s[key])}

                          </strong>

                        )
                      )}

                    </div>

                  ))}


                  <p>

                    Écart de financement restant

                    {' · '}

                    {tnd(

                      Math.abs(

                        stats.reste -
                        seconde.reste

                      )

                    )}

                  </p>

                </div>

              ) : (

                <>

                  {/* Classement des villes */}

                  <label className="mvLigne">

                    Classement des villes

                    <select

                      value={tri}

                      onChange={(event) =>
                        trier(event.target.value)
                      }

                    >

                      <option value="reste">

                        À financer

                      </option>

                      <option value="collecte">

                        Collecté

                      </option>

                      <option value="taux">

                        Taux de financement

                      </option>

                      <option value="nb">

                        Campagnes

                      </option>

                    </select>

                  </label>


                  {/* Pagination des villes */}

                  <Pages

                    liste={classement}

                    nom="villes"

                    taille={4}

                    filtre={filtre + tri}

                  >

                    {(lignes, debut) => (

                      <div className="mvListe">

                        {lignes.map((c, index) => (

                          <button

                            key={c.id}

                            type="button"

                            aria-pressed={
                              c.id === selection
                            }

                            onClick={() =>

                              choisir(

                                c.id === selection

                                  ? ''

                                  : c.id

                              )

                            }

                          >

                            <span>

                              <em>

                                {String(
                                  debut + index + 1
                                ).padStart(2, '0')}

                              </em>

                              {c.nom}

                            </span>


                            <b>

                              {tri === 'taux'

                                ? fmt(c.taux)

                                : tri === 'nb'

                                  ? c.nb

                                  : tnd(c[tri])}

                            </b>


                            {/* Barre animée */}

                            <i>

                              <i
                                style={{

                                  width:
                                    Math.max(

                                      0,

                                      100 *
                                      (c[tri] ?? 0)
                                      / max

                                    ) + '%',

                                }}
                              />

                            </i>

                          </button>

                        ))}


                        {!classement.length && (

                          <p>

                            Aucune ville localisée
                            pour ces filtres.

                          </p>

                        )}

                      </div>

                    )}

                  </Pages>

                </>

              )}


              <small>

                Montants des campagnes en cours.
                Le mois filtre les campagnes selon
                leurs dates. Les montants restent cumulés.

              </small>

            </div>

          </div>

        </div>

      </Panel>


      {/* ==================================
          PAGINATION DU TABLEAU ADMIN
      ================================== */}

      {children && (

        <section className="azTable">

          <h3>

            Campagnes · {zone}

          </h3>


          {!resultats.length && (

            <p>

              Aucune campagne pour ces filtres.

            </p>

          )}


          <Pages

            liste={resultats}

            nom="campagnes"

            taille={5}

            filtre={filtre + selection}

          >

            {(lignes) =>

              lignes.length

                ? children(lignes)

                : null

            }

          </Pages>

        </section>

      )}

    </>

  );

}