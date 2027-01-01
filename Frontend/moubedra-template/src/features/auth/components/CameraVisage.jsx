import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, CameraOff } from 'lucide-react';
import './camera.css';

const attendre = (ms) => new Promise((r) => setTimeout(r, ms));

const ERREURS = {
  NotAllowedError: 'Accès à la caméra refusé : autorisez-le dans votre navigateur, puis réessayez.',
  NotFoundError: 'Aucune caméra détectée sur cet appareil.',
  NotReadableError: 'La caméra est déjà utilisée par une autre application.',
};

/** Image JPEG de la vidéo, NON inversée : le serveur mesure le sens de rotation de la tête sur cette image. */
function capturer(video) {
  const canvas = document.createElement('canvas');
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext('2d').drawImage(video, 0, 0);
  return canvas.toDataURL('image/jpeg', 0.9);
}

/**
 * Caméra de la connexion par le visage (connexion et Mon compte).
 * Ouvre la caméra, enchaîne les étapes (consigne affichée, puis capture après `delai` ms)
 * et appelle `onTermine(images)`. Pour recommencer, le parent change la `key` du composant.
 *
 *   <CameraVisage etapes={[{ consigne: 'Regardez la caméra' }, { consigne: 'Tournez la tête vers votre gauche', sens: 'gauche' }]}
 *                 onTermine={(images) => …} />
 *
 * L'aperçu est inversé comme un miroir ; les images envoyées ne le sont pas.
 * Rien n'est enregistré dans le navigateur ; la caméra s'éteint quand le composant disparaît.
 */
export default function CameraVisage({ etapes, onTermine }) {
  const video = useRef(null);
  const config = useRef({ etapes, onTermine });
  config.current = { etapes, onTermine };
  const [etat, setEtat] = useState('demarrage'); // demarrage | capture | fini | erreur
  const [erreur, setErreur] = useState('');
  const [index, setIndex] = useState(0);
  const [flash, setFlash] = useState(0);

  useEffect(() => {
    let actif = true;
    let flux;
    (async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        setErreur('Ce navigateur ne permet pas d’utiliser la caméra (le site doit être ouvert en https ou sur localhost).');
        setEtat('erreur');
        return;
      }
      try {
        flux = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } }, audio: false });
        if (!actif) return;
        video.current.srcObject = flux;
        await video.current.play();
        setEtat('capture');
        const images = [];
        const { etapes: liste } = config.current;
        for (let i = 0; i < liste.length; i += 1) {
          setIndex(i);
          await attendre(liste[i].delai ?? 1800);
          if (!actif) return;
          images.push(capturer(video.current));
          setFlash((f) => f + 1);
        }
        setEtat('fini');
        config.current.onTermine(images);
      } catch (err) {
        if (!actif) return;
        setErreur(ERREURS[err.name] || 'Impossible d’utiliser la caméra.');
        setEtat('erreur');
      }
    })();
    return () => {
      actif = false;
      flux?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  const etape = etapes[index];

  return (
    <div className="camv">
      <div className={`camv-cadre ${etat}`}>
        <video ref={video} muted playsInline aria-hidden="true" />
        {etat === 'capture' && <span key={`ovale-${index}`} className="camv-ovale" style={{ '--d': `${etape?.delai ?? 1800}ms` }} aria-hidden="true" />}
        {flash > 0 && <span key={`flash-${flash}`} className="camv-flash" aria-hidden="true" />}
        {etat === 'demarrage' && <span className="camv-info">Ouverture de la caméra…</span>}
        {etat === 'erreur' && (
          <span className="camv-info err" role="alert">
            <CameraOff size={22} aria-hidden="true" />
            {erreur}
          </span>
        )}
      </div>
      <p className="camv-consigne" aria-live="assertive">
        {etat === 'capture' && etape && (
          <>
            {etape.sens === 'gauche' && <ArrowLeft size={20} aria-hidden="true" />}
            {etape.consigne}
            {etape.sens === 'droite' && <ArrowRight size={20} aria-hidden="true" />}
          </>
        )}
        {etat === 'fini' && 'Analyse de votre visage…'}
      </p>
      <div className="camv-points" aria-hidden="true">
        {etapes.map((e, i) => (
          <i key={i} className={etat === 'fini' || i < index ? 'ok' : i === index && etat === 'capture' ? 'on' : ''} />
        ))}
      </div>
    </div>
  );
}
