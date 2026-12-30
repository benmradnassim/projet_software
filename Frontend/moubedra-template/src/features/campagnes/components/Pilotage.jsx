import { useEffect, useState } from 'react';

import { QRCodeSVG } from 'qrcode.react';

import {
  Activity,
  ArrowUpRight,
  Target,
  TrendingUp,
  Wallet,
  Clock,
} from 'lucide-react';

import {
  Button,
  Modal,
} from '../../../design/components';

import {
  getCampagne,
  predireSucces,
} from '../api';

import { analyse } from '../analyse';

import ScoreCampagne from './ScoreCampagne';

import './Pilotage.css';


// ========================================
// FORMATAGE DES MONTANTS
// ========================================

const argent = (n) =>
  n.toLocaleString('fr-FR', {
    maximumFractionDigits: 3,
  }) + ' TND';


// ========================================
// TABLEAU DE PILOTAGE
// ========================================
// ========================================
// COMPTEUR NUMÉRIQUE ANIMÉ
// ========================================

function MontantAnime({ valeur }) {

  const [nombre, setNombre] = useState(0);

  useEffect(() => {

    const cible = Number(valeur);

    if (!Number.isFinite(cible)) {
      setNombre(0);
      return;
    }

    const reduireAnimation = window.matchMedia(
      '(prefers-reduced-motion: reduce)'
    ).matches;

    if (reduireAnimation) {

      setNombre(cible);

      return;

    }

    const duree = 1500;

    let animation;

    let debut;

    function animer(temps) {

      if (debut === undefined) {
        debut = temps;
      }

      const progression = Math.min(
        (temps - debut) / duree,
        1
      );

      // Ralentissement progressif

      const effet =
        1 - Math.pow(1 - progression, 3);

      setNombre(cible * effet);

      if (progression < 1) {

        animation =
          requestAnimationFrame(animer);

      } else {

        setNombre(cible);

      }

    }

    const timer = setTimeout(() => {

      animation =
        requestAnimationFrame(animer);

    }, 450);

    return () => {

      clearTimeout(timer);

      cancelAnimationFrame(animation);

    };

  }, [valeur]);

  return (

    <span
      style={{
        fontVariantNumeric: 'tabular-nums',
      }}
    >
      {argent(nombre)}
    </span>

  );

}




