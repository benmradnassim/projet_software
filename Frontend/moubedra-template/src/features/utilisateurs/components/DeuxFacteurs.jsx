import { useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { ShieldCheck } from 'lucide-react';
import { useAuth } from '../../../app/AuthContext';
import { Badge, Button, Input, Modal, useToast } from '../../../design/components';
import { activer2fa, configurer2fa, desactiver2fa } from '../api';

const codeValide = (c) => /^\d{6}$/.test(c.replace(/\s/g, ''));

/**
 * Ligne « Double authentification » du panneau Sécurité (Mon compte).
 * Activation : configurer (QR code) -> saisir un premier code -> activée.
 * Désactivation : mot de passe + code actuel.
 */
export default function DeuxFacteurs() {
  const { user, updateUser } = useAuth();
  const toast = useToast();
  const actif = !!user?.totp_actif;
  const [mode, setMode] = useState(null); // null | 'activer' | 'desactiver'
  const [config, setConfig] = useState(null); // { secret, otpauth_uri }
  const [code, setCode] = useState('');
  const [mdp, setMdp] = useState('');
  const [errs, setErrs] = useState({});
  const [busy, setBusy] = useState(false);

  const fermer = () => {
    setMode(null);
    setConfig(null);
    setCode('');
    setMdp('');
    setErrs({});
  };

  const ouvrirActivation = async () => {
    setBusy(true);
    try {
      setConfig(await configurer2fa());
      setMode('activer');
    } catch (err) {
      toast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const valider = async (e) => {
    e.preventDefault();
    const next = {};
    if (!codeValide(code)) next.code = 'Entrez les 6 chiffres affichés dans l’application.';
    if (mode === 'desactiver' && !mdp) next.mot_de_passe = 'Entrez votre mot de passe.';
    setErrs(next);
    if (Object.keys(next).length) return;
    setBusy(true);
    try {
      const c = code.replace(/\s/g, '');
      const res = mode === 'activer' ? await activer2fa(c) : await desactiver2fa({ mot_de_passe: mdp, code: c });
      updateUser({ totp_actif: res.utilisateur.totp_actif });
      toast(res.message);
      fermer();
    } catch (err) {
      setErrs(err.fields && Object.keys(err.fields).length ? err.fields : { code: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="row" style={{ marginTop: 14 }}>
        <span className="ic2" style={{ background: actif ? 'var(--ok-bg, #e5f1e1)' : 'var(--info-bg)', color: actif ? 'var(--green)' : 'var(--navy)' }} aria-hidden="true">
          <ShieldCheck size={19} />
        </span>
        <div className="gw">
          <h4 style={{ font: '700 16px var(--display)', color: 'var(--navy)' }}>
            Double authentification{' '}
            <Badge tone={actif ? 'ok' : 'grey'}>{actif ? 'Activée' : 'Désactivée'}</Badge>
          </h4>
          <small className="muted">Un code de votre téléphone est demandé à chaque connexion, en plus du mot de passe.</small>
        </div>
        {actif ? (
          <Button variant="ghost" size="sm" onClick={() => setMode('desactiver')}>
            Désactiver
          </Button>
        ) : (
          <Button variant="ghost" size="sm" loading={busy && !mode} loadingText="…" onClick={ouvrirActivation}>
            Activer
          </Button>
        )}
      </div>

      <Modal open={!!mode} onClose={fermer} title={mode === 'activer' ? 'Activer la double authentification' : 'Désactiver la double authentification'}>
        <form onSubmit={valider} noValidate>
          {mode === 'activer' && config && (
            <>
              <ol style={{ paddingLeft: 18, color: 'var(--text-2)', lineHeight: 1.6 }}>
                <li>Installez une application d’authentification (Google Authenticator, Microsoft Authenticator…).</li>
                <li>Scannez ce QR code avec l’application.</li>
                <li>Saisissez le code à 6 chiffres qu’elle affiche.</li>
              </ol>
              <div style={{ display: 'flex', justifyContent: 'center', margin: '14px 0' }}>
                <div style={{ background: '#fff', padding: 12, borderRadius: 12 }}>
                  <QRCodeSVG value={config.otpauth_uri} size={176} aria-label="QR code à scanner avec l’application d’authentification" />
                </div>
              </div>
              <p style={{ textAlign: 'center', fontSize: 13, color: 'var(--text-2)' }}>
                Impossible de scanner ? Saisissez cette clé : <code style={{ userSelect: 'all', fontWeight: 700 }}>{config.secret.match(/.{1,4}/g).join(' ')}</code>
              </p>
            </>
          )}
          {mode === 'desactiver' && (
            <Input
              type="password"
              label="Mot de passe"
              autoComplete="current-password"
              autoFocus
              value={mdp}
              onChange={(e) => setMdp(e.target.value)}
              error={errs.mot_de_passe}
            />
          )}
          <Input
            label="Code à 6 chiffres"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={7}
            autoFocus={mode === 'activer'}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/[^\d ]/g, ''))}
            error={errs.code || errs.detail}
          />
          <div className="actions">
            <Button variant="ghost" onClick={fermer}>
              Annuler
            </Button>
            <Button type="submit" variant={mode === 'activer' ? 'navy' : 'danger-soft'} loading={busy} loadingText="Vérification…">
              {mode === 'activer' ? 'Activer' : 'Désactiver'}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
