import piste from './instrumental.mp3?url';

import {
  useEffect,
  useRef,
  useState,
} from 'react';

import { QRCodeCanvas } from 'qrcode.react';

import {
  Button,
  Modal,
} from '../../../design/components/index.js';


/* ==========================================
   CRÉATION DES ANIMATIONS VIDÉO
========================================== */

function dessiner(el, c, im, qr, t) {

  const g = el.getContext('2d');

  const ville = c.ville || 'Tunisie';


  /* ==========================================
     GESTION DES TEXTES
  ========================================== */

  function bloc(s, y, h, max, color) {

    g.font = 'bold ' + h + 'px Arial';

    const lignes = [''];

    for (
      const mot of String(s).trim().split(/\s+/)
    ) {

      const i = lignes.length - 1;

      const ajout = (
        lignes[i] + ' ' + mot
      ).trim();

      if (
        lignes[i] &&
        g.measureText(ajout).width > 610
      ) {
        lignes.push(mot);
      } else {
        lignes[i] = ajout;
      }
    }

    const visibles = lignes.slice(0, max);

    visibles.forEach((l, i) => {

      txt(
        l + (
          i === max - 1 && lignes.length > max
            ? '…'
            : ''
        ),

        y + (
          i - (visibles.length - 1) / 2
        ) * h * 1.2,

        h,

        color
      );
    });
  }


  /* ==========================================
     COULEURS DE MOUBEDRA
  ========================================== */

  const navy = '#0b2344';

  const cream = '#fff9ed';

  const orange = '#ff754d';

  const mint = '#91f2ce';


  /* ==========================================
     RECTANGLES ARRONDIS
  ========================================== */

  function box(x, y, w, h, r, color) {

    g.fillStyle = color;

    g.beginPath();

    g.roundRect(x, y, w, h, r);

    g.fill();
  }


  /* ==========================================
     AFFICHAGE DES TEXTES
  ========================================== */

  function txt(
    s,
    y,
    h,
    color = cream,
    x = 360,
    w = 620
  ) {

    g.font = 'bold ' + h + 'px Arial';

    g.fillStyle = color;

    g.textAlign = 'center';

    g.fillText(s, x, y, w);
  }


  /* ==========================================
     DURÉE DES SCÈNES
  ========================================== */

  const times = [
    0,
    3,
    7,
    11,
    15,
    19,
    23,
    26,
  ];

  const i = times.findLastIndex(
    (a) => t >= a
  );

  const u = t - times[i];

  const e =
    1 - Math.pow(
      1 - Math.min(1, u * 1.65),
      3
    );

  const light = [2, 4, 6].includes(i);

  const ink = light ? navy : cream;


  /* ==========================================
     FOND DE LA VIDÉO
  ========================================== */

  box(
    0,
    0,
    720,
    1280,
    0,
    light ? cream : navy
  );


  /* ==========================================
     IMAGE DE CAMPAGNE AVEC ZOOM
  ========================================== */

  if (im && (i === 1 || i === 7)) {

    const h =
      Math.max(
        1280,
        (720 * im.height) / im.width
      ) *
      (
        1 + 0.013 * (
          i === 1 ? u : 4 - u
        )
      );

    const w = (h * im.width) / im.height;

    g.drawImage(
      im,
      (720 - w) / 2,
      (1280 - h) / 2,
      w,
      h
    );

    const gr = g.createLinearGradient(
      0,
      0,
      0,
      1280
    );

    gr.addColorStop(0, '#071f4288');

    gr.addColorStop(0.38, '#071f4211');

    gr.addColorStop(0.85, '#071f42fa');

    box(
      0,
      0,
      720,
      1280,
      0,
      i === 7 ? '#071f42d9' : gr
    );
  }


  /* ==========================================
     PARTICULES ANIMÉES EN PERSPECTIVE
  ========================================== */

  for (let k = 0; k < 3; k++) {

    for (let j = 0; j < 140; j++) {

      const a =
        (j * Math.PI) / 70 + t * 0.3;

      const b = t * 0.27 + k * 2.1;

      const z = 260 * Math.sin(a);

      const f = 940 / (940 - z);

      const x = 460 * Math.cos(a);

      const y = 345 * Math.sin(a);

      const X =
        360 +
        f * (
          x * Math.cos(b) -
          y * Math.sin(b)
        );

      const Y =
        630 +
        f * (
          y * Math.cos(b) +
          x * Math.sin(b)
        );

      if (
        X > 65 &&
        X < 655 &&
        Y > 300 &&
        Y < 990
      ) {
        continue;
      }

      g.globalAlpha =
        0.25 + 0.16 * Math.cos(a);

      box(
        X,
        Y,

        f * (j % 10 ? 3 : 11),

        f * (j % 10 ? 3 : 11),

        8,

        k === 1
          ? orange
          : light
            ? '#589e9c'
            : mint
      );
    }
  }

  g.globalAlpha = 1;


  /* Logo Moubedra */

  if (i) {

    txt(
      'Moubedra',
      112,
      39,
      ink
    );
  }

  g.save();

  g.translate(
    0,
    65 * (1 - e)
  );

  g.globalAlpha = e;


  /* ==========================================
     SCÈNES DE LA BANDE-ANNONCE
  ========================================== */

  switch (i) {


    /* ======================================
       SCÈNE 1 — INTRODUCTION
    ====================================== */

    case 0:

      txt(
        '♥',
        555,
        180,
        orange
      );

      txt(
        'Moubedra',
        704,
        110
      );

      txt(
        ville.toUpperCase(),
        798,
        27,
        mint
      );

      break;


    /* ======================================
       SCÈNE 2 — IMAGE ET TITRE
    ====================================== */

    case 1:

      box(
        170,
        760,
        380,
        62,
        31,
        orange
      );

      txt(
        c.categorie || 'Solidarité',
        801,
        26,
        navy,
        360,
        340
      );

      bloc(
        c.titre,
        950,
        64,
        4,
        cream
      );

      break;


    /* ======================================
       SCÈNE 3 — DESCRIPTION
    ====================================== */

    case 2:

      txt(
        'NOTRE MISSION',
        332,
        30,
        navy
      );

      box(
        310,
        378,
        100,
        9,
        5,
        orange
      );

      bloc(
        c.description || c.titre,
        665,
        47,
        7,
        navy
      );

      break;


    /* ======================================
       SCÈNE 4 — OBJECTIF FINANCIER
    ====================================== */

    case 3: {

      txt(
        'OBJECTIF DE LA CAMPAGNE',
        430,
        31,
        mint
      );

      const montant = Number(
        c.objectif_montant
      );

      txt(
        montant > 0
          ? (
              montant *
              Math.min(1, u / 1.5)
            ).toLocaleString('fr-FR', {

              maximumFractionDigits:
                u < 1.5 ? 0 : 3,

            })
          : 'Solidarité',

        687,

        150
      );

      txt(
        montant > 0
          ? 'dinars tunisiens'
          : ville,

        790,

        51,

        mint
      );

      break;
    }


    /* ======================================
       SCÈNE 5 — BESOINS MATÉRIELS
    ====================================== */

    case 4: {

      const besoins = Array.isArray(c.besoins)
        ? c.besoins.filter(Array.isArray)
        : [];

      txt(
        besoins.length
          ? 'Besoins déclarés'
          : 'Rejoignez-nous',

        340,

        58,

        navy
      );

      const cartes = besoins.length
        ? besoins
            .slice(0, 3)
            .map(
              ([nom, q]) =>
                nom + ' × ' + q
            )
        : [
            c.categorie || 'Solidarité',
            ville,
          ];


      cartes.forEach((label, n) => {

        g.save();

        g.translate(
          360,
          500 + n * 174
        );

        g.rotate(
          (n % 2 ? 1 : -1) *
          (
            0.04 +
            0.02 * Math.sin(2 * t)
          )
        );

        g.scale(
          Math.min(
            1,
            0.01 +
              Math.max(
                0,
                u - n * 0.32
              ) * 2
          ),
          1
        );

        box(
          -286,
          -64,
          572,
          142,
          32,
          navy
        );

        box(
          -286,
          -74,
          572,
          142,
          32,
          n % 2 ? mint : orange
        );

        txt(
          label,
          12,
          45,
          navy,
          0,
          520
        );

        g.restore();
      });


      if (besoins.length > 3) {

        txt(
          'Tous les besoins sur la fiche',
          1010,
          30,
          navy
        );
      }

      break;
    }


    /* ======================================
       SCÈNE 6 — POINT DE COLLECTE
    ====================================== */

    case 5:

      for (let n = 0; n < 3; n++) {

        const r =
          40 + ((n * 55 + u * 45) % 165);

        g.strokeStyle = '#7af5d890';

        g.lineWidth = 3;

        g.beginPath();

        g.ellipse(
          360,
          524,
          r,
          r * 0.28,
          0,
          0,
          7
        );

        g.stroke();
      }

      g.translate(
        0,
        -8 * Math.sin(u * 4)
      );

      txt(
        '●',
        465,
        205,
        orange
      );

      txt(
        '●',
        428,
        71,
        navy
      );

      g.fillStyle = orange;

      g.beginPath();

      g.moveTo(310, 433);

      g.lineTo(410, 433);

      g.lineTo(360, 514);

      g.fill();

      txt(
        c.point_collecte
          ? 'Point de collecte'
          : 'Ville de la campagne',

        660,

        58
      );

      bloc(
        c.point_collecte || ville,
        866,
        41,
        5,
        mint
      );

      break;


    /* ======================================
       SCÈNE 7 — DATE DE FIN
    ====================================== */

    case 6: {

      const fin = new Date(
        c.date_fin + 'T12:00:00Z'
      );

      txt(
        'FIN DE LA COLLECTE',
        397,
        31,
        navy
      );

      if (isNaN(fin.getTime())) {

        bloc(
          'Consultez la fiche',
          640,
          62,
          2,
          navy
        );

      } else {

        txt(
          fin.getUTCDate(),
          690,
          246,
          '#dd4928'
        );

        txt(
          fin.toLocaleDateString(
            'fr-FR',
            {
              month: 'long',
              year: 'numeric',
              timeZone: 'UTC',
            }
          ),

          800,

          64,

          navy
        );
      }

      break;
    }


    /* ======================================
       SCÈNE 8 — QR CODE
    ====================================== */

    case 7:

      txt(
        'À vous de jouer !',
        340,
        65
      );

      box(
        176,
        420,
        368,
        368,
        30,
        'white'
      );

      g.drawImage(
        qr,
        200,
        444
      );

      txt(
        'Scannez pour lire',
        910,
        50
      );

      txt(
        'la fiche de la campagne',
        970,
        42,
        mint
      );

      break;
  }

  g.restore();


  /* ==========================================
     NOM DE L'ORGANISATEUR ET VILLE
  ========================================== */

  txt(
    ville +
      '   /   ' +
      (c.organisateur_nom || 'Moubedra'),

    1185,

    22,

    ink
  );


  /* ==========================================
     BARRE DE PROGRESSION
  ========================================== */

  box(
    56,
    1220,
    608,
    5,
    3,
    '#88888855'
  );

  box(
    56,
    1220,
    (608 * t) / 30,
    5,
    3,
    orange
  );


  /* ==========================================
     TRANSITION ENTRE LES SCÈNES
  ========================================== */

  if (u < 0.32 && i) {

    const X = (720 * u) / 0.32;

    box(
      X,
      0,
      720,
      1280,
      0,
      orange
    );

    box(
      X + 40,
      0,
      720,
      1280,
      0,
      navy
    );
  }
}


