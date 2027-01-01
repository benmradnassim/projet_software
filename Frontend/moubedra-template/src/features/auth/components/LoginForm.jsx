import { useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Check, CircleAlert, Eye, EyeOff, FlaskConical, Lock, Mail, RotateCcw, ScanFace, ShieldCheck } from 'lucide-react';
import { ROLES, ROLE_LABELS, homePath, useAuth } from '../../../app/AuthContext';
import { Button, FloatingField, useToast } from '../../../design/components';
import { defiVisage, renvoyerVerification } from '../api';
import CameraVisage from './CameraVisage';

export const emailOk = (v) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v);

// Erreurs de la connexion par le visage qui renvoient au mot de passe (réessayer avec le visage ne servirait à rien).
const RETOUR_MOT_DE_PASSE = ['visage_appareil_inconnu', 'compte_verrouille', 'compte_inactif', 'email_non_verifie'];

/** Bouton œil pour afficher / masquer un mot de passe. */
export function EyeToggle({ shown, onToggle }) {
  return (
    <button type="button" className="eye" onClick={onToggle} aria-label={shown ? 'Masquer le mot de passe' : 'Afficher le mot de passe'} aria-pressed={shown}>
      {shown ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
    </button>
  );
}

export default function LoginForm() {
  const { login, login2fa, loginVisage, isDemo } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const { state } = useLocation();
  const [email, setEmail] = useState('');
  const [pass, setPass] = useState('');
  const [show, setShow] = useState(false);
  const [errs, setErrs] = useState({});
  const [formErr, setFormErr] = useState('');
  const [status, setStatus] = useState('idle'); // idle | loading | ok
  const [shake, setShake] = useState(0);
  const [errCode, setErrCode] = useState(''); // code renvoyé par le back (email_non_verifie, compte_verrouille…)
  const [jeton2fa, setJeton2fa] = useState(''); // présent : étape 2, saisie d'un code à 6 chiffres
  const [methode, setMethode] = useState('totp'); // totp : application d'authentification | email : connexion inhabituelle
  const [code, setCode] = useState('');
  const [renvoi, setRenvoi] = useState('idle'); // idle | loading | ok
  const [visage, setVisage] = useState(null); // défi en cours : { jeton, direction }
  const [visageStatut, setVisageStatut] = useState('camera'); // camera | analyse | erreur
  const emailRef = useRef(null);
  const passRef = useRef(null);

  const reussite = (user) => {
    setStatus('ok');
    setTimeout(() => navigate(state?.from || homePath(user.role), { replace: true }), 800);
  };

  const echec = (err, fallback) => {
    setStatus('idle');
    setFormErr(err.message || fallback);
    setErrCode(err.data?.code || '');
    setShake((s) => s + 1);
    // Jeton intermédiaire expiré ou compte verrouillé : retour à l'étape du mot de passe.
    if (['jeton_2fa_invalide', 'compte_verrouille'].includes(err.data?.code)) {
      setJeton2fa('');
      setCode('');
    }
  };

  const submitCode = async (e) => {
    e.preventDefault();
    const c = code.replace(/\s/g, '');
    setFormErr('');
    if (!/^\d{6}$/.test(c)) {
      setErrs({ code: methode === 'email' ? 'Entrez les 6 chiffres reçus par e-mail.' : 'Entrez les 6 chiffres affichés dans votre application.' });
      return;
    }
    setErrs({});
    setStatus('loading');
    try {
      reussite(await login2fa({ jeton_2fa: jeton2fa, code: c }));
    } catch (err) {
      setCode('');
      echec(err, 'Code incorrect.');
    }
  };

  const renvoyer = async () => {
    setRenvoi('loading');
    try {
      const { message } = await renvoyerVerification(email);
      setRenvoi('ok');
      toast(message);
    } catch (err) {
      setRenvoi('idle');
      toast(err.message);
    }
  };

  const submit = async (e, creds) => {
    e?.preventDefault();
    const em = creds?.email ?? email;
    const pw = creds?.password ?? pass;
    const next = {};
    if (!emailOk(em)) next.email = em ? 'Cette adresse e-mail ne semble pas valide.' : 'Entrez votre adresse e-mail.';
    if (!pw) next.password = 'Entrez votre mot de passe.';
    setErrs(next);
    setFormErr('');
    setErrCode('');
    setRenvoi('idle');
    if (next.email) return emailRef.current?.focus();
    if (next.password) return passRef.current?.focus();
    setStatus('loading');
    try {
      // POST /api/auth/connexion/ — voir app/AuthContext.jsx et features/auth/api.js
      const res = await login({ email: em, password: pw });
      if (res?.deuxFacteurs) {
        setStatus('idle');
        setJeton2fa(res.jeton_2fa);
        setMethode(res.methode || 'totp');
        return;
      }
      reussite(res);
    } catch (err) {
      echec(err, 'E-mail ou mot de passe incorrect.');
    }
  };

  /** Connexion par le visage : défi du serveur (sens de rotation), puis caméra. */
  const demarrerVisage = async () => {
    setFormErr('');
    setErrCode('');
    if (!emailOk(email)) {
      setErrs({ email: email ? 'Cette adresse e-mail ne semble pas valide.' : 'Entrez votre adresse e-mail pour vous connecter avec votre visage.' });
      emailRef.current?.focus();
      return;
    }
    setErrs({});
    try {
      setVisage(await defiVisage(email));
      setVisageStatut('camera');
    } catch (err) {
      setFormErr(err.message);
    }
  };

  const envoyerVisage = async (images) => {
    setVisageStatut('analyse');
    try {
      const res = await loginVisage({ email, jeton: visage.jeton, images });
      if (res?.deuxFacteurs) {
        setVisage(null);
        setJeton2fa(res.jeton_2fa);
        setMethode(res.methode || 'totp');
        return;
      }
      reussite(res);
    } catch (err) {
      const codeErreur = err.data?.code || '';
      setFormErr(err.message);
      setErrCode(codeErreur);
      if (RETOUR_MOT_DE_PASSE.includes(codeErreur)) {
        setVisage(null);
        setShake((s) => s + 1);
        return;
      }
      setVisageStatut('erreur');
    }
  };

  const demo = (role) => {
    const creds = { email: `${role}@demo.tn`, password: 'demo-moubedra' };
    setEmail(creds.email);
    setPass(creds.password);
    submit(null, creds);
  };

  const erreur = (
    <div className={`formerr${formErr ? ' on' : ''}`} role="alert">
      <CircleAlert size={18} aria-hidden="true" /> {formErr}
      {errCode === 'email_non_verifie' && (
        <button type="button" className="lnk" onClick={renvoyer} disabled={renvoi !== 'idle'} style={{ marginLeft: 6 }}>
          {renvoi === 'ok' ? 'Lien renvoyé' : renvoi === 'loading' ? 'Envoi…' : 'Renvoyer le lien'}
        </button>
      )}
    </div>
  );

  if (visage) {
    return (
      <div className="pane" aria-labelledby="visage-title">
        <h1 id="visage-title">Connexion par le visage</h1>
        <p className="sub2">Placez votre visage dans l’ovale, bien éclairé, puis suivez les consignes. Aucune photo n’est conservée.</p>
        {visageStatut !== 'erreur' && (
          <CameraVisage
            key={visage.jeton}
            etapes={[
              { consigne: 'Regardez la caméra', delai: 1800 },
              { consigne: `Tournez la tête vers votre ${visage.direction}`, sens: visage.direction, delai: 2200 },
            ]}
            onTermine={envoyerVisage}
          />
        )}
        {status === 'ok' && (
          <p className="camv-consigne" style={{ justifyContent: 'center', color: 'var(--green)', marginTop: 8 }}>
            <Check size={20} aria-hidden="true" /> Connecté·e
          </p>
        )}
        <div style={{ marginTop: 14 }}>{erreur}</div>
        {visageStatut === 'erreur' && (
          <Button variant="navy" size="wide" icon={RotateCcw} onClick={demarrerVisage}>
            Réessayer
          </Button>
        )}
        <p className="switch">
          <button
            type="button"
            className="lnk"
            onClick={() => {
              setVisage(null);
              setFormErr('');
            }}
          >
            <ArrowLeft size={14} aria-hidden="true" /> Utiliser mon mot de passe
          </button>
        </p>
      </div>
    );
  }

  if (jeton2fa) {
    return (
      <form className={`pane${shake ? ' shake' : ''}`} key={shake} onSubmit={submitCode} noValidate aria-labelledby="code-title">
        <h1 id="code-title">{methode === 'email' ? 'Connexion inhabituelle' : 'Vérification en deux étapes'}</h1>
        <p className="sub2">
          {methode === 'email'
            ? 'Cette connexion ne ressemble pas à vos habitudes (nouvel appareil ou nouveau réseau). Pour vérifier que c’est bien vous, saisissez le code à 6 chiffres envoyé à votre adresse e-mail.'
            : 'Ouvrez votre application d’authentification et saisissez le code à 6 chiffres affiché pour moubedra.'}
        </p>
        <FloatingField
          label="Code à 6 chiffres"
          icon={ShieldCheck}
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={7}
          autoFocus
          value={code}
          error={errs.code}
          onChange={(e) => setCode(e.target.value.replace(/[^\d ]/g, ''))}
        />
        {erreur}
        <Button
          type="submit"
          variant="navy"
          size="wide"
          loading={status === 'loading'}
          loadingText="Vérification…"
          icon={status === 'ok' ? Check : undefined}
          iconRight={status === 'ok' ? undefined : ArrowRight}
          style={status === 'ok' ? { background: 'var(--green)' } : undefined}
          disabled={status === 'loading'}
        >
          {status === 'ok' ? 'Connecté·e' : 'Valider'}
        </Button>
        <p className="switch">
          <button
            type="button"
            className="lnk"
            onClick={() => {
              setJeton2fa('');
              setCode('');
              setFormErr('');
            }}
          >
            <ArrowLeft size={14} aria-hidden="true" /> Retour
          </button>
        </p>
      </form>
    );
  }

  return (
    <form className={`pane${shake ? ' shake' : ''}`} key={shake} onSubmit={submit} noValidate aria-labelledby="login-title">
      <h1 id="login-title">Ravie de vous revoir !</h1>
      <p className="sub2">Connectez-vous pour continuer votre aventure solidaire.</p>
      <FloatingField
        ref={emailRef}
        label="Adresse e-mail"
        icon={Mail}
        type="email"
        autoComplete="email"
        value={email}
        valid={emailOk(email)}
        error={errs.email}
        onChange={(e) => {
          setEmail(e.target.value);
          if (emailOk(e.target.value)) setErrs((x) => ({ ...x, email: '' }));
        }}
        onBlur={() => email && !emailOk(email) && setErrs((x) => ({ ...x, email: 'Cette adresse e-mail ne semble pas valide.' }))}
        right={
          <span className="ok" aria-hidden="true">
            <Check size={18} />
          </span>
        }
      />
      <FloatingField
        label="Mot de passe"
        icon={Lock}
        type={show ? 'text' : 'password'}
        autoComplete="current-password"
        value={pass}
        error={errs.password}
        onChange={(e) => setPass(e.target.value)}
        right={<EyeToggle shown={show} onToggle={() => setShow((s) => !s)} />}
      />
      <div className="row2">
        <label className="ck2">
          <input type="checkbox" defaultChecked />
          <i aria-hidden="true">
            <Check size={13} />
          </i>
          Rester connecté·e
        </label>
        <Link className="lnk" to="/mot-de-passe-oublie" state={{ email }}>
          Mot de passe oublié ?
        </Link>
      </div>
      {erreur}
      <Button
        type="submit"
        variant="navy"
        size="wide"
        loading={status === 'loading'}
        loadingText="Connexion…"
        iconRight={status === 'ok' ? undefined : ArrowRight}
        icon={status === 'ok' ? Check : undefined}
        style={status === 'ok' ? { background: 'var(--green)' } : undefined}
        disabled={status === 'loading'}
      >
        {status === 'ok' ? 'Connecté·e' : 'Se connecter'}
      </Button>
      <Button type="button" variant="ghost" size="wide" icon={ScanFace} onClick={demarrerVisage} disabled={status === 'loading'} style={{ marginTop: 10 }}>
        Se connecter avec mon visage
      </Button>
      <small className="muted" style={{ display: 'block', textAlign: 'center', marginTop: 6 }}>
        Facultatif : à activer d’abord dans Mon compte, sur un appareil habituel.
      </small>
      <p className="switch">
        Pas encore de compte ?{' '}
        <Link className="lnk" to="/inscription">
          Créer un compte
        </Link>
      </p>
      {isDemo && (
        <div className="demo2">
          <b>
            <FlaskConical size={16} aria-hidden="true" /> Tester sans compte (démo)
          </b>
          <div>
            {ROLES.map((r) => (
              <button key={r} type="button" onClick={() => demo(r)}>
                {ROLE_LABELS[r]}
              </button>
            ))}
          </div>
        </div>
      )}
    </form>
  );
}
