import { useState } from 'react';

import { Modal } from '../../../design/components';

import { useCountUp } from '../../../design/hooks/useCountUp';

import {
  MapPinned,
  ArrowUpRight,
} from 'lucide-react';

import {
  VILLES,
  CONTOUR_TUNISIE,
} from '../tunisiaMap';

import { analyse } from '../analyse';


// ======================================================
// Normalisation des noms de villes
// ======================================================

const cle = (s) =>
  (s || '')
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .trim()
    .toLowerCase();


// ======================================================
// Conversion des coordonnées géographiques
// ======================================================

const xy = ([x, y]) => [
  25 + (x - 7.1) * 59,
  (37.6 - y) * 73,
];


// ======================================================
// Compteur numérique animé
// ======================================================

function Compteur({ montant, prix }) {

  const valeur = useCountUp(montant, {
    duration: 950,
  });

  return (
    <span
      className="geoMontant"
      aria-label={prix(montant)}
    >
      <span aria-hidden="true">
        {prix(
          valeur < montant
            ? Math.floor(valeur)
            : montant
        )}
      </span>
    </span>
  );
}


// ======================================================
// Composant principal
// ======================================================

export default function CarteBesoins({
  campagnes,
  choisir,
}) {

  // Ville sélectionnée

  const [ville, voir] = useState('');


  // Ouverture et fermeture de la fenêtre

  const [open, setOpen] = useState(false);


  // Stockage des statistiques régionales

  const zones = new Map();

  let absentes = 0;


  // ====================================================
  // Regroupement des campagnes par ville
  // ====================================================

  for (const c of campagnes) {

    const a = analyse(c);


    // Ignorer les campagnes inactives
    // ou ayant atteint leur objectif

    if (!a.actif || !a.manque) {
      continue;
    }


    // Recherche des coordonnées de la ville

    const lieu = VILLES.find(
      ([nom]) => cle(nom) === cle(c.ville)
    );


    // Gestion des villes inconnues

    if (!lieu) {
      absentes++;
      continue;
    }


    const [nom, x, y] = lieu;


    // Initialisation des informations régionales

    const z = zones.get(nom) || {
      nom,
      point: xy([x, y]),
      total: 0,
      liste: [],
    };


    // Addition des besoins financiers

    z.total += a.manque;


    // Enregistrement des campagnes

    z.liste.push(c);

    zones.set(nom, z);
  }


  // ====================================================
  // Classement décroissant des besoins
  // ====================================================

  const lignes = [...zones.values()].sort(
    (a, b) => b.total - a.total
  );


  // Sélection automatique de la première ville

  const selection =
    zones.get(ville) || lignes[0];


  // ====================================================
  // Calcul du montant total restant
  // ====================================================

  const total = lignes.reduce(
    (s, z) => s + z.total,
    0
  );


  // ====================================================
  // Calcul de l'intensité thermique
  // ====================================================

  const ratio = (z) =>
    z.total / lignes[0].total;


  // Couleurs du design system Moubedra

  const couleurs = [
    'var(--green)',
    'var(--wait-fg)',
    'var(--orange)',
    'var(--no-fg)',
  ];


  // Attribution automatique de la couleur

  const couleur = (z) =>
    couleurs[
      Math.min(
        3,
        Math.floor(4 * ratio(z))
      )
    ];


  // ====================================================
  // Format des montants en dinars tunisiens
  // ====================================================

  const prix = (n) =>
    n.toLocaleString('fr-FR', {
      maximumFractionDigits: 3,
    }) + ' TND';


  // ====================================================
  // Génération du rapport PDF régional
  // ====================================================

  async function rapport() {

    if (!selection) return;

    const { jsPDF } = await import('jspdf');

    const doc = new jsPDF();


    // Nettoyage des espaces pour le PDF

    const texte = (s) =>
      s.replace(/[\u202f\u00a0]/g, ' ');


    // Titre du rapport

    doc.setFontSize(18);

    doc.text(
      'Moubedra | ' + selection.nom,
      16,
      22
    );


    // Date et montant restant

    doc.setFontSize(11);

    doc.text(
      'Reste à financer au ' +
      new Date().toLocaleDateString('fr-FR') +
      ' : ' +
      texte(prix(selection.total)),
      16,
      34
    );


    let y = 50;


    // Liste des campagnes de la ville

    for (const c of selection.liste) {

      const titre = doc.splitTextToSize(
        texte(c.titre),
        123
      );


      // Gestion des sauts de page

      if (y + titre.length * 6 > 275) {

        doc.addPage();

        y = 20;
      }


      // Nom de la campagne

      doc.text(
        titre,
        16,
        y
      );


      // Montant manquant

      doc.text(
        texte(prix(analyse(c).manque)),
        194,
        y,
        {
          align: 'right',
        }
      );


      y += titre.length * 6 + 5;
    }


    // Téléchargement automatique

    doc.save(
      'Besoins-' + selection.nom + '.pdf'
    );
  }


  // ====================================================
  // Affichage du composant
  // ====================================================

  return (

    <>

      {/* =================================================
          Bouton d'ouverture de la carte thermique
      ================================================= */}
{/* Bouton compact et animé */}

<div className="geoMini-container">

  <button
    type="button"
    className="geoMini-btn"
    onClick={() => setOpen(true)}
    aria-haspopup="dialog"
  >

    {/* Icône animée */}

    <span className="geoMini-icon">
      <MapPinned
        size={20}
        aria-hidden="true"
      />
    </span>

    {/* Titre */}

    <span className="geoMini-title">
      Carte des besoins
    </span>

    {/* Nombre de villes */}

    <span className="geoMini-count">

      <span className="geoMini-dot" />

      {lignes.length} ville{lignes.length !== 1 ? 's' : ''}

    </span>

    {/* Flèche */}

    <span className="geoMini-arrow">
      <ArrowUpRight
        size={17}
        aria-hidden="true"
      />
    </span>

  </button>

</div>
      

      {/* =================================================
          Fenêtre modale
      ================================================= */}

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Carte des besoins financiers · Tunisie"
        width={1050}
      >

        <div className="geoM">

          {selection ? (

            <>

              <div className="geoM-body">


                {/* =====================================
                    Partie gauche : carte interactive
                ===================================== */}

                <div className="geoM-map">

                  <svg
                    viewBox="0 0 310 560"
                    aria-label="Carte des villes"
                  >


                    {/* Contour animé de la Tunisie */}

                    <polygon
                      points={
                        CONTOUR_TUNISIE[0][0]
                          .map(xy)
                          .join(' ')
                      }
                      fill="var(--paper)"
                      stroke="var(--navy)"
                      strokeWidth="2"
                    />


                    {/* Affichage des zones thermiques */}

                    {lignes.map((z) => {

                      const [x, y] = z.point;


                      // Taille du halo proportionnelle
                      // au besoin financier

                      const r =
                        11 + 22 * Math.sqrt(ratio(z));


                      return (

                        <g
                          key={z.nom}
                          fill={couleur(z)}
                          onClick={() => voir(z.nom)}
                        >


                          {/* Infobulle au survol */}

                          <title>
                            {z.nom} · {prix(z.total)}
                          </title>


                          {/* Halo extérieur */}

                          <circle
                            cx={x}
                            cy={y}
                            r={r}
                            opacity=".17"
                            pointerEvents="none"
                          />


                          {/* Halo intermédiaire */}

                          <circle
                            cx={x}
                            cy={y}
                            r={r / 2}
                            opacity=".32"
                            pointerEvents="none"
                          />


                          {/* Point central de la ville */}

                          <circle
                            cx={x}
                            cy={y}
                            r="7"
                            stroke="var(--paper)"
                            strokeWidth="2"
                          />

                        </g>

                      );
                    })}


                    {/* Cercle animé de sélection */}

                    <circle
                      className="geoM-ring"
                      cx={selection.point[0]}
                      cy={selection.point[1]}
                      r="12"
                      fill="none"
                      stroke="var(--navy)"
                      strokeWidth="3"
                    />


                    {/* Onde radar dynamique */}

                    <circle
                      key={selection.nom}
                      className="geoEcho"
                      cx={selection.point[0]}
                      cy={selection.point[1]}
                      r="10"
                      fill="none"
                      stroke={couleur(selection)}
                      strokeWidth="3"
                      pointerEvents="none"
                    />


                  </svg>


                  {/* Indicateur animé de la ville */}

                  <b>

                    {selection.nom}

                    {' · '}

                    <Compteur
                      key={selection.nom}
                      montant={selection.total}
                      prix={prix}
                    />

                  </b>

                </div>


                {/* =====================================
                    Partie droite : statistiques
                ===================================== */}

                <div className="geoM-rank">


                  {/* Nombre de villes */}

                  <span>

                    Reste à financer · {lignes.length}
                    {' '}
                    villes localisées

                  </span>


                  {/* Compteur total animé */}

                  <strong>

                    <Compteur
                      montant={total}
                      prix={prix}
                    />

                  </strong>


                  {/* ===================================
                      Classement des villes
                  =================================== */}

                  <div className="geoM-list">

                    {lignes.map((z, i) => (

                      <button
                        key={z.nom}
                        type="button"
                        aria-pressed={z === selection}
                        onClick={() => voir(z.nom)}
                      >


                        {/* Numéro et nom de la ville */}

                        <span>

                          {i + 1}. {z.nom}

                        </span>


                        {/* Montant manquant */}

                        <b>

                          {prix(z.total)}

                        </b>


                        {/* Barre de progression animée */}

                        <i>

                          <i
                            style={{
                              width:
                                ratio(z) * 100 + '%',

                              background:
                                couleur(z),
                            }}
                          />

                        </i>

                      </button>

                    ))}

                  </div>


                  {/* ===================================
                      Légende des couleurs
                  =================================== */}

                  <div className="geoM-key">

                    {couleurs.map((color, i) => (

                      <span key={color}>

                        <b style={{ color }}>
                          ●
                        </b>

                        {' '}

                        {i * 25}–{(i + 1) * 25} %

                      </span>

                    ))}

                  </div>


                  {/* Explication du calcul */}

                  <small>

                    Échelle relative au montant
                    manquant le plus élevé.

                  </small>

                </div>


              </div>


              {/* =======================================
                  Informations de la ville sélectionnée
              ======================================= */}

              <div
                key={selection.nom}
                className="geoM-foot"
                aria-live="polite"
              >

                <div>


                  {/* Nom et nombre de campagnes */}

                  <b>

                    {selection.nom}

                    {' · '}

                    {selection.liste.length}

                    {' '}campagne

                    {selection.liste.length > 1
                      ? 's'
                      : ''}

                  </b>


                  {/* Liste des campagnes */}

                  {selection.liste.map((c) => (

                    <p key={c.id}>

                      {c.titre}

                    </p>

                  ))}

                </div>


                {/* =====================================
                    Bouton téléchargement PDF
                ===================================== */}

                <button
                  type="button"
                  onClick={rapport}
                >

                  Rapport PDF

                </button>


                {/* =====================================
                    Bouton de filtrage automatique
                ===================================== */}

                <button
                  type="button"
                  onClick={() => {

                    choisir(
                      selection.liste[0].ville
                    );

                    setOpen(false);

                  }}
                >

                  Filtrer sur {selection.nom} →

                </button>

              </div>

            </>

          ) : (

            /* Aucune campagne disponible */

            <p>

              Aucun besoin financier localisé.

            </p>

          )}


          {/* ===========================================
              Gestion des villes sans coordonnées
          =========================================== */}

          {absentes > 0 && (

            <p>

              Campagnes sans coordonnées,
              exclues du total : {absentes}

            </p>

          )}

        </div>

      </Modal>

    </>

  );
}