/* ==========================================
   STUDIO DE GÉNÉRATION VIDÉO
========================================== */

function Studio({ c }) {

  const canvas = useRef(null);

  const qr = useRef(null);

  const [url, setUrl] = useState('');

  const [etat, setEtat] =
    useState('Préparation…');

  const [sansPhoto, setSansPhoto] =
    useState(false);


  /* URL automatique utilisée par le QR code */

  const lien =
    location.origin + '/campagnes/' + c.id;


  useEffect(() => {

    const audio = new AudioContext();

    let actif = true;

    let frame;

    let flux;

    let rec;

    let fichier;


    /* ======================================
       ARRÊTER LA GÉNÉRATION
    ====================================== */

    const arreter = () => {

      cancelAnimationFrame(frame);

      if (audio.state !== 'closed') {

        audio.close().catch(() => {});
      }

      if (rec?.state === 'recording') {

        rec.stop();
      }

      flux?.getTracks().forEach(
        (p) => p.stop()
      );
    };


    /* ======================================
       GESTION DES ERREURS
    ====================================== */

    function erreur() {

      if (!actif) return;

      actif = false;

      arreter();

      setEtat(
        'Export interrompu. Réouvre la fenêtre dans Chrome ou Edge et garde cet onglet visible.'
      );
    }


    /* Vérification de la visibilité */

    const verifier = () => {

      if (document.hidden && !fichier) {

        erreur();
      }
    };

    document.addEventListener(
      'visibilitychange',
      verifier
    );


    /* ======================================
       LANCEMENT DE LA GÉNÉRATION
    ====================================== */

    async function lancer() {

      await audio.resume();

      if (!actif) return;


      /* Chargement de la musique */

      const reponse = await fetch(piste);

      if (!reponse.ok) {

        throw Error('Audio indisponible');
      }

      const buffer =
        await audio.decodeAudioData(
          await reponse.arrayBuffer()
        );

      if (!actif) return;

      const source =
        audio.createBufferSource();

      source.buffer = buffer;


      /* Création de la piste audio */

      const sortie =
        audio.createMediaStreamDestination();


      /* Musique dans le fichier téléchargé */

      source.connect(sortie);


      /* Musique pendant la génération */

      source.connect(audio.destination);


      /* ======================================
         FORMAT DE LA VIDÉO
      ====================================== */

      const type = [

        'video/mp4;codecs=avc1.42E01F,mp4a.40.2',

        'video/webm;codecs=vp8,opus',

        'video/webm',

      ].find((m) =>
        MediaRecorder.isTypeSupported(m)
      );

      if (
        !type ||
        !canvas.current.captureStream
      ) {

        throw Error();
      }


      /* ======================================
         CHARGEMENT DE L'IMAGE
      ====================================== */

      let photo = null;

      if (c.image) {

        const im = new Image();

        im.crossOrigin = 'anonymous';

        im.src = c.image;

        try {

          await im.decode();

          photo = im;

        } catch {

          photo = null;
        }
      }

      if (!actif) return;

      setSansPhoto(!photo);

      const el = canvas.current;


      /* ======================================
         CAPTURE VIDÉO ET AUDIO
      ====================================== */

      flux = el.captureStream(25);

      flux.addTrack(
        sortie.stream.getAudioTracks()[0]
      );


      /* Enregistrement de la vidéo */

      rec = new MediaRecorder(flux, {

        mimeType: type,

        videoBitsPerSecond: 4500000,

      });


      const morceaux = [];


      rec.ondataavailable = (e) => {

        if (e.data.size) {

          morceaux.push(e.data);
        }
      };


      rec.onerror = erreur;


      /* ======================================
         PRÉPARATION DU TÉLÉCHARGEMENT
      ====================================== */

      rec.onstop = () => {

        if (!actif) return;

        if (!morceaux.length) {

          return erreur();
        }

        fichier = URL.createObjectURL(

          new Blob(morceaux, {

            type: type.split(';')[0],

          })
        );

        setUrl({

          lien: fichier,

          ext: type
            .split(';')[0]
            .split('/')[1],

        });

        setEtat('Vidéo prête');
      };


      /* Démarrage de l'enregistrement */

      rec.start();


      /* Démarrage de la musique */

      source.start();


      const debut = performance.now();


      /* ======================================
         ANIMATION DE 30 SECONDES
      ====================================== */

      function animer() {

        if (!actif) return;

        const t = Math.min(

          30,

          (performance.now() - debut) / 1000

        );

        try {

          dessiner(
            el,
            c,
            photo,
            qr.current,
            t
          );

          setEtat(
            'Création · ' +
              Math.floor(t) +
              ' / 30 s'
          );

          if (t < 30) {

            frame =
              requestAnimationFrame(animer);

          } else {

            arreter();
          }

        } catch {

          erreur();
        }
      }

      frame = requestAnimationFrame(animer);
    }


    lancer().catch(erreur);


    /* ======================================
       LIBÉRATION DES RESSOURCES
    ====================================== */

    return () => {

      actif = false;

      document.removeEventListener(
        'visibilitychange',
        verifier
      );

      arreter();

      if (fichier) {

        URL.revokeObjectURL(fichier);
      }
    };

  }, [c]);


  /* ==========================================
     STYLE DE L'APERÇU
  ========================================== */

  const style = {

    width: '100%',

    maxWidth: 'min(300px, 30vh)',

    borderRadius: 18,

    background: '#081932',

  };


  /* ==========================================
     AFFICHAGE DU STUDIO VIDÉO
  ========================================== */

  return (

    <div
      style={{
        textAlign: 'center',
      }}
    >

      {/* QR code intégré dans la vidéo */}

      <div hidden>

        <QRCodeCanvas
          ref={qr}
          value={lien}
          size={320}
          marginSize={4}
        />

      </div>


      {/* Bouton de téléchargement */}

      <div
        style={{
          marginBottom: 12,
        }}
      >

        {url ? (

          <a
            href={url.lien}

            download={
              'campagne-' +
              c.id +
              '.' +
              url.ext
            }

            style={{

              display: 'inline-block',

              background: '#183963',

              color: 'white',

              padding: '12px 20px',

              borderRadius: 24,

              fontWeight: 700,

              textDecoration: 'none',

              cursor: 'pointer',

            }}
          >

            ↓ Télécharger la vidéo{' '}
            {url.ext.toUpperCase()}

          </a>

        ) : (

          <button
            type="button"
            disabled

            style={{

              padding: '12px 20px',

              borderRadius: 24,

              background: '#e6edf6',

              color: '#465b74',

              border: 0,

              cursor: 'not-allowed',

            }}
          >

            Télécharger la vidéo · en attente

          </button>

        )}

      </div>


      {/* Aperçu de la vidéo */}

      {url ? (

        <video
          controls
          playsInline
          src={url.lien}
          style={style}
        />

      ) : (

        <canvas
          ref={canvas}
          width={720}
          height={1280}
          style={style}
        />

      )}


      {/* État de la génération */}

      <p role="status">

        {etat}

      </p>


      {/* Image indisponible */}

      {sansPhoto && (

        <p>

          Photo indisponible, fond bleu utilisé.

        </p>

      )}

    </div>
  );
}


/* ==========================================
   COMPOSANT PRINCIPAL BANDE-ANNONCE
========================================== */

export default function BandeAnnonce({ c }) {

  const [campagne, ouvrir] = useState(null);

  return (

    <>

      {/* Bouton organisateur */}

      <Button

        size="sm"

        variant="ghost"

        onClick={() => ouvrir(c)}

      >

        Générer la vidéo

      </Button>


      {/* Fenêtre de génération */}

      <Modal

        open={!!campagne}

        onClose={() => ouvrir(null)}

        title="Bande-annonce"

        width={540}

      >

        {campagne && (

          <Studio c={campagne} />

        )}

      </Modal>

    </>
  );
}