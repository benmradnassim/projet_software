import { useState } from 'react';
import { Check, ScanFace } from 'lucide-react';
import { useAuth } from '../../../app/AuthContext';
import { Badge, Button, Input, Modal, useToast } from '../../../design/components';
import { CameraVisage } from '../../auth';
import { activerVisage, supprimerVisage } from '../api';

const ETAPES_ACTIVATION = [
  { consigne: 'Regardez la caméra', delai: 2000 },
  { consigne: 'Ne bougez pas…', delai: 900 },
  { consigne: 'Encore une fois…', delai: 900 },
];

/**
 * Ligne « Connexion par le visage » du panneau Sécurité (Mon compte). Fonction facultative.
 * Activation : explications + accord + mot de passe -> 3 images de face -> empreinte chiffrée côté serveur.
 * Désactivation : l'empreinte est supprimée du serveur.
 */
export default function ConnexionVisage() {
  const { user, updateUser } = useAuth();
  const toast = useToast();
  const actif = !!user?.visage_actif;
  const [mode, setMode] = useState(null); // null | 'activer' | 'desactiver'
  const [etape, setEtape] = useState('infos'); // infos | camera | envoi
  const [accord, setAccord] = useState(false);
  const [mdp, setMdp] = useState('');
  const [errs, setErrs] = useState({});
  const [essai, setEssai] = useState(0);
  const [busy, setBusy] = useState(false);

  const fermer = () => {
    setMode(null);
    setEtape('infos');
    setAccord(false);
    setMdp('');
    setErrs({});
  };

  const commencer = (e) => {
    e.preventDefault();
    const next = {};
    if (!accord) next.accord = 'Cochez la case pour donner votre accord.';
    if (!mdp) next.mot_de_passe = 'Entrez votre mot de passe.';
    setErrs(next);
    if (Object.keys(next).length) return;
    setEssai((n) => n + 1);
    setEtape('camera');
  };

  const envoyer = async (images) => {
    setEtape('envoi');
    try {
      const res = await activerVisage({ mot_de_passe: mdp, consentement: true, images });
      updateUser({ visage_actif: true });
      toast(res.message);
      fermer();
    } catch (err) {
      setEtape('infos');
      const f = err.fields || {};
      setErrs({ mot_de_passe: f.mot_de_passe, images: f.images || (!f.mot_de_passe && err.message) || '' });
    }
  };

  const desactiver = async () => {
    setBusy(true);
    try {
      const res = await supprimerVisage();
      updateUser({ visage_actif: false });
      toast(res.message);
      fermer();
    } catch (err) {
      toast(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="row" style={{ marginTop: 14 }}>
        <span className="ic2" style={{ background: actif ? 'var(--ok-bg, #e5f1e1)' : 'var(--info-bg)', color: actif ? 'var(--green)' : 'var(--navy)' }} aria-hidden="true">
          <ScanFace size={19} />
        </span>
        <div className="gw">
          <h4 style={{ font: '700 16px var(--display)', color: 'var(--navy)' }}>
            Connexion par le visage <Badge tone={actif ? 'ok' : 'grey'}>{actif ? 'Activée' : 'Désactivée'}</Badge>
          </h4>
          <small className="muted">Connectez-vous sans mot de passe, sur vos appareils habituels. Facultatif.</small>
        </div>
        <Button variant="ghost" size="sm" onClick={() => setMode(actif ? 'desactiver' : 'activer')}>
          {actif ? 'Désactiver' : 'Activer'}
        </Button>
      </div>

      <Modal open={mode === 'activer'} onClose={etape === 'envoi' ? () => {} : fermer} title="Activer la connexion par le visage">
        {etape === 'infos' ? (
          <form onSubmit={commencer} noValidate>
            <ul className="visage-infos">
              <li>
                <Check size={16} aria-hidden="true" /><span>Nous enregistrons une <b>empreinte chiffrée</b> de votre visage (128 nombres), <b>jamais la photo</b>.</span>
              </li>
              <li>
                <Check size={16} aria-hidden="true" /><span>Elle ne fonctionne que sur un appareil où vous vous êtes déjà connecté·e avec votre mot de passe.</span>
              </li>
              <li>
                <Check size={16} aria-hidden="true" /><span>À chaque connexion, il faudra tourner la tête du côté indiqué : une photo ne suffit pas.</span>
              </li>
              <li>
                <Check size={16} aria-hidden="true" /><span>Vous pouvez la désactiver à tout moment : l’empreinte est alors supprimée.</span>
              </li>
            </ul>
            {errs.images && (
              <p className="visage-erreur" role="alert">
                {errs.images}
              </p>
            )}
            <label className="visage-accord">
              <input type="checkbox" checked={accord} onChange={(e) => setAccord(e.target.checked)} />
              J’accepte que moubedra enregistre l’empreinte de mon visage pour me connecter.
            </label>
            {errs.accord && <small className="visage-erreur-champ">{errs.accord}</small>}
            <Input
              type="password"
              label="Mot de passe"
              autoComplete="current-password"
              value={mdp}
              onChange={(e) => setMdp(e.target.value)}
              error={errs.mot_de_passe}
            />
            <div className="actions">
              <Button variant="ghost" onClick={fermer}>
                Annuler
              </Button>
              <Button type="submit" variant="navy" icon={ScanFace}>
                Ouvrir la caméra
              </Button>
            </div>
          </form>
        ) : (
          <>
            <CameraVisage key={essai} etapes={ETAPES_ACTIVATION} onTermine={envoyer} />
            <div className="actions">
              <Button variant="ghost" onClick={fermer} disabled={etape === 'envoi'}>
                Annuler
              </Button>
            </div>
          </>
        )}
      </Modal>

      <Modal
        open={mode === 'desactiver'}
        onClose={fermer}
        title="Désactiver la connexion par le visage ?"
        actions={
          <>
            <Button variant="ghost" onClick={fermer}>
              Annuler
            </Button>
            <Button variant="danger-soft" loading={busy} loadingText="Suppression…" onClick={desactiver}>
              Désactiver
            </Button>
          </>
        }
      >
        <p style={{ color: 'var(--text-2)' }}>L’empreinte de votre visage sera supprimée. Vous vous connecterez avec votre mot de passe.</p>
      </Modal>
    </>
  );
}