function Tableau({ c }) {

  const [camp, changer] = useState(c);

  const [info, message] = useState(
    'Actualisation…'
  );

  // États de la prédiction IA

  const [taux, saisir] = useState('');

  const [resultat, noter] = useState(null);

  const [attente, patienter] = useState(false);

  const [erreur, signaler] = useState('');

  // Identification des données utilisées
  // pour la prédiction

  const cle = JSON.stringify([
    camp.titre,
    camp.date_debut,
    camp.date_fin,
    camp.objectif_montant,
  ]);

  // Analyse financière de la campagne

  const a = analyse(camp);

  // Pourcentage de financement

  const pct =
    a.objectif > 0
      ? (100 * a.collecte) / a.objectif
      : 0;

  // Lien du QR code

  const lien = new URL(
    '/campagnes/' + c.id,
    window.location.origin
  ).href;


  // ========================================
  // ACTUALISATION AUTOMATIQUE
  // ========================================

  useEffect(() => {

    let actif = true;

    let timer;

    async function charger() {

      try {

        const data = await getCampagne(c.id);

        if (!actif) return;

        if (!data) {
          throw new Error();
        }

        changer(data);

        message(
          'Actualisé à ' +
          new Date().toLocaleTimeString('fr-FR')
        );

      } catch {

        if (actif) {
          message(
            'Actualisation impossible · dernières données conservées'
          );
        }

      }

      // Actualisation toutes les 15 secondes

      if (actif) {
        timer = setTimeout(charger, 15000);
      }

    }

    charger();

    return () => {

      actif = false;

      clearTimeout(timer);

    };

  }, [c.id]);


  // ========================================
  // PRÉDICTION MACHINE LEARNING
  // ========================================

  async function calculer() {

    const t = Number(taux);

    if (!Number.isFinite(t) || t <= 0) {

      signaler(
        'Veuillez saisir un taux de change positif.'
      );

      return;

    }

    patienter(true);

    signaler('');

    noter(null);

    try {

      const data = await predireSucces(
        c.id,
        t
      );

      if (!Number.isFinite(data?.score)) {

        throw new Error(
          'Score indisponible.'
        );

      }

      noter({
        cle,
        data,
      });

    } catch (e) {

      signaler(
        e.message ||
        'Analyse indisponible.'
      );

    } finally {

      patienter(false);

    }

  }


  // Vérification de la période de collecte

  const suivi =
    a.actif && a.manque > 0;


  // ========================================
  // AFFICHAGE PRINCIPAL
  // ========================================

  return (

    <div className="mpVue">

      {/* Indicateur d'actualisation */}

      <div className="mpLive">

        <Activity size={16} />

        {info}

      </div>


      {/* ==================================
          CARTE FINANCIÈRE PRINCIPALE
      ================================== */}

      <div className="mpHero">

        <div>

          <span>
            Montant collecté
          </span>

<strong>
  <MontantAnime valeur={a.collecte} />
</strong>
          {/* Barre de progression */}

          <div
            className="mpBar"
            role="progressbar"
            aria-label="Financement"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.max(
              0,
              Math.min(100, pct)
            )}
          >

            <i
              style={{
                width:
                  Math.max(
                    0,
                    Math.min(100, pct)
                  ) + '%',
              }}
            />

          </div>

          <b>
            {pct
              .toFixed(1)
              .replace('.', ',')}

            {' % financés'}
          </b>

        </div>


        {/* Objectif et montant restant */}

        <div className="mpStats">

          <span>

            <Target />

            Objectif

            <b>
              {argent(a.objectif)}
            </b>

          </span>

          <span>

            <Wallet />

            Reste à financer

            <b>
              {argent(a.manque)}
            </b>

          </span>

        </div>

      </div>


      {/* ==================================
          STATISTIQUES DE LA CAMPAGNE
      ================================== */}

      {suivi ? (

        <div className="mpRow">

          {/* Projection financière */}

          <div>

            <TrendingUp />

            {' '}Projection finale
<strong>
  <MontantAnime valeur={a.projection} />
</strong>

            <small>
              {argent(a.moyenne)}
              {' / jour en moyenne'}
            </small>

          </div>


          {/* Jours restants */}

          <div>

            <Clock />

            {' '}Jours restants

            <strong>
              {a.reste}
            </strong>

            <small>

              {a.reste

                ? argent(
                    a.manque / a.reste
                  ) + ' / jour dès demain'

                : 'Dernier jour de collecte'}

            </small>

          </div>


          {/* Score d'urgence */}

          <div>

            <Activity />

            {' '}Urgence

            <strong>
              {a.score} / 100
            </strong>

            <small>

              {a.projection < a.objectif

                ? 'Rythme insuffisant'

                : 'En bonne voie'}

            </small>

          </div>

        </div>

      ) : (

        <div className="mpEtat">

          {a.objectif > 0 && !a.manque

            ? 'Objectif atteint !'

            : 'Hors période de collecte'}

        </div>

      )}


      {/* ==================================
          PRÉDICTION IA ET QR CODE
      ================================== */}

      <div className="mpBottom">

        {/* Composant Machine Learning */}

        <ScoreCampagne

          prediction={
            resultat?.cle === cle
              ? resultat.data
              : null
          }

          taux={taux}

          modifierTaux={(valeur) => {

            saisir(valeur);

            noter(null);

            signaler('');

          }}

          analyserSucces={calculer}

          loadingIA={attente}

          erreurIA={erreur}

        />


        {/* QR code interactif */}

        {a.actif && (

          <a
            className="mpQR"
            href={lien}
          >

            <QRCodeSVG

              value={lien}

              size={148}

              marginSize={4}

              fgColor="#122948"

              bgColor="#ffffff"

            />

            <b>

              Ouvrir la campagne

              <ArrowUpRight size={16} />

            </b>

          </a>

        )}

      </div>

    </div>

  );

}


// ========================================
// COMPOSANT PRINCIPAL PILOTAGE
// ========================================

export default function Pilotage({ c }) {

  const [open, ouvrir] = useState(false);

  return (

    <>

      {/* Bouton d'ouverture */}

      <Button

        size="sm"

        variant="ghost"

        onClick={() => ouvrir(true)}

      >

        Projection et direct

      </Button>


      {/* Fenêtre de pilotage */}

      <Modal

        open={open}

        onClose={() => ouvrir(false)}

        width={940}

        title={

          <span className="mpTitre">

            <small>
              Pilotage de campagne
            </small>

            {c.titre}

          </span>

        }

      >

        {open && (

          <Tableau
            key={c.id}
            c={c}
          />

        )}

      </Modal>

    </>

  );

}