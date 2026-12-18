import { useEffect, useRef, useState } from 'react';
import { LocateFixed, Route } from 'lucide-react';
import { Button, Modal, Select } from '../../../design/components';
import { formatNumber } from '../../../lib/format';
import { estimerTrajetCampagne } from '../api';
import { VILLES } from '../tunisiaMap';

const normaliser = (nom) => (nom ?? '')
  .normalize('NFD')
  .replace(/\p{M}/gu, '')
  .replace(/[\s-]+/g, ' ')
  .trim()
  .toLocaleLowerCase('fr');

const options = VILLES.map(([nom]) => nom);

function positionGps() {
  return new Promise((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => resolve([coords.longitude, coords.latitude]),
      () => reject(
        new Error('Position indisponible. Vous pouvez choisir une ville de départ.')
      ),
      { timeout: 8000, maximumAge: 60000 }
    );
  });
}

export default function CampaignJourneyButton({ ville }) {
  const destination = VILLES.find(([nom]) => normaliser(nom) === normaliser(ville));
  const [ouvert, setOuvert] = useState(false);
  const [depart, setDepart] = useState('');
  const [etat, setEtat] = useState({});
  const requete = useRef(null);

  const gpsDisponible = window.isSecureContext && Boolean(navigator.geolocation);

  useEffect(() => () => requete.current?.abort(), []);

  const fermer = () => {
    requete.current?.abort();
    requete.current = null;
    setEtat({});
    setOuvert(false);
  };

  const calculer = async (gps) => {
    const villeDepart = VILLES.find(([nom]) => nom === depart);
    if (!destination || requete.current || (!gps && !villeDepart)) return;

    const controleur = new AbortController();
    requete.current = controleur;
    setEtat({ chargement: true });

    try {
      const origine = gps ? await positionGps() : villeDepart.slice(1);
      if (controleur.signal.aborted) return;

      const signal = AbortSignal.any([
        controleur.signal,
        AbortSignal.timeout(12000),
      ]);

      const trajet = await estimerTrajetCampagne(
        origine,
        destination.slice(1),
        signal
      );

      setEtat({
        trajet,
        origine: gps ? 'Votre position GPS' : `Centre de ${villeDepart[0]}`,
      });
    } catch (error) {
      if (!controleur.signal.aborted) {
        const message = error.name === 'TimeoutError'
          ? 'Le calcul du trajet a pris trop de temps. Réessayez.'
          : error.message || 'Impossible de calculer le trajet.';

        setEtat({ erreur: message });
      }
    } finally {
      if (requete.current === controleur) requete.current = null;
    }
  };

  return (
    <>
      <Button variant="ghost" icon={Route} onClick={() => setOuvert(true)}>
        Estimer mon trajet
      </Button>

      <Modal
        open={ouvert}
        onClose={fermer}
        title="Estimation du trajet"
      >
        <div className="campaign-journey-route" aria-hidden="true">
  <span className="campaign-journey-start" />
  <span className="campaign-journey-line" />
  <span className="campaign-journey-end" />
</div>
        {!destination ? (
          <p>La ville de cette campagne est absente ou introuvable dans la carte.</p>
        ) : (
          <>
            <p>
              Destination approximative : <strong>centre de {destination[0]}</strong>.
            </p>

            <p className="muted">
              Le calcul en voiture envoie les coordonnées du départ et de l’arrivée
              au service FOSSGIS. La durée estimée ne tient pas compte du trafic en direct.
            </p>

            <div style={{ marginBlock: 12 }}>
              <Select
                label="Ville de départ"
                placeholder="Choisir une ville"
                options={options}
                value={depart}
                disabled={etat.chargement}
                onChange={(event) => {
                  setDepart(event.target.value);
                  setEtat({});
                }}
              />
            </div>

            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
              <Button
              icon={Route}
              className="campaign-journey-action campaign-journey-action--route"
                disabled={!depart || etat.chargement}
                onClick={() => calculer(false)}
              >
                Calculer depuis cette ville
              </Button>

              {gpsDisponible && (
                <Button
                icon={LocateFixed}
                className="campaign-journey-action campaign-journey-action--gps"
                  variant="ghost"
                 
                  disabled={etat.chargement}
                  onClick={() => calculer(true)}
                >
                  Utiliser ma position GPS
                </Button>
              )}
            </div>

            {!gpsDisponible && (
              <p className="muted">
                Le GPS nécessite HTTPS ou localhost. Vous pouvez choisir une ville.
              </p>
            )}

            {etat.chargement && <p role="status">Calcul du trajet…</p>}
            {etat.erreur && <p role="alert">{etat.erreur}</p>}

{etat.trajet && (
  <div className="campaign-journey-result" role="status">
    <strong>
      {Math.max(1, Math.round(etat.trajet.secondes / 60))} min en voiture
    </strong>
    <p>
      {formatNumber(etat.trajet.metres / 1000, 1)} km · {etat.origine}
    </p>
  </div>
)}
          </>
        )}
      </Modal>
    </>
  );
}