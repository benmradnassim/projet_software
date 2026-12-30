import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ArrowLeft, Check, CircleAlert, Mail, MailCheck } from 'lucide-react';
import { Button, FloatingField } from '../../../design/components';
import AuthShell from '../components/AuthShell';
import { emailOk } from '../components/LoginForm';
import { motDePasseOublie } from '../api';

/**
 * /mot-de-passe-oublie : demande d'un lien de réinitialisation.
 * Le message de confirmation est le même que l'adresse ait un compte ou non (pas de fuite d'information).
 */
export default function MotDePasseOubliePage() {
  const { state } = useLocation();
  const [email, setEmail] = useState(state?.email || '');
  const [err, setErr] = useState('');
  const [formErr, setFormErr] = useState('');
  const [status, setStatus] = useState('idle'); // idle | loading | sent
  const [message, setMessage] = useState('');

  const submit = async (e) => {
    e.preventDefault();
    if (!emailOk(email)) return setErr(email ? 'Cette adresse e-mail ne semble pas valide.' : 'Entrez votre adresse e-mail.');
    setErr('');
    setFormErr('');
    setStatus('loading');
    try {
      const res = await motDePasseOublie(email);
      setMessage(res.message);
      setStatus('sent');
    } catch (error) {
      setFormErr(error.message);
      setStatus('idle');
    }
  };

  return (
    <AuthShell title="Mot de passe oublié">
      {status === 'sent' ? (
        <div className="pane" aria-live="polite">
          <h1>
            <MailCheck size={28} aria-hidden="true" style={{ verticalAlign: '-4px', marginRight: 8 }} />
            Vérifiez votre boîte mail
          </h1>
          <p className="sub2">{message}</p>
          <p className="sub2">Le lien est valable 30 minutes et ne fonctionne qu’une seule fois.</p>
          <Button size="wide" variant="navy" to="/connexion" icon={ArrowLeft}>
            Retour à la connexion
          </Button>
        </div>
      ) : (
        <form className="pane" onSubmit={submit} noValidate aria-labelledby="forgot-title">
          <h1 id="forgot-title">Mot de passe oublié ?</h1>
          <p className="sub2">Entrez l’adresse de votre compte : nous vous enverrons un lien pour choisir un nouveau mot de passe.</p>
          <FloatingField
            label="Adresse e-mail"
            icon={Mail}
            type="email"
            autoComplete="email"
            autoFocus
            value={email}
            valid={emailOk(email)}
            error={err}
            onChange={(e) => setEmail(e.target.value)}
            right={
              <span className="ok" aria-hidden="true">
                <Check size={18} />
              </span>
            }
          />
          <div className={`formerr${formErr ? ' on' : ''}`} role="alert">
            <CircleAlert size={18} aria-hidden="true" /> {formErr}
          </div>
          <Button type="submit" variant="navy" size="wide" loading={status === 'loading'} loadingText="Envoi…" disabled={status === 'loading'}>
            Envoyer le lien
          </Button>
          <p className="switch">
            <Link className="lnk" to="/connexion">
              Retour à la connexion
            </Link>
          </p>
        </form>
      )}
    </AuthShell>
  );
}
