import { useEffect, useRef, useState } from 'react';
import { Download } from 'lucide-react';
import { Button, Input, Panel, Select } from '../../../design/components';

const taille = 1080;
const logoSrc = `${import.meta.env.BASE_URL}logo-moubedra.png`;

const themes = [
  { value: '#215a76', label: 'Bleu océan' },
  { value: '#1d3762', label: 'Bleu Moubedra' },
  { value: '#a93623', label: 'Terracotta' },
  { value: '#326347', label: 'Vert forêt' },
];

function chargerImage(source) {
  if (!source) return Promise.resolve(null);

  return new Promise((resolve) => {
    const image = new Image();
    image.crossOrigin = 'anonymous';
    image.onload = () => resolve(image);
    image.onerror = () => resolve(null);
    image.src = source;
  });
}

function dessinerTexteCentre(ctx, texte, zone, police, tailleMax) {
  const mots = texte.trim().split(/\s+/);
  let taillePolice = tailleMax;
  let lignes;
  let interligne;

  do {
    ctx.font = `900 ${taillePolice}px ${police}`;
    interligne = taillePolice * 1.08;
    lignes = [mots[0]];

    for (const mot of mots.slice(1)) {
      const index = lignes.length - 1;
      const proposition = `${lignes[index]} ${mot}`;

      if (ctx.measureText(proposition).width <= zone.largeur) {
        lignes[index] = proposition;
      } else {
        lignes.push(mot);
      }
    }

    if (lignes.length * interligne <= zone.hauteur) break;
    taillePolice -= 2;
  } while (taillePolice >= 18);

  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';

  const premierY = zone.y + (zone.hauteur - lignes.length * interligne) / 2;

  lignes.forEach((ligne, index) => {
    const y = premierY + (index + 0.5) * interligne;
    ctx.fillText(ligne, taille / 2, y, zone.largeur);
  });
}

function dessinerAffiche(canvas, campagne, message, couleur, photo, logo) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  ctx.fillStyle = couleur;
  ctx.fillRect(0, 0, taille, taille);

  if (photo) {
    const ratio = Math.max(
      taille / photo.naturalWidth,
      taille / photo.naturalHeight,
    );
    const largeurPhoto = photo.naturalWidth * ratio;
    const hauteurPhoto = photo.naturalHeight * ratio;

    ctx.drawImage(
      photo,
      (taille - largeurPhoto) / 2,
      (taille - hauteurPhoto) / 2,
      largeurPhoto,
      hauteurPhoto,
    );
  }

  // Les dégradés dégagent le sujet au centre et renforcent le contraste du texte.
  const voile = ctx.createLinearGradient(0, 0, 0, taille);
  voile.addColorStop(0, couleur);
  voile.addColorStop(0.23, `${couleur}f5`);
  voile.addColorStop(0.43, `${couleur}00`);
  voile.addColorStop(0.57, `${couleur}00`);
  voile.addColorStop(0.79, `${couleur}f5`);
  voile.addColorStop(1, couleur);
  ctx.fillStyle = voile;
  ctx.fillRect(0, 0, taille, taille);

  // Trait décoratif autour du sujet.
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.86)';
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(-30, 640);
  ctx.bezierCurveTo(185, 365, 350, 340, 239, 579);
  ctx.bezierCurveTo(129, 817, 477, 774, 708, 580);
  ctx.bezierCurveTo(870, 443, 822, 330, 743, 395);
  ctx.bezierCurveTo(666, 459, 861, 453, 1110, 383);
  ctx.stroke();

  if (logo) {
    const ratio = Math.min(192 / logo.naturalWidth, 42 / logo.naturalHeight);
    const largeurLogo = logo.naturalWidth * ratio;
    const hauteurLogo = logo.naturalHeight * ratio;

    ctx.fillStyle = '#fffdf8';
    ctx.beginPath();
    ctx.roundRect(50, 36, largeurLogo + 30, 60, 14);
    ctx.fill();
    ctx.drawImage(logo, 65, 66 - hauteurLogo / 2, largeurLogo, hauteurLogo);
  } else {
    ctx.fillStyle = '#fff';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.font = '800 32px system-ui';
    ctx.fillText('moubedra.', 50, 66);
  }

  const titre = (campagne.titre?.trim() || 'Campagne solidaire')
    .toLocaleUpperCase('fr');
  const slogan = (message.trim() || 'Chaque geste compte')
    .toLocaleUpperCase('fr');

  ctx.fillStyle = '#fff';
  dessinerTexteCentre(
    ctx,
    titre,
    { y: 108, largeur: 920, hauteur: 210 },
    '"Arial Narrow", "Impact", system-ui, sans-serif',
    82,
  );

  dessinerTexteCentre(
    ctx,
    slogan,
    { y: 785, largeur: 930, hauteur: 170 },
    '"Arial Narrow", "Impact", system-ui, sans-serif',
    112,
  );

  const lieu = campagne.point_collecte?.trim() || campagne.ville?.trim();

  if (lieu) {
    ctx.font = '600 25px system-ui, sans-serif';
    ctx.fillText(lieu, taille / 2, 1017, 900);
  }
}

export default function CampaignPosterDownload({ campagne, imageSrc }) {
  const canvasRef = useRef(null);
  const [message, setMessage] = useState('');
  const [couleur, setCouleur] = useState(themes[0].value);
  const [photoChargee, setPhotoChargee] = useState(null);
  const [logo, setLogo] = useState(null);
  const [erreur, setErreur] = useState('');

  useEffect(() => {
    let actif = true;

    chargerImage(logoSrc).then((image) => {
      if (actif) setLogo(image);
    });

    return () => {
      actif = false;
    };
  }, []);

  useEffect(() => {
    let actif = true;

    chargerImage(imageSrc).then((photo) => {
      if (actif) setPhotoChargee({ source: imageSrc, photo });
    });

    return () => {
      actif = false;
    };
  }, [imageSrc]);

  const photo = photoChargee?.source === imageSrc
    ? photoChargee?.photo ?? null
    : null;

  useEffect(() => {
    if (canvasRef.current) {
      dessinerAffiche(canvasRef.current, campagne, message, couleur, photo, logo);
    }
  }, [campagne, message, couleur, photo, logo]);

  const telecharger = () => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    setErreur('');

    canvas.toBlob((fichier) => {
      if (!fichier) {
        setErreur('Impossible de générer le fichier PNG.');
        return;
      }

      const adresse = URL.createObjectURL(fichier);
      const lien = document.createElement('a');
      lien.href = adresse;
      lien.download = `affiche-campagne-${campagne.id}.png`;
      lien.click();

      window.setTimeout(() => URL.revokeObjectURL(adresse), 1000);
    }, 'image/png');
  };

  return (
    <Panel title="Personnaliser mon affiche">
      <div className="campaign-poster-studio">
        <div className="campaign-poster-settings">
          <Input
            label="Ton message"
            placeholder="Ex. Chaque geste compte"
            maxLength={90}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
          />

          <Select
            label="Couleur de l’affiche"
            value={couleur}
            options={themes}
            onChange={(event) => setCouleur(event.target.value)}
          />

          <Button type="button" icon={Download} onClick={telecharger}>
            Télécharger mon affiche
          </Button>

          {erreur && <p role="alert">{erreur}</p>}
        </div>

        <div className="campaign-poster-stage">
          <div className="campaign-poster-frame">
            <canvas
              ref={canvasRef}
              width={taille}
              height={taille}
              role="img"
              aria-label={`Aperçu de l’affiche de ${campagne.titre}`}
            />
          </div>
        </div>
      </div>
    </Panel>
  );
}