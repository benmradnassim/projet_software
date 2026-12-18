import { useEffect, useRef, useState } from 'react';
import { Square, Volume2 } from 'lucide-react';
import { Button } from '../../../design/components';
import { formatDate, formatNumber } from '../../../lib/format';

function texteCampagne(campagne) {
  const adresse = [campagne.point_collecte, campagne.ville]
    .filter(Boolean)
    .join(', ');

  const description = (campagne.description ?? '')
    .replace(/\*\*/g, '')
    .replace(/\s+/g, ' ')
    .trim();

  return [
    campagne.titre,
    campagne.categorie && `Catégorie : ${campagne.categorie}`,
    campagne.organisation && `Organisateur : ${campagne.organisation}`,
    description,
    adresse && `Lieu de collecte : ${adresse}`,
    campagne.date_fin && `Date de fin : ${formatDate(campagne.date_fin)}`,
    `${formatNumber(campagne.montant_collecte)} dinars tunisiens collectés sur un objectif de ${formatNumber(campagne.objectif_montant)} dinars tunisiens`,
  ].filter(Boolean).join('. ');
}

// Choisit la meilleure voix française disponible (fr-FR locale d'abord).
function voixFrancaise(voix) {
  const francaises = voix.filter((v) => v.lang?.toLowerCase().replace('_', '-').startsWith('fr'));
  return (
    francaises.find((v) => v.lang.replace('_', '-') === 'fr-FR' && v.localService)
    ?? francaises.find((v) => v.lang.replace('_', '-') === 'fr-FR')
    ?? francaises[0]
    ?? null
  );
}

export default function CampaignReadButton({ campagne }) {
  const [lecture, setLecture] = useState(false);
  const [erreur, setErreur] = useState('');
  const [voix, setVoix] = useState(null);
  const enCours = useRef(null);
  const moteur = typeof window !== 'undefined' ? window.speechSynthesis : undefined;
  const disponible = Boolean(moteur && 'SpeechSynthesisUtterance' in window);

  // Chrome charge la liste des voix de façon asynchrone : getVoices() est
  // vide au premier rendu, puis l'événement « voiceschanged » arrive.
  useEffect(() => {
    if (!disponible) return undefined;
    const charger = () => setVoix(voixFrancaise(moteur.getVoices()));
    charger();
    moteur.addEventListener?.('voiceschanged', charger);
    return () => moteur.removeEventListener?.('voiceschanged', charger);
  }, [disponible, moteur]);

  useEffect(() => () => {
    if (enCours.current) {
      enCours.current = null;
      window.speechSynthesis?.cancel();
    }
  }, []);

  const arreter = () => {
    enCours.current = null;
    moteur.cancel();
    setLecture(false);
  };

  const lire = () => {
    setErreur('');

    // Lire les descriptions longues par blocs (Chrome coupe les énoncés longs).
    const blocs = texteCampagne(campagne).match(/.{1,200}(?:\s|$)|\S+/gu) ?? [];
    const voixChoisie = voix ?? voixFrancaise(moteur.getVoices());

    const lireBloc = (index) => {
      if (index === blocs.length) {
        enCours.current = null;
        setLecture(false);
        return;
      }

      const bloc = new window.SpeechSynthesisUtterance(blocs[index].trim());
      bloc.lang = voixChoisie?.lang ?? 'fr-FR';
      if (voixChoisie) bloc.voice = voixChoisie;
      bloc.rate = 1;

      bloc.onend = () => {
        if (enCours.current === bloc) lireBloc(index + 1);
      };

      bloc.onerror = (event) => {
        if (enCours.current !== bloc) return;
        // « interrupted » / « canceled » : arrêt volontaire, pas une panne.
        if (event?.error === 'interrupted' || event?.error === 'canceled') return;

        enCours.current = null;
        setLecture(false);
        setErreur(
          event?.error === 'not-allowed'
            ? 'Le navigateur a bloqué la lecture vocale. Cliquez de nouveau sur « Écouter ».'
            : 'La lecture vocale est indisponible sur cet appareil.'
        );
      };

      enCours.current = bloc;
      moteur.speak(bloc);
    };

    // Vide une file restée bloquée (fréquent sous Chrome après un rechargement),
    // puis laisse au moteur le temps de traiter cancel() avant speak().
    moteur.cancel();
    moteur.resume?.();
    const demarrage = {};
    enCours.current = demarrage;
    setLecture(true);
    window.setTimeout(() => {
      if (enCours.current === demarrage) lireBloc(0);
    }, 60);
  };

  if (!disponible) {
    return <small className="muted">Lecture vocale indisponible sur ce navigateur.</small>;
  }

  return (
    <div style={{ marginBottom: 12 }}>
      <Button
        size="sm"
        variant={lecture ? 'navy' : 'ghost'}
        icon={lecture ? Square : Volume2}
        onClick={lecture ? arreter : lire}
      >
        {lecture ? 'Arrêter la lecture' : 'Écouter la campagne'}
      </Button>
      {erreur && <p className="muted" role="status">{erreur}</p>}
      {!erreur && lecture && !voix && (
        <p className="muted" role="status">
          Aucune voix française installée : la voix par défaut du système est utilisée.
        </p>
      )}
    </div>
  );
}