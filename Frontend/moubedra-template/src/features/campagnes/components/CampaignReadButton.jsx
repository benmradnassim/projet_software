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

export default function CampaignReadButton({ campagne }) {
  const [lecture, setLecture] = useState(false);
  const [erreur, setErreur] = useState('');
  const enCours = useRef(null);
  const moteur = window.speechSynthesis;
  const disponible = Boolean(moteur && 'SpeechSynthesisUtterance' in window);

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

    // Lire les descriptions longues par blocs.
    const blocs = texteCampagne(campagne).match(/.{1,200}(?:\s|$)|\S+/gu) ?? [];

    const lireBloc = (index) => {
      if (index === blocs.length) {
        enCours.current = null;
        setLecture(false);
        return;
      }

      const bloc = new window.SpeechSynthesisUtterance(blocs[index].trim());
      bloc.lang = 'fr-FR';

      bloc.onend = () => {
        if (enCours.current === bloc) lireBloc(index + 1);
      };

      bloc.onerror = () => {
        if (enCours.current !== bloc) return;

        enCours.current = null;
        setLecture(false);
        setErreur('La lecture vocale est indisponible sur cet appareil.');
      };

      enCours.current = bloc;
      moteur.speak(bloc);
    };

    setLecture(true);
    lireBloc(0);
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
    </div>
  );
}