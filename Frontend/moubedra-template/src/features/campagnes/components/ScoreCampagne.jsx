import { useId } from 'react';
import {
  Sparkles,
  ArrowRight,
  LoaderCircle,
} from 'lucide-react';

import './ScoreCampagne.css';

export default function ScoreCampagne({
  prediction,
  taux,
  modifierTaux,
  analyserSucces,
  loadingIA,
  erreurIA,
}) {
  const id = useId();

  const score = prediction?.score;

  const ok =
    Number.isFinite(score) &&
    score >= 0 &&
    score <= 100;

  const valeur = ok
    ? score.toFixed(1).replace('.', ',') + ' %'
    : '—';

  // Effet 3D suivant les mouvements de la souris
  function relief(e) {
    if (e.pointerType !== 'mouse') return;

    const rectangle =
      e.currentTarget.getBoundingClientRect();

    const x =
      (e.clientX - rectangle.left) /
        rectangle.width -
      0.5;

    const y =
      (e.clientY - rectangle.top) /
        rectangle.height -
      0.5;

    e.currentTarget.style.setProperty(
      '--inclinaison',
      `rotateX(${-y * 17}deg) rotateY(${x * 22}deg)`
    );
  }

  // Retour à la position initiale
  function reinitialiserRelief(e) {
    e.currentTarget.style.removeProperty(
      '--inclinaison'
    );
  }

  return (
    <section
      className="mcScore"
      aria-label="Prédiction du succès"
    >
      {/* Jauge circulaire interactive */}

      <div
        className="mcDial"
        onPointerMove={relief}
        onPointerLeave={reinitialiserRelief}
      >
        <div className="mcFace">

          <svg
            viewBox="0 0 200 200"
            aria-hidden="true"
          >
            {/* Dégradé lumineux */}

            <defs>
              <linearGradient
                id={id}
                x1="0"
                y1="0"
                x2="1"
                y2="1"
              >
                <stop stopColor="#ff7054" />

                <stop
                  offset="1"
                  stopColor="#ffdb98"
                />
              </linearGradient>
            </defs>

            {/* Graduations extérieures */}

            <circle
              r="90"
              cx="100"
              cy="100"
              fill="none"
              stroke="#94cfff"
              strokeDasharray="1 6.07"
              strokeWidth="5"
              opacity=".65"
            />

            {/* Cercle de progression */}

            <g
              fill="none"
              strokeWidth="11"
              transform="rotate(-90 100 100)"
            >
              <circle
                r="75"
                cx="100"
                cy="100"
                stroke="#ffffff19"
              />

              {/* Progression animée du score */}

              {ok && score > 0 && (
                <circle
                  className="mcArc"
                  r="75"
                  cx="100"
                  cy="100"
                  stroke={`url(#${id})`}
                  strokeLinecap="round"
                  pathLength="100"
                  strokeDasharray="100"
                  strokeDashoffset={100 - score}
                />
              )}
            </g>
          </svg>

          {/* Pourcentage au centre */}

          <div role="status">

            <strong>
              {loadingIA ? '…' : valeur}
            </strong>

            <span>
              {loadingIA
                ? 'Calcul en cours'
                : 'Score estimé'}
            </span>

          </div>

        </div>
      </div>

      {/* Partie droite */}

      <div className="mcControls">

        {/* Nom du modèle */}

        <div className="mcTag">
          <Sparkles
            size={16}
            aria-hidden="true"
          />

          Random Forest
        </div>

        {/* Titre */}

        <h3>
          Chances de succès au lancement
        </h3>

        {/* Taux de change */}

        <label htmlFor={`${id}-rate`}>
          Valeur de 1 USD en TND
        </label>

        <div className="mcActions">

          <input
            id={`${id}-rate`}
            type="number"
            inputMode="decimal"
            min="0.001"
            step="any"
            value={taux}
            placeholder="Ex. 3,00"
            disabled={loadingIA}
            onChange={(e) =>
              modifierTaux(e.target.value)
            }
          />

          {/* Bouton de prédiction */}

          <button
            type="button"
            disabled={loadingIA}
            onClick={analyserSucces}
          >
            {loadingIA ? (
              <>
                Calcul…

                <LoaderCircle
                  className="mcSpin"
                  size={17}
                />
              </>
            ) : (
              <>
                {ok ? 'Recalculer' : 'Analyser'}

                <ArrowRight size={17} />
              </>
            )}
          </button>

        </div>

        {/* Gestion des erreurs */}

        {erreurIA && (
          <div role="alert">
            {erreurIA}
          </div>
        )}

        {/* Information sur le modèle */}

        <small>
          Score expérimental basé sur Kickstarter.
          Fiabilité non vérifiée en Tunisie.
        </small>

      </div>

    </section>
  );
}