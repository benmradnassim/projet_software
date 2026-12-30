import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowRight, CircleAlert, CircleCheck, Lock } from 'lucide-react';
import { Button, FloatingField } from '../../../design/components';
import AuthShell from '../components/AuthShell';
import { EyeToggle } from '../components/LoginForm';
import { reinitialiserMotDePasse } from '../api';

/** /reinitialiser-mot-de-passe?uid=…&jeton=… : lien reçu par e-mail (usage unique, 30 minutes). */
export default function ReinitialiserMotDePassePage() {
  const [params] = useSearchParams();
  const uid = params.get('uid');
  const jeton = params.get('jeton');
  const [mdp, setMdp] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [show, setShow] = useState(false);
  const [errs, setErrs] = useState({});
  const [formErr, setFormErr] = useState(uid && jeton ? '' : 'Lien incomplet : ouvrez le lien reçu par e-mail.');
  const [status, setStatus] = useState('idle'); // idle | loading | ok
  const [message, setMessage] = useState('');

  const submit = async (e) => {
    e.preventDefault();
    const next = {};
    if (mdp.length < 8) next.nouveau_mot_de_passe = '8 caractères minimum.';
    if (confirmation !== mdp) next.confirmation = 'Les deux mots de passe ne correspondent pas.';
    setErrs(next);
    if (Object.keys(next).length || !uid || !jeton) return;
    setFormErr('');
    setStatus('loading');
    try {
      const res = await reinitialiserMotDePasse({ uid, jeton, nouveau_mot_de_passe: mdp, confirmation });
      setMessage(res.message);
      setStatus('ok');
    } catch (err) {
      setStatus('idle');
      const { jeton: errJeton, ...champs } = err.fields || {};
      setErrs(champs);
      setFormErr(errJeton || (Object.keys(champs).length ? '' : err.message));
    }
  };

  return (
    <AuthShell title="Nouveau mot de passe">
      {status === 'ok' ? (
        <div className="pane" aria-live="polite">
          <h1>
            <CircleCheck size={28} aria-hidden="true" style={{ verticalAlign: '-4px', marginRight: 8, color: 'var(--green)' }} />
            C’est fait !
          </h1>
          <p className="sub2">{message}</p>
          <Button size="wide" variant="navy" to="/connexion" iconRight={ArrowRight}>
            Se connecter
          </Button>
        </div>
      ) : (
        <form className="pane" onSubmit={submit} noValidate aria-labelledby="reset-title">
          <h1 id="reset-title">Choisissez un nouveau mot de passe</h1>
          <p className="sub2">8 caractères minimum, pas uniquement des chiffres, différent de votre nom ou e-mail.</p>
          <FloatingField
            label="Nouveau mot de passe"
            icon={Lock}
            type={show ? 'text' : 'password'}
            autoComplete="new-password"
            autoFocus
            value={mdp}
            error={errs.nouveau_mot_de_passe}
            onChange={(e) => setMdp(e.target.value)}
            right={<EyeToggle shown={show} onToggle={() => setShow((s) => !s)} />}
          />
          <FloatingField
            label="Confirmer le mot de passe"
            icon={Lock}
            type={show ? 'text' : 'password'}
            autoComplete="new-password"
            value={confirmation}
            error={errs.confirmation}
            onChange={(e) => setConfirmation(e.target.value)}
          />
          <div className={`formerr${formErr ? ' on' : ''}`} role="alert">
            <CircleAlert size={18} aria-hidden="true" /> {formErr}
            {formErr && (
              <Link className="lnk" to="/mot-de-passe-oublie" style={{ marginLeft: 6 }}>
                Demander un nouveau lien
              </Link>
            )}
          </div>
          <Button type="submit" variant="navy" size="wide" loading={status === 'loading'} loadingText="Enregistrement…" disabled={status === 'loading'}>
            Enregistrer
          </Button>
        </form>
      )}
    </AuthShell>
  );
}
