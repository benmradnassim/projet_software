import { useState, useEffect } from 'react';

import {
  Button,
  Modal
} from '../../../design/components/index.js';

import { simulerCampagne } from '../api';

import './Jumeau.css';


// ======================================================
// Formatage
// ======================================================

const fmt = (n) => n.toLocaleString('fr-FR');

const ecart = (n) =>
  (n > 0 ? '+' : '') +
  fmt(Number(n.toFixed(1))) +
  ' pts';


// ======================================================
// Jauge circulaire animée
// ======================================================

function Jauge({
  titre,
  valeur,
  couleur
}) {

  return (

    <div>

      <svg
        viewBox="0 0 120 110"
        aria-hidden="true"
      >

        <circle
          cx="60"
          cy="56"
          r="47"
          stroke="#385379"
        />

        <circle
          cx="60"
          cy="56"
          r="47"
          stroke={couleur}
          pathLength="100"
          strokeDasharray="100"
          strokeDashoffset={
            100 - (valeur ?? 0)
          }
          transform="rotate(-90 60 56)"
        />

        <text
          x="60"
          y="62"
          textAnchor="middle"
        >

          {valeur == null
            ? '—'
            : fmt(valeur) + ' %'}

        </text>

      </svg>

      {titre}

    </div>

  );

}


// ======================================================
// Simulation intelligente
// ======================================================

function Simulation({ c }) {

  // Paramètres originaux

  const base = {

    montant: Number(c.objectif_montant),

    jours:
      1 +
      (
        Date.parse(c.date_fin) -
        Date.parse(c.date_debut)
      ) / 86400000,

    debut: c.date_debut,

    taux: '',

    generer: false

  };


  const [p, setP] = useState(base);

  const [r, setR] = useState(null);

  const [erreur, setErreur] = useState('');


  // Modifier uniquement la copie virtuelle

  function changer(champs) {

    setR(null);

    setErreur('');

    setP((ancien) => ({

      ...ancien,

      generer: false,

      ...champs

    }));

  }


  // Recalcul automatique après modification

  useEffect(() => {

    if (
      !p.taux ||
      !p.debut ||
      !p.montant
    ) {
      return;
    }

    let actif = true;

    const id = setTimeout(async () => {

      try {

        const resultat = await simulerCampagne(
          c.id,
          p
        );

        if (actif) {
          setR(resultat);
        }

      } catch (e) {

        if (actif) {

          setErreur(
            e.message ||
            'Simulation indisponible.'
          );

        }

      }

    }, 400);


    return () => {

      actif = false;

      clearTimeout(id);

    };

  }, [c.id, p]);


  return (

    <section className="jd">

      {/* Informations originales */}

      <h3>
        {c.titre} · {c.ville}
      </h3>

      <p>

        Original · {fmt(base.montant)} TND
        {' · '}
        {base.jours} jours
        {' · '}
        {base.debut}

      </p>


      <div className="jdGrid">

        {/* Comparaison des scores */}

        <div className="jdFond">

          <Jauge
            titre="Campagne actuelle"
            valeur={r?.initial}
            couleur="#ff936f"
          />

          <Jauge
            titre="Simulation"
            valeur={r?.simulation}
            couleur="#63ffd4"
          />

          <strong aria-live="polite">

            {r
              ? ecart(
                  r.simulation - r.initial
                )
              : erreur
                ? 'À vérifier'
                : !p.taux
                  ? 'Saisis le taux de change'
                  : !p.debut || !p.montant
                    ? 'Complète les champs'
                    : 'Calcul…'}

          </strong>

        </div>


        {/* Paramètres interactifs */}

        <div className="jdForm">

          <h3>
            Paramètres de simulation
          </h3>


          {/* Taux de change */}

          <label>

            Valeur de 1 USD en TND

            <input
              type="number"
              step="any"
              min="0"
              placeholder="Ex. 3,001"
              value={p.taux}
              onChange={(e) =>
                changer({
                  taux: e.target.value
                })
              }
            />

          </label>


          {/* Objectif financier */}

          <label>

            Objectif financier (TND)

            <input
              type="number"
              min="0.001"
              step="0.001"
              value={p.montant}
              onChange={(e) =>
                changer({
                  montant: e.target.value
                })
              }
            />

          </label>


          <input
            aria-label="Ajuster le montant"
            type="range"
            min="1"
            max={Math.max(
              2,
              base.montant * 2,
              Number(p.montant)
            )}
            value={p.montant}
            onChange={(e) =>
              changer({
                montant: Number(e.target.value)
              })
            }
          />


          {/* Durée */}

          <label>

            Durée · {p.jours} jours

            <input
              type="range"
              min="2"
              max="60"
              value={p.jours}
              onChange={(e) =>
                changer({
                  jours: Number(e.target.value)
                })
              }
            />

          </label>


          {/* Date de lancement */}

          <label>

            Date de lancement

            <input
              type="date"
              value={p.debut}
              onChange={(e) =>
                changer({
                  debut: e.target.value
                })
              }
            />

          </label>


          {/* Génération intelligente */}

          <button
            type="button"
            disabled={!r}
            onClick={() =>
              changer({
                generer: true
              })
            }
          >

            ✨ Générer les scénarios

          </button>

        </div>

      </div>


      {/* Affichage des erreurs */}

      {erreur && (

        <p role="alert">
          {erreur}
        </p>

      )}


      {/* Scénarios proposés */}

      {r?.choix?.length > 0 && (

        <h3>
          Comparer les scénarios
        </h3>

      )}


      <div className="jdChoix">

        {r?.choix.map((x) => (

          <button
            type="button"
            key={x.nom}
            onClick={() =>
              changer({

                montant: x.montant,

                jours: x.jours,

                debut: x.debut

              })
            }
          >

            <b>

              {x.nom === 'Prudent' && '🌱 '}

              {x.nom === 'Équilibré' && '⚖️ '}

              {x.nom === 'Ambitieux' && '🚀 '}

              {x.nom} · {fmt(x.score)} %

            </b>

            <br />

            {fmt(x.montant)} TND

            {' · '}

            {x.jours} jours

            <br />

            {x.debut}

          </button>

        ))}

      </div>


      {/* Intelligence artificielle explicable */}

      {r && (

        <details>

          <summary>

            🧠 Pourquoi cet écart de score ?

          </summary>

          <p>

            Chaque paramètre est testé séparément
            sur le brouillon original.
            Les effets ne s’additionnent pas
            forcément.

          </p>

          {Object.entries(r.effets).map(
            ([nom, valeur]) => (

              <p key={nom}>

                {nom} · {ecart(valeur)}

              </p>

            )
          )}

        </details>

      )}


      <p>

        Score expérimental Kickstarter,
        non validé en Tunisie.
        Aucun changement enregistré.

      </p>


      {/* Réinitialisation */}

      <button
        type="button"
        onClick={() =>
          changer({
            ...base,
            taux: p.taux
          })
        }
      >

        ↻ Réinitialiser

      </button>

    </section>

  );

}


// ======================================================
// Bouton et fenêtre de simulation
// ======================================================

export default function Jumeau({ c }) {

  const [open, setOpen] = useState(false);

  return (

    <>

      <Button
        size="sm"
        variant="ghost"
        onClick={() => setOpen(true)}
      >

        🧬 Simuler ma campagne

      </Button>


      <Modal
        open={open}
        onClose={() => setOpen(false)}
        width={980}
        title="Jumeau numérique"
      >

        {open && (

          <Simulation c={c} />

        )}

      </Modal>

    </>

  );

}