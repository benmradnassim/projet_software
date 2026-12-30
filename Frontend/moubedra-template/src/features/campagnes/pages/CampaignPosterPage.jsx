import './CampaignPosterPage.css';

import { useParams } from 'react-router-dom';

import {
  ArrowUpRight,
  MapPin,
} from 'lucide-react';

import {
  Badge,
  Button,
  EmptyState,
  Panel,
  SkeletonList,
} from '../../../design/components';

import {
  formatDate,
  tnd,
} from '../../../lib/format';

import { useApi } from '../../../lib/useApi';

import { getCampagne } from '../api';

import {
  pctCampagne,
} from '../components/CampaignCard';

import CampaignPosterDownload
  from '../components/CampaignPosterDownload';

import { VILLES } from '../tunisiaMap';


/* ==========================================
   CONFIGURATION DE LA CARTE
========================================== */

const carteTunisie =
  'https://www.openstreetmap.org/#map=7/34.0/9.8';

const comparaisonVille = new Intl.Collator(
  'fr',
  {
    sensitivity: 'base',
  }
);


/* ==========================================
   PAGE PRINCIPALE
========================================== */

export default function CampaignPosterPage() {

  const { id } = useParams();

  const {
    data,
    loading,
    error,
    reload,
  } = useApi(
    () => getCampagne(id),
    [id]
  );


  /* ==========================================
     CHARGEMENT
  ========================================== */

  if (loading) {

    return (
      <div className="pg">
        <SkeletonList />
      </div>
    );
  }


  /* ==========================================
     GESTION DES ERREURS
  ========================================== */

  if (error) {

    return (

      <div className="pg">

        <Panel title="Affiche de campagne indisponible">

          <p role="alert">
            {error.message ||
              'Impossible de charger la campagne.'}
          </p>

          <Button onClick={reload}>
            Réessayer
          </Button>

        </Panel>

      </div>

    );
  }


  /* ==========================================
     VÉRIFICATION DU STATUT
  ========================================== */

  if (!data || data.statut !== 'en_cours') {

    return (

      <div className="pg">

        <EmptyState

          image="campagnes"

          title="Affiche indisponible"

          text="Cette affiche est accessible pendant la campagne."

          actions={
            <Button to="/campagnes">
              Voir les campagnes
            </Button>
          }

        />

      </div>

    );
  }


  /* ==========================================
     DONNÉES DE LA CAMPAGNE
  ========================================== */

  const c = data;

  const ville = c.ville?.trim() || '';

  const pointCollecte =
    c.point_collecte?.trim() || '';

  const progression = pctCampagne(c);

  const coordonneesVille = VILLES.find(
    ([nom]) =>
      comparaisonVille.compare(nom, ville) === 0
  );


  /* ==========================================
     LOCALISATION OPENSTREETMAP
  ========================================== */

  let rechercheLieu = carteTunisie;

  if (coordonneesVille) {

    const [
      ,
      longitude,
      latitude,
    ] = coordonneesVille;

    rechercheLieu =
      `https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}` +
      `#map=13/${latitude}/${longitude}`;

  } else if (ville) {

    const recherche = encodeURIComponent(
      `${ville}, Tunisie`
    );

    rechercheLieu =
      `https://www.openstreetmap.org/search?query=${recherche}`;
  }


  /* ==========================================
     ANIMATION 3D AVEC LA SOURIS
  ========================================== */

  function animerAffiche(event) {

    if (event.pointerType !== 'mouse') {
      return;
    }

    const zone = event.target.closest(
      '.campaign-poster-stage'
    );

    if (!zone) return;

    const r = zone.getBoundingClientRect();

    const rotationX =
      (
        0.5 -
        (event.clientY - r.top) / r.height
      ) * 22;

    const rotationY =
      (
        (event.clientX - r.left) / r.width -
        0.5
      ) * 28;

    zone.style.setProperty(
      '--ax',
      `${rotationX}deg`
    );

    zone.style.setProperty(
      '--ay',
      `${rotationY}deg`
    );
  }


  /* ==========================================
     AFFICHAGE PRINCIPAL
  ========================================== */

  return (

    <div
      className="pg mbAffiche"
      onPointerMove={animerAffiche}
    >

      {/* ====================================
          PRÉSENTATION DE LA CAMPAGNE
      ==================================== */}

      <section className="maHero">


        {/* IMAGE DE LA CAMPAGNE */}

        <div className="maPhoto">

          {c.image && (

            <img
              src={c.image}
              alt=""
            />

          )}


          {/* STATUT ET CATÉGORIE */}

          <div className="maTags">

            <Badge tone="ok">
              En cours
            </Badge>

            {c.categorie && (

              <Badge tone="grey">
                {c.categorie}
              </Badge>

            )}

          </div>


          {/* TITRE ET ORGANISATEUR */}

          <header>

            <h1>
              {c.titre}
            </h1>

            <span>
              {c.organisation || c.organisateur_nom}
            </span>

          </header>

        </div>


        {/* ====================================
            INFORMATIONS DE LA CAMPAGNE
        ==================================== */}

        <div className="maInfos">


          {/* DATE DE FIN */}

          {c.date_fin && (

            <b>
              Jusqu’au {formatDate(c.date_fin)}
            </b>

          )}


          {/* DESCRIPTION */}

          <p>
            {c.description}
          </p>


          {/* ==================================
              FINANCEMENT ANIMÉ
          ================================== */}

          <div className="maResult">


            {/* CERCLE DE PROGRESSION */}

            <div className="maDial">

              <svg
                viewBox="0 0 100 100"
                aria-hidden="true"
              >

                {/* Cercle de fond */}

                <circle
                  cx="50"
                  cy="50"
                  r="43"
                  stroke="#ffffff26"
                />


                {/* Cercle animé */}

                <circle
                  cx="50"
                  cy="50"
                  r="43"
                  stroke="#91f4d2"
                  pathLength="100"

                  strokeDasharray={
                    Math.max(
                      0,
                      Math.min(100, progression)
                    ) + ' 100'
                  }

                />

              </svg>

              {progression} %

            </div>


            {/* MONTANT COLLECTÉ */}

            <div>

              <small>
                Montant collecté
              </small>

              <strong>
                {tnd(c.montant_collecte)}
              </strong>

              sur {tnd(c.objectif_montant)}

            </div>

          </div>


          {/* ==================================
              LIEU DE COLLECTE
          ================================== */}

          <div className="maLieu">

            <h2>

              <MapPin size={18} />

              Lieu de collecte

            </h2>


            {pointCollecte && (

              <p>
                {pointCollecte}
              </p>

            )}


            <a
              href={rechercheLieu}
              target="_blank"
              rel="noopener noreferrer"
            >

              {ville
                ? `Voir ${ville} sur la carte`
                : 'Voir la carte de Tunisie'}

              {' '}

              <ArrowUpRight
                size={15}
                style={{
                  verticalAlign: 'middle',
                }}
              />

            </a>

          </div>


          {/* ==================================
              BOUTON PARTICIPER
          ================================== */}

          <Button
            to={`/campagnes/${id}`}
            icon={ArrowUpRight}
          >

            Voir le détail et participer

          </Button>

        </div>

      </section>


      {/* ====================================
          PERSONNALISATION ET TÉLÉCHARGEMENT
      ==================================== */}

      <CampaignPosterDownload
        key={c.id}
        campagne={c}
        imageSrc={c.image}
      />

    </div>

  );
}